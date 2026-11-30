"""活跃正文流：合并窗口、revision 与重连基线。

钉住三件事：
- 基线只报已 flush 边界，pending 不进基线（否则基线 + 后续 frame 会重复）；
- 合并把 frame 数压到与时间窗同量级，不随 provider chunk 数线性增长；
- 投影只把 live 基线附到 turn_id 匹配的 generating 项，且不改原对象。
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from chat_harness import (
    FakeChatClient,
    FakeToolExecutor,
    _drain,
    _loop,
    _text_result,
    _wait_turn,
)

from prophex_gateway.models.chat import (
    ChatMessagesResponse,
    ChatTextDeltaSse,
    ChatToolCallPlan,
    ChatToolOutcome,
    ChatUiGenerating,
    ChatUiUserMessage,
)
from prophex_gateway.services.chat.live_stream import ChatLiveAttempt, attach_live_projection
from prophex_gateway.services.chat.provider import ChatStreamResult
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.turn_bus import (
    ChatEventBroker,
    ChatSseItem,
    ChatStreamOverflow,
)
from prophex_gateway.services.infra.storage import SQLiteStorage


class Clock:
    def __init__(self) -> None:
        self.value = 0.0

    def __call__(self) -> float:
        return self.value


def test_snapshot_only_reports_the_flushed_boundary() -> None:
    clock = Clock()
    live = ChatLiveAttempt(turn_id="turn_1", flush_interval=0.05, now=clock)

    live.append_text("你好")
    live.append_text("，世界")
    # 还没到窗口，基线不能把 pending 算进去。
    assert live.snapshot().text == ""
    assert live.snapshot().text_revision == 0

    live.append_text("！")
    frames = live.take_due_frames(force=True)
    assert [(frame.kind, frame.text, frame.revision) for frame in frames] == [
        ("text", "你好，世界！", 3)
    ]
    snapshot = live.snapshot()
    assert (snapshot.text, snapshot.text_revision) == ("你好，世界！", 3)

    live.append_text("下一句")
    clock.value = 0.01
    assert live.take_due_frames() == [], "窗口内不产出"
    assert live.snapshot().text == "你好，世界！", "pending 不进基线"
    assert live.snapshot().text_revision == 3

    clock.value = 0.06
    later = live.take_due_frames()
    assert [(frame.text, frame.revision) for frame in later] == [("下一句", 4)]
    assert live.snapshot().text == "你好，世界！下一句"


def test_text_and_thinking_keep_independent_revisions() -> None:
    clock = Clock()
    live = ChatLiveAttempt(turn_id="turn_1", flush_interval=0.05, now=clock)
    live.append_thinking("先想")
    live.append_thinking("一下")
    live.append_text("答案")

    frames = live.take_due_frames(force=True)
    assert [(frame.kind, frame.text, frame.revision) for frame in frames] == [
        ("thinking", "先想一下", 2),
        ("text", "答案", 1),
    ]
    snapshot = live.snapshot()
    assert (snapshot.thinking, snapshot.thinking_revision) == ("先想一下", 2)
    assert (snapshot.text, snapshot.text_revision) == ("答案", 1)


def test_coalescing_keeps_frames_in_the_time_window_not_per_chunk() -> None:
    clock = Clock()
    live = ChatLiveAttempt(turn_id="turn_1", flush_interval=0.05, now=clock)
    frames = 0
    total = ""
    for index in range(5000):
        chunk = "x"
        clock.value = index / 1000
        live.append_text(chunk)
        total += chunk
        frames += len(live.take_due_frames())

    live.take_due_frames(force=True)
    # 5 秒 / 50ms = 100 个窗口；允许边界多一两帧，但绝不按 5000 个 chunk 计。
    assert frames <= 102, f"合并失效：{frames} 帧"
    assert live.snapshot().text == total
    assert live.snapshot().text_revision == 5000


@pytest.fixture()
def storage(tmp_path: Path) -> Iterator[SQLiteStorage]:
    instance = SQLiteStorage(tmp_path / "prophex.db")
    instance.initialize()
    try:
        yield instance
    finally:
        instance.close()


@pytest.fixture()
def store(storage: SQLiteStorage) -> ChatSessionStore:
    return ChatSessionStore(storage)


def _live_factory(clock: Clock) -> Callable[[str], ChatLiveAttempt]:
    def create(turn_id: str) -> ChatLiveAttempt:
        return ChatLiveAttempt(turn_id=turn_id, flush_interval=0.05, now=clock)

    return create


def test_deltas_are_coalesced_into_frames_not_one_per_chunk(store: ChatSessionStore) -> None:
    clock = Clock()
    chunks = [f"字{index}" for index in range(100)]

    def advance() -> None:
        clock.value += 0.001

    client = FakeChatClient(
        [_text_result("".join(chunks))],
        text_chunks=[chunks],
        before_chunk=advance,
    )
    loop, registry, broker = _loop(store, client=client, live_factory=_live_factory(clock))
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="长回答", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    items = _drain(subscriber)
    assert items[0].event.type == "turn_start"
    assert items[-1].event.type == "turn_end"
    text_events = [item.event for item in items if isinstance(item.event, ChatTextDeltaSse)]
    assert 1 <= len(text_events) <= 3, "100 个 chunk / 100ms 只该产出约两个窗口的 frame"
    assert "".join(event.text for event in text_events) == "".join(chunks)
    assert text_events[-1].revision == len(chunks), "revision 是累计 chunk 数，不是帧数"


def test_step_text_is_flushed_before_its_tool_events(store: ChatSessionStore) -> None:
    clock = Clock()

    def advance() -> None:
        clock.value += 0.001

    tool_call = ChatToolCallPlan(call_id="call_1", name="get_market_snapshot", arguments="{}")
    client = FakeChatClient(
        [
            ChatStreamResult(
                text="先查",
                thinking="",
                tool_calls=[tool_call],
                finish_reason="tool_calls",
                usage=None,
            ),
            _text_result("答案"),
        ],
        text_chunks=[["先", "查"], ["答", "案"]],
        before_chunk=advance,
    )
    executor = FakeToolExecutor(
        {"get_market_snapshot": ChatToolOutcome(content="{}", is_error=False)}
    )
    loop, registry, broker = _loop(
        store, client=client, executor=executor, live_factory=_live_factory(clock)
    )
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="查一下", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    items = _drain(subscriber)
    assert [item.event.type for item in items] == [
        "turn_start",
        "text_delta",
        "tool_start",
        "tool_result",
        "text_delta",
        "turn_end",
    ], "步骤正文必须排在该步工具事件之前"
    text_events = [item.event for item in items if isinstance(item.event, ChatTextDeltaSse)]
    assert [event.text for event in text_events] == ["先查", "\n\n答案"]
    assert [event.revision for event in text_events] == [2, 4]


def test_attach_live_projection_only_touches_the_matching_generating_item() -> None:
    user = ChatUiUserMessage(seq=1, message_id="msg_1", content="在吗")
    generating = ChatUiGenerating(seq=2, turn_id="turn_1", model="deepseek-flash")
    response = ChatMessagesResponse(items=[user, generating])

    live = ChatLiveAttempt(turn_id="turn_1")
    live.append_text("已流出的正文")
    live.take_due_frames(force=True)
    attached = attach_live_projection(response, live.snapshot())

    attached_generating = attached.items[1]
    assert isinstance(attached_generating, ChatUiGenerating)
    assert attached_generating.text == "已流出的正文"
    assert attached_generating.text_revision == 1
    assert attached.items[0] == user
    assert isinstance(response.items[1], ChatUiGenerating)
    assert response.items[1].text == "", "不改缓存里的原投影"

    other = ChatLiveAttempt(turn_id="turn_other")
    other.append_text("另一轮")
    other.take_due_frames(force=True)
    untouched = attach_live_projection(response, other.snapshot())
    untouched_generating = untouched.items[1]
    assert isinstance(untouched_generating, ChatUiGenerating)
    assert untouched_generating.text == ""
    assert attach_live_projection(response, None) is response


def test_broker_bounds_a_slow_subscriber_and_signals_overflow() -> None:
    broker = ChatEventBroker(max_queue_size=2)
    subscriber = broker.subscribe("chat_slow")
    for seq in (1, 2, 3):
        broker.publish(
            "chat_slow",
            ChatSseItem(seq=seq, event=ChatTextDeltaSse(text=str(seq))),
        )

    # 第三条挤掉最旧的一条队列副本，并投递溢出哨兵；掉的是副本，日志仍可用 after_seq 重放。
    first = subscriber.get_nowait()
    second = subscriber.get_nowait()
    assert isinstance(first, ChatSseItem) and first.seq == 2
    assert isinstance(second, ChatStreamOverflow)

    # 已从广播表移除：继续发布不会再堆。
    broker.publish(
        "chat_slow",
        ChatSseItem(seq=4, event=ChatTextDeltaSse(text="4")),
    )
    assert subscriber.empty()
