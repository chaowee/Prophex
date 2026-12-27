"""Chat 的 UI 投影：思考/轨迹归并、终态提示、压缩分隔条、生成中占位与语言渲染。

钉：系统撰写的文案（turn 终态提示、session/error、工具错误预览）按当前语言渲染——
事件只存语义面，读取时取句子，语言切换后历史不残留旧语言；会话内容原样透出。
坏行不炸投影；投影缓存按 (最大 seq, 语言) 失效。模型历史投影在 `test_chat_events.py`。
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from prophex_gateway.models.chat import (
    ChatUiAssistantMessage,
    ChatUiCompactionSeparator,
    ChatUiErrorItem,
    ChatUiGenerating,
    ChatUiTurnNotice,
)
from prophex_gateway.services.chat.session_store import (
    ChatEventFormatUnsupported,
    ChatEventRecord,
    ChatSessionStore,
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


def test_ui_projection_groups_thinking_and_tool_trace_into_the_answer(
    store: ChatSessionStore,
) -> None:
    session = _session(store)
    store.append_event(session, "turn/start", {"turn_id": "t1", "model": "deepseek-flash"})
    store.append_user_message(
        session, content="看看 BTC", referenced_report_ids=["rpt_a"], language=None
    )
    store.append_event(
        session,
        "reference/report",
        {"report_id": "rpt_a", "report": {"title": "BTC 日报"}, "inputs": {}},
    )
    store.append_event(
        session,
        "tool/call",
        {
            "call_id": "c1",
            "name": "get_market_snapshot",
            "arguments": '{"symbol": "BTCUSDT"}',
            "step": 1,
        },
    )
    store.append_event(
        session,
        "tool/result",
        {
            "call_id": "c1",
            "content": "价格 68000",
            "is_error": False,
            "as_of": "10:32",
            "source": "market_store",
            "truncated": False,
        },
    )
    store.append_event(session, "assistant/thinking", {"turn_id": "t1", "text": "先看价格"})
    store.append_event(
        session,
        "assistant/message",
        {"message_id": "m1", "text": "BTC 当前 68000。", "finish_reason": "stop"},
    )
    store.append_event(session, "turn/end", {"turn_id": "t1", "status": "completed"})

    projection = store.project_ui_messages(session)
    assert [item.kind for item in projection.items] == ["user", "assistant"]
    assert projection.referenced_reports == {"rpt_a": "BTC 日报"}
    answer = projection.items[1]
    assert isinstance(answer, ChatUiAssistantMessage)
    assert answer.thinking == "先看价格"
    assert answer.text == "BTC 当前 68000。"
    assert len(answer.tool_trace) == 1
    trace = answer.tool_trace[0]
    assert (trace.call_id, trace.name, trace.is_error) == ("c1", "get_market_snapshot", False)
    assert trace.as_of == "10:32"
    assert trace.result_preview == "价格 68000"
    assert trace.arguments_summary == '{"symbol": "BTCUSDT"}'


def test_ui_projection_marks_error_tools_and_skips_orphan_results(
    store: ChatSessionStore,
) -> None:
    session = _session(store)
    store.append_event(
        session, "tool/result", {"call_id": "ghost", "content": "孤儿", "is_error": False}
    )
    store.append_event(
        session,
        "tool/call",
        {"call_id": "c1", "name": "get_derivatives", "arguments": "{}", "step": 1},
    )
    store.append_event(
        session, "tool/result", {"call_id": "c1", "content": "上游 500", "is_error": True}
    )
    store.append_event(
        session,
        "assistant/message",
        {"message_id": "m1", "text": "工具失败了。", "finish_reason": None},
    )

    projection = store.project_ui_messages(session)
    answer = projection.items[0]
    assert isinstance(answer, ChatUiAssistantMessage)
    assert len(answer.tool_trace) == 1, "孤儿结果不渲染（没有可配对的调用）"
    assert answer.tool_trace[0].is_error is True
    assert answer.tool_trace[0].result_preview == "上游 500"


def test_ui_projection_shows_compaction_separator_and_generating_placeholder(
    store: ChatSessionStore,
) -> None:
    session = _session(store)
    store.append_event(
        session,
        "compaction/summary",
        {"summary": "摘要内容", "shadowed_seqs": [1, 2, 3], "reference_report_ids": []},
    )
    open_session = _session(store)
    store.append_event(
        open_session, "turn/start", {"turn_id": "t-live", "model": "deepseek-v4-pro"}
    )

    done = store.project_ui_messages(session)
    assert [item.kind for item in done.items] == ["compaction"]
    separator = done.items[0]
    assert isinstance(separator, ChatUiCompactionSeparator)
    assert separator.shadowed_count == 3
    assert separator.summary == "摘要内容"

    live = store.project_ui_messages(open_session)
    assert [item.kind for item in live.items] == ["generating"]
    generating = live.items[0]
    assert isinstance(generating, ChatUiGenerating)
    assert generating.turn_id == "t-live"
    assert generating.model == "deepseek-v4-pro"

    # turn/end 之后占位消失；没有已流出正文的取消留下一条持久提示。
    store.append_event(open_session, "turn/end", {"turn_id": "t-live", "status": "cancelled"})
    settled = store.project_ui_messages(open_session)
    assert [item.kind for item in settled.items] == ["turn_notice"]
    notice = settled.items[0]
    assert isinstance(notice, ChatUiTurnNotice)
    assert notice.status == "cancelled"
    assert notice.turn_id == "t-live"
    assert "已停止生成" in notice.message


def test_ui_projection_marks_an_interrupted_turn(store: ChatSessionStore) -> None:
    session = _session(store)
    store.append_event(session, "turn/start", {"turn_id": "t-int", "model": "deepseek-flash"})
    store.append_user_message(session, content="没答完", referenced_report_ids=[], language=None)
    # 收口只写语义码：文案由投影按当前语言渲染，旧日志的 "interrupted" 也归到
    # 带「已流出的内容不会再补写」承诺的那一句。
    store.append_event(
        session,
        "turn/end",
        {
            "turn_id": "t-int",
            "status": "interrupted",
            "error": {"code": "turn_interrupted_recovered"},
        },
    )
    store.append_event(session, "turn/start", {"turn_id": "t-old", "model": "deepseek-flash"})
    store.append_event(
        session,
        "turn/end",
        {"turn_id": "t-old", "status": "interrupted", "error": {"code": "interrupted"}},
    )

    projected = store.project_ui_messages(session, language="zh-CN")
    # t-old 没有 user/message：被中断的 turn 只有提示，没有可显示的正文。
    assert [item.kind for item in projected.items] == ["user", "turn_notice", "turn_notice"]
    notice = projected.items[1]
    assert isinstance(notice, ChatUiTurnNotice)
    assert notice.status == "interrupted"
    assert notice.message == "上一轮生成已中断；已流出的内容不会再补写。"
    legacy = projected.items[2]
    assert isinstance(legacy, ChatUiTurnNotice)
    assert legacy.message == notice.message

    english = store.project_ui_messages(session, language="en-US")
    english_notice = english.items[1]
    assert isinstance(english_notice, ChatUiTurnNotice)
    assert english_notice.message == (
        "The previous generation was interrupted; content that already streamed out stays as it is."
    )


def test_ui_projection_localizes_session_error_and_tool_error_previews(
    store: ChatSessionStore,
) -> None:
    """session/error 与错误工具结果的文案都按当前语言渲染：事件带语义面，读取时取句子。

    zh 面的句子与生成时的原话同形；EN 面从语义面重新取句，语言切换后历史不残留旧语言。"""
    session = _session(store)
    store.append_event(session, "turn/start", {"turn_id": "t1", "model": "deepseek-flash"})
    store.append_user_message(session, content="看看", referenced_report_ids=[], language=None)
    store.append_event(
        session,
        "tool/call",
        {"call_id": "c1", "name": "get_kline_range", "arguments": "{}", "step": 1},
    )
    persisted_message = "本地行情库在该区间没有数据；需要更早的区间请先在行情页加载。"
    store.append_event(
        session,
        "tool/result",
        {
            "call_id": "c1",
            "content": json.dumps(
                {"code": "no_data", "message": persisted_message}, ensure_ascii=False
            ),
            "is_error": True,
            "as_of": None,
            "source": None,
            "truncated": False,
        },
    )
    store.append_event(session, "assistant/message", {"message_id": "m1", "text": "没读到"})
    store.append_event(
        session,
        "session/error",
        {
            "turn_id": "t1",
            "code": "budget_exhausted",
            "stage": "budget",
            "recoverable": False,
            "message": "本轮已达到上限（超过 90 步）；可以继续提问或缩小问题。",
            "message_key": "chat_budget_exhausted_steps",
            "message_params": {"limit": 90},
        },
    )
    store.append_event(session, "turn/end", {"turn_id": "t1", "status": "failed"})

    zh = store.project_ui_messages(session, language="zh-CN")
    assert [item.kind for item in zh.items] == ["user", "assistant", "error"]
    error = zh.items[2]
    assert isinstance(error, ChatUiErrorItem)
    assert error.message == "本轮已达到上限（超过 90 步）；可以继续提问或缩小问题。"
    answer = zh.items[1]
    assert isinstance(answer, ChatUiAssistantMessage)
    trace = answer.tool_trace[0]
    assert trace.is_error
    assert trace.result_preview == json.dumps(
        {"code": "no_data", "message": persisted_message}, ensure_ascii=False
    )

    en = store.project_ui_messages(session, language="en-US")
    en_error = en.items[2]
    assert isinstance(en_error, ChatUiErrorItem)
    assert en_error.message == (
        "This turn hit its limit (more than 90 steps); keep asking or narrow the question."
    )
    en_answer = en.items[1]
    assert isinstance(en_answer, ChatUiAssistantMessage)
    en_preview = en_answer.tool_trace[0].result_preview
    assert en_preview is not None
    assert json.loads(en_preview) == {
        "code": "no_data",
        "message": "The local data store has nothing for this request.",
    }


def test_ui_projection_rerenders_structured_tool_error_params_without_losing_detail(
    store: ChatSessionStore,
) -> None:
    session = _session(store)
    store.append_event(
        session, "tool/call", {"call_id": "c1", "name": "get_report", "arguments": "{}"}
    )
    store.append_event(
        session,
        "tool/result",
        {
            "call_id": "c1",
            "content": json.dumps(
                {"code": "report_not_found", "message": "没有报告 rpt_missing"},
                ensure_ascii=False,
            ),
            "is_error": True,
            "meta": {"code": "report_not_found", "params": {"report_id": "rpt_missing"}},
            "error_code": "report_not_found",
            "error_params": {"report_id": "rpt_missing"},
        },
    )
    store.append_event(session, "tool/call", {"call_id": "c2", "name": "fetch", "arguments": "{}"})
    store.append_event(
        session,
        "tool/result",
        {
            "call_id": "c2",
            "content": json.dumps(
                {"code": "http_error", "message": "upstream 502"}, ensure_ascii=False
            ),
            "is_error": True,
            "meta": {"code": "http_error", "message_key": "chat.tool.outcome.http_error"},
            "error_code": "http_error",
            "error_params": {"detail": "upstream 502"},
        },
    )
    store.append_event(session, "assistant/message", {"message_id": "m1", "text": "工具失败"})

    zh = store.project_ui_messages(session, language="zh-CN")
    zh_answer = zh.items[0]
    assert isinstance(zh_answer, ChatUiAssistantMessage)
    assert [json.loads(item.result_preview or "{}") for item in zh_answer.tool_trace] == [
        {"code": "report_not_found", "message": "没有报告 rpt_missing"},
        {"code": "http_error", "message": "upstream 502"},
    ]

    en = store.project_ui_messages(session, language="en-US")
    en_answer = en.items[0]
    assert isinstance(en_answer, ChatUiAssistantMessage)
    assert [json.loads(item.result_preview or "{}") for item in en_answer.tool_trace] == [
        {"code": "report_not_found", "message": "Report rpt_missing not found."},
        {"code": "http_error", "message": "Upstream request failed: upstream 502"},
    ]


def test_ui_projection_shows_the_machine_code_when_a_tool_code_has_no_translation(
    store: ChatSessionStore,
) -> None:
    """EN 面没有翻译的码透出码本身：缺翻译必须可见，不被一句编出来的话盖住。"""
    session = _session(store)
    store.append_event(session, "tool/call", {"call_id": "c1", "name": "x", "arguments": "{}"})
    store.append_event(
        session,
        "tool/result",
        {
            "call_id": "c1",
            "content": json.dumps(
                {"code": "brand_new_code", "message": "全新的一句话"}, ensure_ascii=False
            ),
            "is_error": True,
            "as_of": None,
            "source": None,
            "truncated": False,
        },
    )
    store.append_event(session, "assistant/message", {"message_id": "m1", "text": "ok"})

    en = store.project_ui_messages(session, language="en-US")
    answer = en.items[0]
    assert isinstance(answer, ChatUiAssistantMessage)
    preview = answer.tool_trace[0].result_preview
    assert preview is not None
    assert json.loads(preview) == {
        "code": "brand_new_code",
        "message": "brand_new_code",
    }


def test_ui_projection_survives_a_corrupt_payload(
    store: ChatSessionStore, gateway_storage: SQLiteStorage
) -> None:
    session = _session(store)
    store.append_event(session, "user/message", {"message_id": "m1", "content": "你好"})
    next_seq = store.list_events(session)[-1].seq + 1
    # 直接往库里塞一条坏 payload（模拟库损坏的行）。
    gateway_storage.append_chat_event(
        session_id=session,
        seq=next_seq,
        event_id="evt_bad",
        event_type="assistant/message",
        payload_json="{not-json",
        created_at="2026-11-07T00:00:00+00:00",
    )
    projection = store.project_ui_messages(session)
    assert [item.kind for item in projection.items] == ["user"], "坏行被跳过，不炸整个投影"


def test_projections_cache_until_the_log_grows(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _session(store)
    store.append_event(session, "turn/start", {"turn_id": "t1", "model": "m"})
    store.append_user_message(session, content="问题", referenced_report_ids=[], language=None)
    store.append_event(
        session,
        "assistant/message",
        {"turn_id": "t1", "message_id": "a1", "text": "回答", "finish_reason": "stop"},
    )
    calls = 0
    original = store.list_events

    def counting(session_id: str, *, after_seq: int = 0) -> list[ChatEventRecord]:
        nonlocal calls
        calls += 1
        return original(session_id, after_seq=after_seq)

    monkeypatch.setattr(store, "list_events", counting)

    first = store.project_ui_messages(session)
    second = store.project_ui_messages(session)
    assert calls == 1, "同一 seq 的 UI 投影应命中缓存"
    assert first.model_dump() == second.model_dump()

    store.project_model_history(session)
    store.project_model_history(session)
    assert calls == 2, "模型投影有独立缓存"

    store.append_event(session, "compaction/summary", {"summary": "摘要", "shadowed_seqs": []})
    store.project_ui_messages(session)
    assert calls == 3, "追加事件后缓存必须失效"


def test_unknown_event_format_fails_closed(
    store: ChatSessionStore, gateway_storage: SQLiteStorage
) -> None:
    session = _session(store)
    store.append_event(session, "turn/start", {"turn_id": "t1", "model": "m"})
    with gateway_storage.write_connection() as conn:
        conn.execute("UPDATE chat_events SET format_version = 2 WHERE session_id = ?", (session,))
        conn.commit()

    with pytest.raises(ChatEventFormatUnsupported):
        store.project_ui_messages(session)
    with pytest.raises(ChatEventFormatUnsupported):
        store.project_model_history(session)
    with pytest.raises(ChatEventFormatUnsupported):
        store.assert_supported_format()


def test_ui_projection_derives_readable_reference_title_from_report_payload(
    store: ChatSessionStore,
) -> None:
    session = _session(store)
    store.append_event(session, "turn/start", {"turn_id": "t1", "model": "m"})
    store.append_user_message(
        session, content="解读这份报告", referenced_report_ids=["rpt_v2"], language="zh-CN"
    )
    store.append_event(
        session,
        "reference/report",
        {
            "report_id": "rpt_v2",
            "report": {
                "report_id": "rpt_v2",
                "symbol": "BTCUSDT",
                "status": "completed",
                "summary": {
                    "direction": "neutral",
                    "confidence": "50%",
                    "primary_timeframe": "1d",
                    "thesis": "观察。",
                },
            },
        },
    )
    store.append_event(session, "turn/end", {"turn_id": "t1", "status": "completed"})

    zh_proj = store.project_ui_messages(session, language="zh-CN")
    assert zh_proj.referenced_reports == {"rpt_v2": "BTCUSDT · 1天 · 观察 · 50%"}
    en_proj = store.project_ui_messages(session, language="en-US")
    assert en_proj.referenced_reports == {"rpt_v2": "BTCUSDT · 1d · Watch · 50%"}


def test_model_projection_closes_partial_parallel_tool_calls_before_next_user_turn(
    store: ChatSessionStore,
) -> None:
    """并行工具调用只落盘部分结果就被中断时，缺失的 tool 消息必须补在下一轮 user 消息之前。"""
    session = _session(store)
    store.append_event(session, "turn/start", {"turn_id": "t1", "model": "deepseek-flash"})
    store.append_user_message(session, content="先查两项", referenced_report_ids=[], language=None)
    store.append_event(
        session,
        "tool/call",
        {
            "call_id": "c1",
            "name": "get_market_snapshot",
            "arguments": '{"symbol":"BTCUSDT"}',
            "step": 1,
        },
    )
    store.append_event(
        session,
        "tool/call",
        {
            "call_id": "c2",
            "name": "get_market_snapshot",
            "arguments": '{"symbol":"ETHUSDT"}',
            "step": 1,
        },
    )
    store.append_event(
        session,
        "tool/result",
        {"call_id": "c1", "content": '{"price":"70000"}', "is_error": False},
    )
    # c2 结果落盘前轮次被中断；用户发起下一轮提问。
    store.append_event(session, "turn/end", {"turn_id": "t1", "status": "cancelled"})
    store.append_event(session, "turn/start", {"turn_id": "t2", "model": "deepseek-flash"})
    store.append_user_message(session, content="继续分析", referenced_report_ids=[], language=None)

    history = store.project_model_history(session)
    roles = [msg["role"] for msg in history]
    assert roles == ["user", "assistant", "tool", "tool", "user"]
    assert history[2]["tool_call_id"] == "c1"
    assert history[3]["tool_call_id"] == "c2"
    assert history[4]["content"] == "继续分析"
