"""Chat SSE 流与事件重放测试（broker 生命周期、队列溢出、重放映射、去重与关闭哨兵）。"""

from __future__ import annotations

import asyncio
import queue
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.api.routers._chat_stream import (
    format_sse,
    live_stream,
    replay_items,
    replay_then_live_stream,
)
from prophex_gateway.models.chat import (
    ChatTextDeltaSse,
    ChatTurnEndSse,
    ChatTurnStartSse,
)
from prophex_gateway.services.chat.session_store import ChatEventRecord
from prophex_gateway.services.chat.turn_bus import (
    ChatEventBroker,
    ChatSseItem,
    ChatSubscriberItem,
)

pytestmark = pytest.mark.usefixtures("isolated_rate_limit_buckets")


@pytest.fixture()
def runtime(client: TestClient) -> Any:
    return cast(Any, cast(FastAPI, client.app).state.runtime)


def _auth() -> dict[str, str]:
    return {"X-Prophex-Token": "prophex-local-test-token"}


def _create_session(client: TestClient) -> str:
    response = client.post("/api/v1/chat/sessions", json=None, headers=_auth())
    assert response.status_code == 200, response.text
    return str(response.json()["data"]["session_id"])


def _collect_async(gen: Any) -> list[str]:
    async def _run() -> list[str]:
        return [chunk async for chunk in gen]

    return asyncio.run(_run())


def test_turn_lifecycle_streams_to_a_broker_subscriber(client: TestClient, runtime: Any) -> None:
    """无 key 的真实路径：turn_start -> error(api_key_missing) -> turn_end failed。"""
    session_id = _create_session(client)
    subscriber = runtime.chat_event_broker.subscribe(session_id)
    turn_id = runtime.chat_agent_loop.start_turn(
        session_id, content="你好", referenced_report_ids=[], language=None
    )
    events: list[dict[str, Any]] = []
    while True:
        item = subscriber.get(timeout=10)
        assert item is not None, "收到关闭哨兵但还没等到 turn_end"
        events.append(item.event.model_dump())
        if item.event.type == "turn_end":
            break
    types = [event["type"] for event in events]
    assert types[0] == "turn_start"
    assert "error" in types
    assert types[-1] == "turn_end"
    error = next(event for event in events if event["type"] == "error")
    assert error["code"] == "api_key_missing"
    turn_start = events[0]
    assert turn_start["turn_id"] == turn_id
    projection = client.get(f"/api/v1/chat/sessions/{session_id}/messages", headers=_auth()).json()[
        "data"
    ]
    kinds = [item["kind"] for item in projection["items"]]
    assert "user" in kinds
    assert "assistant" not in kinds


def test_live_stream_reports_overflow_then_closes() -> None:
    broker = ChatEventBroker(max_queue_size=1)
    subscriber = broker.subscribe("chat_slow")
    broker.publish("chat_slow", ChatSseItem(seq=1, event=ChatTextDeltaSse(text="一")))
    broker.publish("chat_slow", ChatSseItem(seq=2, event=ChatTextDeltaSse(text="二")))
    runtime = type("RuntimeStub", (), {"chat_event_broker": broker, "settings_service": None})()

    chunks = _collect_async(live_stream(cast(Any, runtime), "chat_slow", subscriber))
    assert len(chunks) == 1
    assert "stream_overflow" in chunks[0]
    assert "text_delta" not in chunks[0]


def test_replay_items_map_persisted_events_to_sse(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    store = runtime.chat_store
    store.append_event(session_id, "turn/start", {"turn_id": "t1", "model": "deepseek-flash"})
    store.append_event(
        session_id,
        "tool/call",
        {"call_id": "c1", "name": "get_kline_range", "arguments": "{}", "step": 1},
    )
    store.append_event(
        session_id,
        "tool/result",
        {
            "call_id": "c1",
            "content": "x",
            "is_error": False,
            "as_of": "10:00",
            "source": "market_store",
            "truncated": False,
        },
    )
    store.append_event(
        session_id, "user/message", {"message_id": "m1", "content": "不该出现在重放里"}
    )
    store.append_event(session_id, "turn/end", {"turn_id": "t1", "status": "completed"})

    items = replay_items(runtime, session_id, 0)
    types = [item.event.type for item in items]
    assert types == ["turn_start", "tool_start", "tool_result", "turn_end"], (
        "user/message 不进重放；其余按 seq 顺序"
    )
    assert [item.seq for item in items] == [1, 2, 3, 5], "每个重放项带落库 seq"
    tool_result = items[2].event
    assert tool_result.model_dump()["name"] == "get_kline_range", (
        "重放的 tool_result 名字从配对的 call 里取"
    )
    tail = replay_items(runtime, session_id, 3)
    assert [item.event.type for item in tail] == ["turn_end"]


def test_replay_items_map_compaction_and_error_events(client: TestClient, runtime: Any) -> None:
    session_id = _create_session(client)
    store = runtime.chat_store
    store.append_event(session_id, "compaction/summary", {"summary": "s", "shadowed_seqs": [1, 2]})
    store.append_event(session_id, "session/error", {"code": "boom", "message": "坏了"})

    items = replay_items(runtime, session_id, 0)
    assert [item.event.type for item in items] == ["compaction", "error"]
    assert items[0].event.model_dump() == {
        "type": "compaction",
        "summary_seq": items[0].seq,
        "shadowed_count": 2,
    }
    assert items[1].event.model_dump() == {
        "type": "error",
        "code": "boom",
        "message": "坏了",
        "recoverable": False,
    }


def test_format_sse_carries_seq_as_id_and_bare_deltas() -> None:
    turn_end = format_sse(
        ChatSseItem(seq=7, event=ChatTurnEndSse(turn_id="t1", status="completed"))
    )
    assert turn_end.startswith("id: 7\n"), "落库事件带 id=seq（续传去重的锚点）"
    assert '"turn_end"' in turn_end

    delta = format_sse(ChatSseItem(seq=None, event=ChatTextDeltaSse(text="你")))
    assert not delta.startswith("id:"), "delta 不带 id"


def test_replay_then_live_stream_dedupes_and_unsubscribes() -> None:
    class FakeStore:
        def list_events(self, session_id: str, *, after_seq: int = 0) -> list[ChatEventRecord]:
            assert after_seq == 0
            return [
                ChatEventRecord(
                    seq=2,
                    event_id="e2",
                    type="turn/start",
                    payload={"turn_id": "t-replay", "model": "deepseek-flash"},
                    created_at="now",
                )
            ]

    class FakeBroker:
        unsubscribed = False

        def unsubscribe(self, session_id: str, subscriber: object) -> None:
            self.unsubscribed = True

    broker = FakeBroker()
    fake_runtime = SimpleNamespace(chat_store=FakeStore(), chat_event_broker=broker)
    subscriber: queue.Queue[ChatSubscriberItem] = queue.Queue()
    subscriber.put(ChatSseItem(seq=2, event=ChatTurnStartSse(turn_id="dup", model="m")))
    subscriber.put(ChatSseItem(seq=3, event=ChatTurnEndSse(turn_id="t-live", status="completed")))
    subscriber.put(None)

    chunks = _collect_async(replay_then_live_stream(cast(Any, fake_runtime), "chat", subscriber, 0))

    assert len(chunks) == 2, "重放已覆盖的 seq 跳过；更新的实时事件继续发"
    assert "t-replay" in chunks[0]
    assert "t-live" in chunks[1]
    assert broker.unsubscribed is True, "生成器结束必须清理订阅"


def test_live_stream_ends_on_the_close_sentinel(client: TestClient) -> None:
    """`live_stream` 的有限性：哨兵（unsubscribe 的产物）终结流，且退出时清理订阅。"""
    broker = ChatEventBroker()
    session_id = "chat_test"
    subscriber = broker.subscribe(session_id)
    subscriber.put(ChatSseItem(seq=None, event=ChatTextDeltaSse(text="片段")))
    subscriber.put(None)

    fake_runtime = cast(Any, SimpleNamespace(chat_event_broker=broker))
    chunks = _collect_async(live_stream(fake_runtime, session_id, subscriber))

    assert len(chunks) == 1
    assert '"text"' in chunks[0] and "片段" in chunks[0]
