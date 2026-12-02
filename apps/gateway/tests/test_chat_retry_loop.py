"""step 级重试：只在首 token 之前重试，且最多两次。

已流出的正文不自动重放；不可重试的 401 不重试。测试把退避压到 0，但保留真实的
次数上限（`_fast_retry` 在第三次返回 None）。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from chat_harness import FakeChatClient, _drain, _loop, _text_result, _wait_turn

from prophex_gateway.services.chat.provider import ChatProviderError
from prophex_gateway.services.chat.retry_policy import ChatRetry
from prophex_gateway.services.chat.session_store import ChatSessionStore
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


def _fast_retry(retry_index: int) -> ChatRetry | None:
    """测试用零延迟重试，但保留真实的两次上限。"""
    if retry_index >= 2:
        return None
    return ChatRetry(attempt=retry_index + 1, delay_seconds=0.0)


def test_retryable_provider_error_retries_before_any_output(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("prophex_gateway.services.chat.step_runner.next_retry", _fast_retry)
    client = FakeChatClient(
        [
            ChatProviderError("http_5xx_server"),
            ChatProviderError("stream_closed"),
            _text_result("好的"),
        ]
    )
    loop, registry, broker = _loop(store, client=client)
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="在吗", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    assert len(client.calls) == 3, "两次可重试错误后应自动重试到成功"
    events = store.list_events(session_id)
    step_end = next(event for event in events if event.type == "step/end")
    assert step_end.payload["attempts"] == 3
    assert step_end.payload["retry_codes"] == ["http_5xx_server", "stream_closed"]
    items = _drain(subscriber)
    notices = [item.event for item in items if item.event.type == "notice"]
    assert [notice.model_dump()["kind"] for notice in notices] == ["retry", "retry"]
    assert [item.event.type for item in items][-1] == "turn_end"


def test_non_retryable_provider_error_does_not_retry(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("prophex_gateway.services.chat.step_runner.next_retry", _fast_retry)
    client = FakeChatClient([ChatProviderError("http_401_unauthorized")])
    loop, registry, broker = _loop(store, client=client)
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="在吗", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    assert len(client.calls) == 1
    items = _drain(subscriber)
    assert not [item for item in items if item.event.type == "notice"]
    assert items[-1].event.type == "turn_end"


def test_retry_exhaustion_reports_the_provider_error(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("prophex_gateway.services.chat.step_runner.next_retry", _fast_retry)
    client = FakeChatClient([ChatProviderError("http_429_rate_limited", "慢一点")] * 3)
    loop, registry, broker = _loop(store, client=client)
    session_id = store.create_session().session_id
    subscriber = broker.subscribe(session_id)

    loop.start_turn(session_id, content="问题", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    items = _drain(subscriber)
    assert [item.event.type for item in items] == [
        "turn_start",
        "notice",
        "notice",
        "error",
        "turn_end",
    ], "429 先自动重试两次，耗尽后才报错"
    assert items[3].event.model_dump() == {
        "type": "error",
        "code": "http_429_rate_limited",
        "message": "慢一点",
        "recoverable": True,
    }
    assert items[4].event.model_dump()["status"] == "failed"
    assert store.list_events(session_id)[-1].payload["status"] == "failed"
