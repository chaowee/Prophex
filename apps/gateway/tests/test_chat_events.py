"""Chat 事件日志：追加语义与模型历史投影。

钉：**追加语义**（seq 单调、自动标题只认未命名哨兵、启动收口）；**模型历史投影**
（thinking 不回传、tool_calls 由投影合成、裁剪替换、缺结果不假装成功、摘要遮挡）。
UI 投影（终态提示/轨迹归并/语言渲染/缓存）在 `test_chat_projection.py`；存储层的
主键/外键守卫在 `test_chat_schema.py`，不在这里重复。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import pytest

from prophex_gateway.services.chat.session_store import (
    TOOL_OUTCOME_UNKNOWN_CONTENT,
    ChatEventUnknownType,
    ChatSessionStore,
    generate_session_title,
)
from prophex_gateway.services.infra.storage import SQLiteStorage


@pytest.fixture()
def gateway_storage(tmp_path: Path) -> Iterator[SQLiteStorage]:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    try:
        yield storage
    finally:
        storage.close()


@pytest.fixture()
def store(gateway_storage: SQLiteStorage) -> ChatSessionStore:
    return ChatSessionStore(gateway_storage)


def _session(store: ChatSessionStore) -> str:
    return store.create_session().session_id


# --- 标题 ---


def test_generate_session_title_folds_whitespace_and_truncates() -> None:
    assert generate_session_title("  帮我看看\n\n BTC   最近走势  ") == "帮我看看 BTC 最近走势"
    assert len(generate_session_title("字" * 100)) == 30
    # 没有可用正文就保持未命名（空串哨兵）；默认名是界面按语言渲染的，不落库。
    assert generate_session_title("   ") == ""
    assert generate_session_title(None) == ""


def test_first_user_message_titles_the_session_but_second_does_not_retitle(
    store: ChatSessionStore,
) -> None:
    session = store.create_session()
    store.append_user_message(
        session.session_id, content="第一问", referenced_report_ids=[], language=None
    )
    titled = store.get_session(session.session_id)
    assert titled is not None and titled.title == "第一问"

    store.append_user_message(
        session.session_id, content="第二问", referenced_report_ids=[], language=None
    )
    kept = store.get_session(session.session_id)
    assert kept is not None and kept.title == "第一问"


def test_manual_rename_is_not_overwritten_by_auto_title(store: ChatSessionStore) -> None:
    session = store.create_session(title="我的问题")
    store.append_user_message(
        session.session_id, content="自动标题不应覆盖它", referenced_report_ids=[], language=None
    )
    kept = store.get_session(session.session_id)
    assert kept is not None and kept.title == "我的问题"


def test_empty_first_message_keeps_the_session_untitled(store: ChatSessionStore) -> None:
    session = store.create_session()
    store.append_user_message(
        session.session_id, content="  ", referenced_report_ids=[], language=None
    )
    kept = store.get_session(session.session_id)
    assert kept is not None and kept.title == ""


# --- 追加与 seq ---


def test_unknown_event_type_fails_closed_unless_ignorable(
    store: ChatSessionStore, gateway_storage: SQLiteStorage
) -> None:
    session_id = store.create_session().session_id
    gateway_storage.append_chat_event(
        session_id=session_id,
        seq=1,
        event_id="evt_future",
        event_type="future/thing",
        payload_json="{}",
        created_at="2026-11-08T00:00:00+00:00",
        format_version=1,
        ignorable=0,
    )
    with pytest.raises(ChatEventUnknownType):
        store.list_events(session_id)

    ignorable_session = store.create_session().session_id
    gateway_storage.append_chat_event(
        session_id=ignorable_session,
        seq=1,
        event_id="evt_optional",
        event_type="future/optional",
        payload_json="{}",
        created_at="2026-11-08T00:00:00+00:00",
        format_version=1,
        ignorable=1,
    )
    events = store.list_events(ignorable_session)
    assert [(event.type, event.ignorable) for event in events] == [("future/optional", True)]
    assert store.project_ui_messages(ignorable_session).items == [], "未知可跳过事件不投影"


def test_append_event_serializes_datetime_payload_as_iso(
    store: ChatSessionStore,
) -> None:
    session_id = store.create_session().session_id
    at = datetime(2026, 11, 8, 12, 0, tzinfo=UTC)

    store.append_event(session_id, "tool/result", {"meta": {"updated_at": at}})

    event = store.list_events(session_id)[0]
    meta = cast(dict[str, object], event.payload["meta"])
    assert meta["updated_at"] == "2026-11-08T12:00:00+00:00"


def test_close_open_turn_fills_recorded_tool_call_with_unknown_result(
    store: ChatSessionStore,
) -> None:
    session_id = store.create_session().session_id
    store.append_event(session_id, "turn/start", {"turn_id": "t1", "model": "m"})
    store.append_event(session_id, "step/start", {"turn_id": "t1", "step": 1})
    store.append_event(
        session_id,
        "assistant/step",
        {
            "turn_id": "t1",
            "step": 1,
            "text": "",
            "tool_calls": [{"call_id": "c1", "name": "get_market_snapshot", "arguments": "{}"}],
        },
    )
    store.append_event(
        session_id,
        "tool/call",
        {
            "call_id": "c1",
            "name": "get_market_snapshot",
            "arguments": "{}",
            "step": 1,
        },
    )

    assert store.close_open_turn(session_id) == "t1"

    events = store.list_events(session_id)
    result = next(event for event in events if event.type == "tool/result")
    assert result.payload["call_id"] == "c1"
    assert result.payload["is_error"] is True
    assert result.payload["meta"] == {
        "recovered": True,
        "code": "TOOL_OUTCOME_UNKNOWN",
    }
    assert events[-1].type == "turn/end"
    assert events[-1].payload["status"] == "interrupted"
    messages = store.project_model_history(session_id)
    tool_message = next(message for message in messages if message.get("tool_call_id") == "c1")
    assert "TOOL_OUTCOME_UNKNOWN" in str(tool_message["content"])


def test_close_open_turn_fills_a_call_that_never_reached_tool_call(
    store: ChatSessionStore,
) -> None:
    session_id = store.create_session().session_id
    store.append_event(session_id, "turn/start", {"turn_id": "t2", "model": "m"})
    store.append_event(session_id, "step/start", {"turn_id": "t2", "step": 1})
    store.append_event(
        session_id,
        "assistant/step",
        {
            "turn_id": "t2",
            "step": 1,
            "text": "",
            "tool_calls": [
                {"call_id": "c2", "name": "get_kline_range", "arguments": '{"symbol":"BTCUSDT"}'}
            ],
        },
    )

    store.close_open_turn(session_id)

    events = store.list_events(session_id)
    call_index = next(index for index, event in enumerate(events) if event.type == "tool/call")
    result_index = next(index for index, event in enumerate(events) if event.type == "tool/result")
    assert call_index < result_index
    call = events[call_index]
    assert call.payload["call_id"] == "c2"
    assert call.payload["name"] == "get_kline_range"
    assert call.payload["arguments"] == '{"symbol":"BTCUSDT"}'
    result = events[result_index]
    meta = result.payload["meta"]
    assert isinstance(meta, dict)
    assert meta["code"] == "TOOL_NOT_STARTED"
    assert "TOOL_NOT_STARTED" in str(result.payload["content"])


def test_gateway_storage_keeps_ignorable_default_zero(gateway_storage: SQLiteStorage) -> None:
    gateway_storage.upsert_chat_session(
        session_id="s1",
        title="会话",
        model=None,
        web_enabled=False,
        created_at="2026-11-08T00:00:00+00:00",
        updated_at="2026-11-08T00:00:00+00:00",
    )
    gateway_storage.append_chat_event(
        session_id="s1",
        seq=1,
        event_id="evt_1",
        event_type="turn/start",
        payload_json="{}",
        created_at="2026-11-08T00:00:00+00:00",
    )
    row = gateway_storage.list_chat_events("s1")[0]
    assert int(row["ignorable"]) == 0


def test_events_get_monotonic_seq_and_events_bump_session_updated_at(
    store: ChatSessionStore,
) -> None:
    session = store.create_session()
    before = store.get_session(session.session_id)
    assert before is not None

    seq1 = store.append_event(session.session_id, "turn/start", {"turn_id": "t1"})
    seq2 = store.append_event(session.session_id, "turn/end", {"turn_id": "t1"})
    assert (seq1, seq2) == (1, 2)

    after = store.get_session(session.session_id)
    assert after is not None
    assert after.updated_at >= before.updated_at, "来过事件的会话要浮到列表前面"

    events = store.list_events(session.session_id)
    assert [event.type for event in events] == ["turn/start", "turn/end"]


def test_append_event_to_a_deleted_session_raises(
    store: ChatSessionStore,
) -> None:
    import sqlite3

    session = store.create_session()
    store.delete_session(session.session_id)
    with pytest.raises(sqlite3.IntegrityError):
        store.append_event(session.session_id, "turn/start", {})


def test_unknown_event_types_are_rejected_on_write(store: ChatSessionStore) -> None:
    session = _session(store)
    with pytest.raises(ValueError):
        store.append_event(session, "typo/event", {})
    assert all(event.type != "typo/event" for event in store.list_events(session))


# --- 启动收口 ---


def test_close_interrupted_turns_closes_only_open_turns(store: ChatSessionStore) -> None:
    open_session = _session(store)
    store.append_event(open_session, "turn/start", {"turn_id": "t-open", "model": "deepseek-flash"})

    healthy_session = _session(store)
    store.append_event(healthy_session, "turn/start", {"turn_id": "t-done"})
    store.append_event(healthy_session, "turn/end", {"turn_id": "t-done", "status": "completed"})

    closed = store.close_interrupted_turns()

    assert closed == [(open_session, "t-open")]
    events = store.list_events(open_session)
    assert events[-1].type == "turn/end"
    assert events[-1].payload["status"] == "interrupted"
    assert events[-1].payload["turn_id"] == "t-open"
    # 健康会话一个字节不动。
    assert [event.type for event in store.list_events(healthy_session)] == [
        "turn/start",
        "turn/end",
    ]
    assert store.open_turn_id(open_session) is None


def test_close_interrupted_turns_is_idempotent(store: ChatSessionStore) -> None:
    session = _session(store)
    store.append_event(session, "turn/start", {"turn_id": "t1"})
    assert len(store.close_interrupted_turns()) == 1
    assert store.close_interrupted_turns() == []


# --- 模型历史投影 ---


def test_model_history_excludes_thinking_and_turn_bookkeeping(store: ChatSessionStore) -> None:
    session = _session(store)
    store.append_event(session, "turn/start", {"turn_id": "t1", "model": "m"})
    store.append_event(session, "user/message", {"message_id": "m1", "content": "问题"})
    store.append_event(session, "assistant/thinking", {"turn_id": "t1", "text": "推理过程"})
    store.append_event(
        session, "assistant/message", {"message_id": "a1", "text": "回答", "finish_reason": "stop"}
    )
    store.append_event(session, "turn/end", {"turn_id": "t1", "status": "completed"})

    history = store.project_model_history(session)
    assert history == [
        {"role": "user", "content": "问题"},
        {"role": "assistant", "content": "回答"},
    ], "thinking 不回传 provider，turn 收发不进消息"


def test_model_history_synthesces_tool_call_pairs(store: ChatSessionStore) -> None:
    session = _session(store)
    store.append_event(session, "user/message", {"message_id": "m1", "content": "两个都查"})
    store.append_event(
        session, "tool/call", {"call_id": "c1", "name": "tool_a", "arguments": '{"x":1}', "step": 1}
    )
    store.append_event(
        session, "tool/call", {"call_id": "c2", "name": "tool_b", "arguments": '{"y":2}', "step": 1}
    )
    store.append_event(
        session, "tool/result", {"call_id": "c1", "content": "结果一", "is_error": False}
    )
    store.append_event(
        session, "tool/result", {"call_id": "c2", "content": "结果二", "is_error": False}
    )
    store.append_event(
        session,
        "assistant/message",
        {"message_id": "a1", "text": "都查完了", "finish_reason": "stop"},
    )

    history = store.project_model_history(session)
    assert [message["role"] for message in history] == [
        "user",
        "assistant",
        "tool",
        "tool",
        "assistant",
    ]
    synthesized = history[1]
    assert synthesized["content"] is None
    tool_calls = synthesized["tool_calls"]
    assert isinstance(tool_calls, list) and all(isinstance(call, dict) for call in tool_calls)
    calls = cast(list[dict[str, object]], tool_calls)
    functions = [cast(dict[str, object], call["function"]) for call in calls]
    assert [call["id"] for call in calls] == ["c1", "c2"]
    assert [function["name"] for function in functions] == ["tool_a", "tool_b"]
    assert [message["content"] for message in history[2:4]] == ["结果一", "结果二"]
    assert [message["tool_call_id"] for message in history[2:4]] == ["c1", "c2"]


def test_model_history_missing_result_becomes_unknown_error(store: ChatSessionStore) -> None:
    """有调用无结果：合成 TOOL_OUTCOME_UNKNOWN，不假装成功、也不悬空调用（设计 §4.2）。"""
    session = _session(store)
    store.append_event(session, "user/message", {"message_id": "m1", "content": "查"})
    store.append_event(
        session, "tool/call", {"call_id": "c1", "name": "tool_a", "arguments": "{}", "step": 1}
    )

    history = store.project_model_history(session)
    assert len(history) == 3
    tool_calls = history[1]["tool_calls"]
    assert isinstance(tool_calls, list) and len(tool_calls) == 1
    first_call = tool_calls[0]
    assert isinstance(first_call, dict) and first_call["id"] == "c1"
    assert history[2] == {
        "role": "tool",
        "tool_call_id": "c1",
        "content": TOOL_OUTCOME_UNKNOWN_CONTENT,
    }


def test_model_history_pruned_result_replaces_the_original(store: ChatSessionStore) -> None:
    session = _session(store)
    store.append_event(session, "user/message", {"message_id": "m1", "content": "查"})
    store.append_event(
        session,
        "tool/call",
        {"call_id": "c1", "name": "get_kline_range", "arguments": "{}", "step": 1},
    )
    original_seq = store.append_event(
        session, "tool/result", {"call_id": "c1", "content": "x" * 10000, "is_error": False}
    )
    store.append_event(
        session,
        "tool/result_pruned",
        {
            "original_seq": original_seq,
            "call_id": "c1",
            "content": "【已裁剪】原 10000 字符",
            "chars_before": 10000,
            "chars_after": 20,
        },
    )

    history = store.project_model_history(session)
    assert history[-1]["content"] == "【已裁剪】原 10000 字符"
    # 日志原文一个字不动：裁剪只活在投影里。
    original = store.list_events(session)[-2]
    assert len(str(original.payload["content"])) == 10000


def test_model_history_shadows_everything_before_the_last_summary(
    store: ChatSessionStore,
) -> None:
    session = _session(store)
    store.append_event(session, "user/message", {"message_id": "m1", "content": "旧问题"})
    store.append_event(
        session,
        "assistant/message",
        {"message_id": "a1", "text": "旧回答", "finish_reason": "stop"},
    )
    store.append_event(
        session,
        "compaction/summary",
        {"summary": "此前讨论了 BTC", "shadowed_seqs": [1, 2], "reference_report_ids": []},
    )
    store.append_event(session, "user/message", {"message_id": "m2", "content": "新问题"})

    history = store.project_model_history(session)
    assert history == [
        {"role": "user", "content": "【早期对话压缩摘要（其后对话从本摘要继续）】\n此前讨论了 BTC"},
        {"role": "user", "content": "新问题"},
    ]


def test_model_history_reference_blocks_with_and_without_snapshot(
    store: ChatSessionStore,
) -> None:
    session = _session(store)
    store.append_event(session, "user/message", {"message_id": "m1", "content": "看报告"})
    store.append_event(
        session,
        "reference/report",
        {"report_id": "rpt_ok", "report": {"title": "日报"}, "inputs": {"symbol": "BTCUSDT"}},
    )
    store.append_event(
        session,
        "reference/report",
        {
            "report_id": "rpt_old2",
            "report": {"title": "旧日报"},
            "inputs": None,
            "unavailable_reason": "not_captured",
        },
    )
    store.append_event(
        session,
        "reference/report",
        {"report_id": "rpt_missing", "report": None, "unavailable_reason": "missing"},
    )

    history = store.project_model_history(session)
    assert history[0] == {"role": "user", "content": "看报告"}
    available = history[1]["content"]
    assert str(available).startswith("【引用报告 rpt_ok（引用时刻的成品与输入快照）】")
    assert "日报" in str(available) and "BTCUSDT" in str(available)
    # 旧报告没有输入快照：成品仍然要给，不能整份引用判死。
    old = str(history[2]["content"])
    assert old.startswith("【引用报告 rpt_old2（引用时刻的成品；输入快照不可用：not_captured）】")
    assert "旧日报" in old
    assert history[3]["content"] == "【引用报告 rpt_missing：不可用（missing）】"
