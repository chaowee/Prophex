"""Chat agent loop（§5 / 取消语义）。

钉：事件序列（turn 收发、user/message、引用装载、tool 成对、最终回答）、SSE 广播
（落库事件带 seq、delta 不带、第 8 步软提示）、**停止秒级生效**（块级取消 + step 边界
取消 → cancelled，已流出正文保留不补写）、provider 失败 → failed、409 单写者、
投影现算（loop 不自持历史）。provider/工具/压缩/设置源全部用假件，不联网；
SSE 断言用 `model_dump` 精确比对整条事件。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from chat_harness import (
    FakeChatClient,
    FakeCompaction,
    FakeToolExecutor,
    _drain,
    _loop,
    _text_result,
    _wait_turn,
)

from prophex_gateway.models.chat import (
    ChatCompactionSse,
    ChatToolCallPlan,
    ChatToolOutcome,
    ChatUiAssistantMessage,
    ChatUiUserMessage,
)
from prophex_gateway.services.chat.provider import (
    ChatProviderError,
    ChatStreamCancelled,
    ChatStreamResult,
)
from prophex_gateway.services.chat.session_store import (
    ChatSessionStore,
    ChatTurnNotFoundError,
    ChatTurnNotLatestError,
)
from prophex_gateway.services.chat.turn_bus import ChatTurnActiveError
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.settings.chat_prompt import ChatPromptSource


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


def test_turn_without_tools_completes_with_answer_and_sse(store: ChatSessionStore) -> None:
    loop, registry, broker = _loop(store, client=FakeChatClient([_text_result("你好！")]))
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    turn_id = loop.start_turn(session_id, content="在吗", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    events = store.list_events(session_id)
    assert [event.type for event in events] == [
        "turn/start",
        "user/message",
        "step/start",
        "assistant/message",
        "step/end",
        "turn/end",
    ]
    assert events[0].payload["turn_id"] == turn_id
    request = events[0].payload["request"]
    assert isinstance(request, dict)
    expected_prompt = ChatPromptSource().system_prompt(web_enabled=False)
    assert request["provider"] == "deepseek"
    assert request["model"] == "deepseek-flash"
    assert request["context_window"] == 1_048_576
    assert request["prompt"] == {
        "text": expected_prompt,
        "sha256": hashlib.sha256(expected_prompt.encode("utf-8")).hexdigest(),
    }
    assert request["tools"]["schemas"] == []
    assert len(request["tools"]["sha256"]) == 64
    assert request["params"]["max_tokens"] == 100
    assert "temperature" not in request["params"] and "top_p" not in request["params"]
    dumped = json.dumps(request)
    assert "api_key" not in dumped and "base_url" not in dumped
    assert events[2].payload["step"] == 1
    assert events[3].payload["text"] == "你好！"
    assert events[5].payload["status"] == "completed"
    assert [event.seq for event in events] == [1, 2, 3, 4, 5, 6], "seq 从 1 起单调"

    items = _drain(subscriber)
    assert [item.event.type for item in items] == ["turn_start", "text_delta", "turn_end"]
    # 落库事件带 seq（续传去重），delta 不带。
    assert items[0].seq == 1
    assert items[1].seq is None
    assert items[1].event.model_dump() == {"type": "text_delta", "text": "你好！", "revision": 1}
    assert items[2].event.model_dump() == {
        "type": "turn_end",
        "turn_id": turn_id,
        "status": "completed",
    }
    assert registry.get(session_id) is None, "turn 结束后登记表要清空"


def test_turn_start_and_user_message_are_committed_before_provider_call(
    store: ChatSessionStore, storage: SQLiteStorage
) -> None:
    observed: list[str] = []

    def before_call() -> None:
        with sqlite3.connect(storage.database_file) as connection:
            types = [
                str(row[0])
                for row in connection.execute("SELECT type FROM chat_events ORDER BY seq")
            ]
        observed.extend(types)
        assert types[:2] == ["turn/start", "user/message"], (
            "provider 派发前，事件必须已经提交到另一个连接可见"
        )

    client = FakeChatClient([_text_result("好的")], before_call=before_call)
    loop, registry, broker = _loop(store, client=client)
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="在吗", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    assert observed[:2] == ["turn/start", "user/message"]
    _drain(subscriber)


def test_retry_reuses_user_message_and_supersedes_the_old_answer(
    store: ChatSessionStore,
) -> None:
    client = FakeChatClient([_text_result("第一版")])
    loop, registry, _broker = _loop(store, client=client)
    session_id = store.create_session().session_id

    first_turn = loop.start_turn(
        session_id,
        content="看看 BTC",
        referenced_report_ids=["rpt_a"],
        language="zh",
    )
    _wait_turn(registry, session_id)
    client.script.append(_text_result("第二版"))
    second_turn = loop.start_retry(session_id, first_turn)
    _wait_turn(registry, session_id)

    events = store.list_events(session_id)
    user_events = [event for event in events if event.type == "user/message"]
    assert len(user_events) == 1, "重试只能复用原问题，不能追加第二条 user/message"
    assert user_events[0].payload["content"] == "看看 BTC"
    reference_events = [event for event in events if event.type == "reference/report"]
    assert len(reference_events) == 1, "引用上下文也只应装载一次"
    turn_starts = [event for event in events if event.type == "turn/start"]
    assert turn_starts[1].payload["retry_of_turn_id"] == first_turn
    assert turn_starts[1].payload["turn_id"] == second_turn

    projection = store.project_ui_messages(session_id)
    assert [item.kind for item in projection.items] == ["user", "assistant"]
    assistant = projection.items[1]
    assert isinstance(assistant, ChatUiAssistantMessage)
    assert assistant.text == "第二版"
    assert assistant.turn_id == second_turn
    assert projection.retryable_turn_id == second_turn

    history = client.calls[-1]["messages"]
    assert isinstance(history, list)
    # 重试这次 provider 调用发生在生成新回答之前：历史里只有 system、原问题与引用块，
    # 旧回答必须已被遮蔽；新回答还不存在。
    assert [message.get("role") for message in history] == ["system", "user", "user"]
    assert history[1]["content"] == "看看 BTC"
    assert "rpt_a" in str(history[2]["content"])
    assert all(message.get("role") != "assistant" for message in history), "旧回答不能回传模型"


def test_edit_replaces_the_user_message_and_hides_the_old_answer(
    store: ChatSessionStore,
) -> None:
    client = FakeChatClient([_text_result("旧回答")])
    loop, registry, _broker = _loop(store, client=client)
    session_id = store.create_session().session_id
    first_turn = loop.start_turn(
        session_id,
        content="旧问题",
        referenced_report_ids=["rpt_a"],
        language="zh",
    )
    _wait_turn(registry, session_id)
    old_message_id = next(
        event.payload["message_id"]
        for event in store.list_events(session_id)
        if event.type == "user/message"
    )

    client.script.append(_text_result("新回答"))
    second_turn = loop.start_edit(session_id, first_turn, content="新问题")
    _wait_turn(registry, session_id)

    events = store.list_events(session_id)
    user_events = [event for event in events if event.type == "user/message"]
    assert [event.payload["content"] for event in user_events] == ["旧问题", "新问题"]
    assert user_events[1].payload["supersedes_message_id"] == old_message_id
    assert len([event for event in events if event.type == "reference/report"]) == 1, (
        "编辑重发沿用原引用，不重复装载"
    )
    turn_starts = [event for event in events if event.type == "turn/start"]
    assert turn_starts[1].payload["retry_of_turn_id"] == first_turn

    projection = store.project_ui_messages(session_id)
    assert [item.kind for item in projection.items] == ["user", "assistant"]
    user = projection.items[0]
    assert isinstance(user, ChatUiUserMessage)
    assert user.content == "新问题" and user.edited is True
    assistant = projection.items[1]
    assert isinstance(assistant, ChatUiAssistantMessage)
    assert assistant.text == "新回答" and assistant.turn_id == second_turn
    assert projection.retryable_turn_id == second_turn

    history = client.calls[-1]["messages"]
    assert isinstance(history, list)
    assert "旧问题" not in str(history), "被编辑掉的旧用户消息不能回传模型"
    assert history[1]["content"].startswith("【引用报告 rpt_a")


def test_retry_only_allows_the_latest_turn(store: ChatSessionStore) -> None:
    client = FakeChatClient([_text_result("一"), _text_result("二")])
    loop, registry, _broker = _loop(store, client=client)
    session_id = store.create_session().session_id

    first_turn = loop.start_turn(
        session_id, content="第一问", referenced_report_ids=[], language=None
    )
    _wait_turn(registry, session_id)
    loop.start_turn(session_id, content="第二问", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    with pytest.raises(ChatTurnNotLatestError):
        loop.start_retry(session_id, first_turn)
    with pytest.raises(ChatTurnNotFoundError):
        loop.start_retry(session_id, "turn_ghost")

    # 失败的重试不能留下半条 turn。
    assert [event.type for event in store.list_events(session_id)].count("turn/start") == 2


def test_retry_of_a_retry_keeps_a_single_user_message_and_the_latest_answer(
    store: ChatSessionStore,
) -> None:
    client = FakeChatClient([_text_result("一")])
    loop, registry, _broker = _loop(store, client=client)
    session_id = store.create_session().session_id
    first_turn = loop.start_turn(
        session_id, content="同一个问题", referenced_report_ids=[], language=None
    )
    _wait_turn(registry, session_id)
    client.script.append(_text_result("二"))
    second_turn = loop.start_retry(session_id, first_turn)
    _wait_turn(registry, session_id)
    client.script.append(_text_result("三"))
    third_turn = loop.start_retry(session_id, second_turn)
    _wait_turn(registry, session_id)

    events = store.list_events(session_id)
    assert len([event for event in events if event.type == "user/message"]) == 1
    projection = store.project_ui_messages(session_id)
    assert [item.kind for item in projection.items] == ["user", "assistant"]
    assistant = projection.items[1]
    assert isinstance(assistant, ChatUiAssistantMessage)
    assert assistant.text == "三"
    assert projection.retryable_turn_id == third_turn
    history = client.calls[-1]["messages"]
    assert isinstance(history, list)
    assert [message.get("role") for message in history] == ["system", "user"]
    assert history[1]["content"] == "同一个问题"


def test_tool_turn_appends_call_and_result_and_publishes_with_seq(
    store: ChatSessionStore,
) -> None:
    client = FakeChatClient(
        [
            ChatStreamResult(
                text="先查现价",
                thinking="",
                tool_calls=[
                    ChatToolCallPlan(call_id="c1", name="get_market_snapshot", arguments="{}")
                ],
                finish_reason="tool_calls",
                usage={"prompt_tokens": 12, "completion_tokens": 4},
            ),
            _text_result("BTC 现价 68000"),
        ]
    )
    executor = FakeToolExecutor(
        {
            "get_market_snapshot": ChatToolOutcome(
                content="价格 68000",
                meta={"as_of": "10:32", "source": "market_store", "truncated": False},
            )
        }
    )
    loop, registry, broker = _loop(store, client=client, executor=executor)
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="看看 BTC", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    events = store.list_events(session_id)
    assert [event.type for event in events] == [
        "turn/start",
        "user/message",
        "step/start",
        "assistant/step",
        "tool/call",
        "tool/result",
        "step/end",
        "step/start",
        "assistant/message",
        "step/end",
        "turn/end",
    ]
    assert events[2].payload["step"] == 1
    assert events[3].payload["tool_call_ids"] == ["c1"]
    assert events[3].payload["text"] == "先查现价"
    assert events[3].payload["usage"] == {"prompt_tokens": 12, "completion_tokens": 4}
    assert events[5].payload["as_of"] == "10:32"
    assert events[5].payload["source"] == "market_store"

    items = _drain(subscriber)
    assert [item.event.type for item in items] == [
        "turn_start",
        "context",
        "tool_start",
        "tool_result",
        "text_delta",
        "context",
        "turn_end",
    ]
    assert items[2].event.model_dump() == {
        "type": "tool_start",
        "call_id": "c1",
        "name": "get_market_snapshot",
        "args_summary": "{}",
    }
    assert items[3].event.model_dump() == {
        "type": "tool_result",
        "call_id": "c1",
        "name": "get_market_snapshot",
        "status": "ok",
        "as_of": "10:32",
        "source": "market_store",
        "truncated": False,
    }
    assert items[2].seq == 5 and items[3].seq == 6, "工具事件带落库 seq"
    assert executor.batches == [
        [ChatToolCallPlan(call_id="c1", name="get_market_snapshot", arguments="{}")]
    ]
    # 模型历史第二轮包含工具配对（投影现算，loop 不自持）。
    second_call_messages = client.calls[1]["messages"]
    assert isinstance(second_call_messages, list)
    roles = [message["role"] for message in second_call_messages]
    assert roles == ["system", "user", "assistant", "tool"], "第二轮 provider 输入带工具配对"
    assert second_call_messages[2]["content"] == "先查现价", (
        "工具步骤的 assistant 正文要随 tool_calls 一起回传，不能只剩调用形状"
    )


def test_references_are_loaded_and_enter_the_model_history(store: ChatSessionStore) -> None:
    client = FakeChatClient([_text_result("看了")])
    loop, registry, _broker = _loop(store, client=client)
    session_id = store.create_session().session_id

    loop.start_turn(session_id, content="看报告", referenced_report_ids=["rpt_a"], language=None)
    _wait_turn(registry, session_id)

    events = store.list_events(session_id)
    reference = next(event for event in events if event.type == "reference/report")
    assert reference.payload["report_id"] == "rpt_a"
    assert "loaded_at" in reference.payload
    messages = client.calls[0]["messages"]
    assert isinstance(messages, list)
    contents = [str(message.get("content")) for message in messages]
    assert any("【引用报告 rpt_a" in content for content in contents), "引用块进 provider 输入"


def test_stop_mid_stream_persists_the_partial_answer(
    store: ChatSessionStore,
) -> None:
    """块级取消：已流出的正文落成 partial assistant（设计 §5.2），重开仍可见。"""

    class CancelAfterPartial(FakeChatClient):
        def stream_chat(self, **kwargs: object) -> ChatStreamResult:
            on_text = kwargs.get("on_text_delta")
            assert callable(on_text)
            on_text("写到一半")
            raise ChatStreamCancelled("stopped")

    client = CancelAfterPartial([])
    loop, registry, broker = _loop(store, client=client)
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="长问题", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    events = store.list_events(session_id)
    assert [event.type for event in events] == [
        "turn/start",
        "user/message",
        "step/start",
        "assistant/message",
        "step/end",
        "turn/end",
    ]
    partial = events[3].payload
    assert partial["text"] == "写到一半"
    assert partial["finish_reason"] == "cancelled"
    assert partial["partial"] is True
    assert events[-1].payload["status"] == "cancelled"
    items = _drain(subscriber)
    assert [item.event.type for item in items] == ["turn_start", "text_delta", "turn_end"]
    assert items[1].event.model_dump() == {"type": "text_delta", "text": "写到一半", "revision": 1}
    assert items[2].event.model_dump() == {
        "type": "turn_end",
        "turn_id": items[0].event.model_dump()["turn_id"],
        "status": "cancelled",
    }
    projected = store.project_ui_messages(session_id)
    assert [item.kind for item in projected.items] == ["user", "assistant"]
    answer = projected.items[1]
    assert isinstance(answer, ChatUiAssistantMessage)
    assert answer.text == "写到一半"
    assert answer.partial is True
    assert answer.finish_reason == "cancelled"


def test_provider_failure_persists_partial_and_session_error(
    store: ChatSessionStore,
) -> None:
    """provider 中途失败：已流出前缀落 partial，失败原因落 session/error。"""

    class FailAfterPartial(FakeChatClient):
        def stream_chat(self, **kwargs: object) -> ChatStreamResult:
            on_text = kwargs.get("on_text_delta")
            assert callable(on_text)
            on_text("半截")
            raise ChatProviderError("http_500", "upstream exploded")

    client = FailAfterPartial([])
    loop, registry, broker = _loop(store, client=client)
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="长问题", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    events = store.list_events(session_id)
    assert [event.type for event in events] == [
        "turn/start",
        "user/message",
        "step/start",
        "assistant/message",
        "step/end",
        "session/error",
        "turn/end",
    ]
    partial = events[3].payload
    assert (partial["text"], partial["finish_reason"], partial["partial"]) == (
        "半截",
        "failed",
        True,
    )
    error = events[5].payload
    assert (error["code"], error["stage"], error["recoverable"]) == (
        "http_500",
        "provider",
        False,
    )
    assert events[6].payload["status"] == "failed"
    assert events[6].payload["error"] == {
        "code": "http_500",
        "message": "upstream exploded",
    }
    items = _drain(subscriber)
    assert [item.event.type for item in items] == [
        "turn_start",
        "text_delta",
        "error",
        "turn_end",
    ]
    assert items[2].seq is not None, "session/error 是落库事件，SSE 必须带 id"
    projected = store.project_ui_messages(session_id)
    assert [item.kind for item in projected.items] == ["user", "assistant", "error"]
    answer = projected.items[1]
    assert isinstance(answer, ChatUiAssistantMessage)
    assert answer.partial is True
    assert answer.text == "半截"


def test_length_finish_does_not_execute_a_truncated_tool_call(
    store: ChatSessionStore,
) -> None:
    client = FakeChatClient(
        [
            ChatStreamResult(
                text="半截",
                thinking="",
                tool_calls=[
                    ChatToolCallPlan(call_id="c1", name="get_market_snapshot", arguments="{")
                ],
                finish_reason="length",
                usage=None,
            )
        ]
    )
    executor = FakeToolExecutor({"get_market_snapshot": ChatToolOutcome(content="不应执行")})
    loop, registry, _broker = _loop(store, client=client, executor=executor)
    session_id = store.create_session().session_id

    loop.start_turn(session_id, content="长问题", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    assert executor.batches == [], "截断的 tool_call 不能派发"
    events = store.list_events(session_id)
    answer = next(event for event in events if event.type == "assistant/message")
    assert (answer.payload["text"], answer.payload["finish_reason"]) == ("半截", "length")


def test_stop_between_steps_cancels_before_the_next_provider_call(
    store: ChatSessionStore,
) -> None:
    executor = FakeToolExecutor({"get_market_snapshot": ChatToolOutcome(content="ok")})
    client = FakeChatClient(
        [
            ChatStreamResult(
                text="",
                thinking="",
                tool_calls=[
                    ChatToolCallPlan(call_id="c1", name="get_market_snapshot", arguments="{}")
                ],
                finish_reason="tool_calls",
                usage=None,
            )
        ]
    )
    loop, registry, _broker = _loop(store, client=client, executor=executor)
    session_id = store.create_session().session_id

    # 工具执行结束后、下一 step 前停止：step 边界的轮询点要接住。
    def execute_then_cancel() -> None:
        assert registry.cancel(session_id) is True

    executor.after_execute = execute_then_cancel
    loop.start_turn(session_id, content="查一下", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    types = [event.type for event in store.list_events(session_id)]
    assert types == [
        "turn/start",
        "user/message",
        "step/start",
        "assistant/step",
        "tool/call",
        "tool/result",
        "step/end",
        "turn/end",
    ]
    assert store.list_events(session_id)[-1].payload["status"] == "cancelled"
    assert len(client.calls) == 1, "取消后不再发起下一次 provider 请求"


def test_second_turn_while_active_is_rejected_with_409(store: ChatSessionStore) -> None:
    client = FakeChatClient([_text_result("慢回答")])
    client.gate = threading.Event()
    loop, registry, _broker = _loop(store, client=client)
    session_id = store.create_session().session_id

    loop.start_turn(session_id, content="第一个", referenced_report_ids=[], language=None)
    with pytest.raises(ChatTurnActiveError):
        loop.start_turn(session_id, content="第二个", referenced_report_ids=[], language=None)

    client.gate.set()
    _wait_turn(registry, session_id)
    # 释放后再发即可正常。
    loop.start_turn(session_id, content="第三个", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)
    user_messages = [
        event for event in store.list_events(session_id) if event.type == "user/message"
    ]
    assert len(user_messages) == 2


def test_start_turn_closes_a_stale_open_turn_before_registering(
    store: ChatSessionStore,
) -> None:
    client = FakeChatClient([_text_result("新回答")])
    loop, registry, _broker = _loop(store, client=client)
    session_id = store.create_session().session_id
    store.append_event(session_id, "turn/start", {"turn_id": "t-dead", "model": "deepseek-flash"})

    loop.start_turn(session_id, content="新问题", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    statuses = [
        event.payload.get("status")
        for event in store.list_events(session_id)
        if event.type == "turn/end"
    ]
    assert statuses == ["interrupted", "completed"], "死线程留下的 open turn 先收口，再开新 turn"
    assert store.open_turn_seq(session_id) is None


def test_cancel_registry_helper_reports_and_sets_flag(store: ChatSessionStore) -> None:
    loop, registry, _broker = _loop(store)
    session_id = store.create_session().session_id
    assert registry.cancel(session_id) is False, "没有 active turn 时停止返回 False"
    loop.start_turn(session_id, content="问题", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)
    assert registry.cancel(session_id) is False, "turn 结束后停止也返回 False"


def test_step_notice_fires_once_at_step_eight(store: ChatSessionStore) -> None:
    tool_call = ChatStreamResult(
        text="",
        thinking="",
        tool_calls=[ChatToolCallPlan(call_id="c1", name="noop", arguments="{}")],
        finish_reason="tool_calls",
        usage=None,
    )
    # 7 步工具调用 + 第 8 步给最终回答：软提示恰在第 8 步边界出现一次。
    script: list[ChatStreamResult | Exception] = []
    script.extend([tool_call] * 7)
    script.append(_text_result("终于"))
    client = FakeChatClient(script)
    executor = FakeToolExecutor({"noop": ChatToolOutcome(content="ok")})
    loop, registry, broker = _loop(store, client=client, executor=executor)
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="多查几步", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    notices = [item for item in _drain(subscriber) if item.event.type == "step_notice"]
    assert len(notices) == 1
    assert notices[0].event.model_dump() == {"type": "step_notice", "step": 8}
    assert notices[0].seq is None, "软提示不落库、不带 seq"


def test_compaction_sse_is_forwarded(store: ChatSessionStore) -> None:
    compaction = FakeCompaction()
    compaction.emit = ChatCompactionSse(summary_seq=9, shadowed_count=4)
    loop, registry, broker = _loop(store, compaction=compaction)
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="问题", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    items = _drain(subscriber)
    compactions = [item for item in items if item.event.type == "compaction"]
    assert len(compactions) == 1
    assert compactions[0].event.model_dump() == {
        "type": "compaction",
        "summary_seq": 9,
        "shadowed_count": 4,
    }


def test_start_turn_on_missing_session_raises_key_error(store: ChatSessionStore) -> None:
    loop, _registry, _broker = _loop(store)
    with pytest.raises(KeyError):
        loop.start_turn("chat_missing", content="x", referenced_report_ids=[], language=None)


def test_session_model_overrides_the_global_default(store: ChatSessionStore) -> None:
    client = FakeChatClient([_text_result("好")])
    loop, registry, _broker = _loop(store, client=client)
    session = store.create_session()
    store.save_session(session.model_copy(update={"model": "deepseek-v4-pro"}))

    loop.start_turn(session.session_id, content="问题", referenced_report_ids=[], language=None)
    _wait_turn(registry, session.session_id)

    assert client.calls[0]["model"] == "deepseek-v4-pro"
    # turn/start 事件里记的是本次实际用的模型。
    turn_start = store.list_events(session.session_id)[0]
    assert turn_start.payload["model"] == "deepseek-v4-pro"
