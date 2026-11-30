"""硬预算与重复工具提醒。

钉：步数/工具批/墙钟三个上限都在派发前生效，超限写 `budget_exhausted` 并以
failed 收尾；同 tool+args 连续 3 次时，下一步的 `step/start` 带提醒并入入模型历史。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from chat_harness import FakeChatClient, FakeToolExecutor, _drain, _loop, _text_result, _wait_turn

from prophex_gateway.models.chat import ChatToolCallPlan, ChatToolOutcome
from prophex_gateway.services.chat.provider import ChatStreamResult
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.turn_budget import TurnBudget
from prophex_gateway.services.infra.storage import SQLiteStorage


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


def _tool_call_result(
    call_id: str, *, name: str = "get_market_snapshot", arguments: str = "{}"
) -> ChatStreamResult:
    return ChatStreamResult(
        text="",
        thinking="",
        tool_calls=[ChatToolCallPlan(call_id=call_id, name=name, arguments=arguments)],
        finish_reason="tool_calls",
        usage=None,
    )


def test_turn_budget_stops_after_max_steps(store: ChatSessionStore) -> None:
    client = FakeChatClient(
        [
            _tool_call_result("c1"),
            _tool_call_result("c2"),
            _tool_call_result("c3"),
        ]
    )
    executor = FakeToolExecutor(
        {"get_market_snapshot": ChatToolOutcome(content="{}", is_error=False)}
    )
    loop, registry, broker = _loop(
        store,
        client=client,
        executor=executor,
        turn_budget_factory=lambda: TurnBudget(max_steps=2, max_tool_calls=100),
    )
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="循环", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    assert len(client.calls) == 2, "第三步开始前应被预算挡住"
    events = store.list_events(session_id)
    budget_error = next(event for event in events if event.type == "session/error")
    assert budget_error.payload["code"] == "budget_exhausted"
    assert events[-1].type == "turn/end"
    assert events[-1].payload["status"] == "failed"
    _drain(subscriber)


def test_turn_budget_stops_before_a_tool_batch(store: ChatSessionStore) -> None:
    checks = [
        ChatToolCallPlan(call_id="c1", name="get_market_snapshot", arguments="{}"),
        ChatToolCallPlan(call_id="c2", name="get_market_snapshot", arguments="{}"),
    ]
    client = FakeChatClient(
        [
            ChatStreamResult(
                text="",
                thinking="",
                tool_calls=checks,
                finish_reason="tool_calls",
                usage=None,
            )
        ]
    )
    executor = FakeToolExecutor(
        {"get_market_snapshot": ChatToolOutcome(content="{}", is_error=False)}
    )
    loop, registry, broker = _loop(
        store,
        client=client,
        executor=executor,
        turn_budget_factory=lambda: TurnBudget(max_steps=10, max_tool_calls=1),
    )
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="工具太多", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    assert executor.batches == [], "超预算的工具批不应执行"
    events = store.list_events(session_id)
    assert any(
        event.type == "session/error" and event.payload["code"] == "budget_exhausted"
        for event in events
    )
    _drain(subscriber)


def test_turn_budget_wall_clock_blocks_before_first_step(store: ChatSessionStore) -> None:
    client = FakeChatClient([_text_result("不该被调用")])
    loop, registry, broker = _loop(
        store,
        client=client,
        turn_budget_factory=lambda: TurnBudget(max_wall_seconds=-1),
    )
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="慢", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    assert client.calls == []
    events = store.list_events(session_id)
    assert any(
        event.type == "session/error" and event.payload["code"] == "budget_exhausted"
        for event in events
    )
    _drain(subscriber)


def test_repeat_tool_notice_reaches_next_step_model_history(store: ChatSessionStore) -> None:
    client = FakeChatClient(
        [
            _tool_call_result("c1"),
            _tool_call_result("c2"),
            _tool_call_result("c3"),
            _text_result("完成"),
        ]
    )
    executor = FakeToolExecutor(
        {"get_market_snapshot": ChatToolOutcome(content="{}", is_error=False)}
    )
    loop, registry, broker = _loop(
        store,
        client=client,
        executor=executor,
        turn_budget_factory=lambda: TurnBudget(max_steps=10, max_tool_calls=100),
    )
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="重复", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    events = store.list_events(session_id)
    notices = [
        event for event in events if event.type == "step/start" and event.payload.get("loop_notice")
    ]
    assert notices, "第 4 步的 step/start 应带 repeat notice"
    assert "已连续调用 3 次" in str(notices[0].payload["loop_notice"])
    messages = store.project_model_history(session_id)
    assert any(
        message.get("role") == "user" and "[系统提醒]" in str(message.get("content"))
        for message in messages
    )
    items = _drain(subscriber)
    assert any(
        item.event.type == "notice" and item.event.model_dump().get("kind") == "repeat_tool"
        for item in items
    )
