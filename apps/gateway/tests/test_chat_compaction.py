"""Chat 压缩与裁剪（§8 /）。

钉：80/16 触发（窗口常量分母 − 预留输出）、裁剪优先且保留区外优先、tool/result_pruned
的原文保留与投影替换、摘要事件（shadowed_seqs / 引用 ID 清单）、**摘要后请求仍含
system 与当前问题**、多轮摘要累积、CJK token 口径、裁剪后的摘要输入、停止旗标。

测试把压缩窗口 monkeypatch 成很小的值（100/5000 token），用真实事件日志与真实
`ChatCompactionService` 跑；不 mock 投影，避免把“system/当前问题丢失”写成期望。
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import cast
from uuid import uuid4

import pytest

from prophex_gateway.services.chat import compaction as compaction_module
from prophex_gateway.services.chat.compaction import (
    ChatCompactionService,
    ChatModelSummarizer,
    estimate_tokens,
)
from prophex_gateway.services.chat.provider import (
    ChatProviderError,
    ChatStreamCancelled,
    ChatStreamResult,
)
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.infra.storage import SQLiteStorage

_MODEL = "deepseek-flash"
_SYSTEM: dict[str, object] = {"role": "system", "content": "SYSTEM RULES"}


@pytest.fixture()
def store(storage: SQLiteStorage) -> ChatSessionStore:
    return ChatSessionStore(storage)


@pytest.fixture()
def storage(tmp_path: Path) -> Iterator[SQLiteStorage]:
    instance = SQLiteStorage(tmp_path / "prophex.db")
    instance.initialize()
    try:
        yield instance
    finally:
        instance.close()


def _window(monkeypatch: pytest.MonkeyPatch, tokens: int) -> None:
    monkeypatch.setattr(compaction_module, "context_window_for", lambda _model: tokens)


class FakeSummarizer:
    def __init__(self, summary: str | Exception = "摘要：用户在看 BTC") -> None:
        self.summary = summary
        self.prompts: list[str] = []
        self.should_stops: list[Callable[[], bool] | None] = []

    def summarize(
        self,
        prompt: str,
        *,
        model: str,
        should_stop: Callable[[], bool] | None = None,
    ) -> str:
        self.prompts.append(prompt)
        self.should_stops.append(should_stop)
        if isinstance(self.summary, Exception):
            raise self.summary
        return self.summary


class CancellingSummarizer:
    def summarize(
        self,
        prompt: str,
        *,
        model: str,
        should_stop: Callable[[], bool] | None = None,
    ) -> str:
        if should_stop is None or not should_stop():
            raise AssertionError("摘要器必须收到并读到 turn 的停止旗标")
        raise ChatStreamCancelled()


def _seed_turn(
    store: ChatSessionStore,
    session_id: str,
    *,
    question: str,
    tool_chars: int = 0,
    tool_char: str = "x",
    answer: str = "答",
    report_id: str = "rpt_a",
) -> None:
    suffix = uuid4().hex[:6]
    turn_id = f"t_{suffix}"
    call_id = f"c_{suffix}"
    store.append_event(session_id, "turn/start", {"turn_id": turn_id, "model": _MODEL})
    store.append_user_message(
        session_id, content=question, referenced_report_ids=[report_id], language=None
    )
    store.append_event(
        session_id,
        "reference/report",
        {"report_id": report_id, "report": {"title": "T"}, "inputs": {}},
    )
    if tool_chars:
        store.append_event(
            session_id,
            "tool/call",
            {"call_id": call_id, "name": "get_kline_range", "arguments": "{}", "step": 1},
        )
        store.append_event(
            session_id,
            "tool/result",
            {"call_id": call_id, "content": tool_char * tool_chars, "is_error": False},
        )
    store.append_event(
        session_id,
        "assistant/message",
        {"message_id": f"m_{suffix}", "text": answer, "finish_reason": "stop"},
    )
    store.append_event(session_id, "turn/end", {"turn_id": turn_id, "status": "completed"})


def _messages(store: ChatSessionStore, session_id: str) -> list[dict[str, object]]:
    return [_SYSTEM, *store.project_model_history(session_id)]


def test_estimate_tokens_counts_cjk_and_ascii() -> None:
    assert estimate_tokens([]) == 0
    cjk: list[dict[str, object]] = [{"role": "user", "content": "字" * 30}]
    assert estimate_tokens(cjk) == 30 + 8, "CJK 按 1 字/token"
    ascii_text: list[dict[str, object]] = [{"role": "user", "content": "a" * 30}]
    assert estimate_tokens(ascii_text) == (30 + 2) // 3 + 8, "ASCII 按 3 字符/token"


def test_under_threshold_is_a_no_op(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _window(monkeypatch, 100)
    session_id = store.create_session().session_id
    _seed_turn(store, session_id, question="看看 BTC")
    service = ChatCompactionService(store=store, summarizer=FakeSummarizer())
    messages = _messages(store, session_id)

    result_messages, sse = service.prepare_messages(
        session_id, messages, model=_MODEL, reserved_output_tokens=0
    )
    assert sse is None
    assert result_messages == messages
    types = [event.type for event in store.list_events(session_id)]
    assert "tool/result_pruned" not in types and "compaction/summary" not in types


def test_pruning_prefers_results_outside_the_retained_tail(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _window(monkeypatch, 5000)
    session_id = store.create_session().session_id
    # 旧 turn 的大结果在保留区外；当前 turn 的小结果在保留区内。
    _seed_turn(store, session_id, question="旧问题", tool_chars=15_000, tool_char="x")
    _seed_turn(store, session_id, question="当前问题", tool_chars=300, tool_char="y")
    service = ChatCompactionService(store=store, summarizer=FakeSummarizer())

    result_messages, sse = service.prepare_messages(
        session_id, _messages(store, session_id), model=_MODEL, reserved_output_tokens=0
    )

    events = store.list_events(session_id)
    pruned = [event for event in events if event.type == "tool/result_pruned"]
    old_result_seq = next(
        event.seq
        for event in events
        if event.type == "tool/result" and str(event.payload.get("content", "")).startswith("x")
    )
    assert [int(cast(int, event.payload["original_seq"])) for event in pruned] == [old_result_seq]
    original = next(event for event in events if event.seq == old_result_seq)
    assert len(str(original.payload["content"])) == 15_000, "原文事件不动"
    pruned_event = pruned[0]
    assert pruned_event.payload["chars_before"] == 15_000
    tool_contents = [
        str(message.get("content")) for message in result_messages if message.get("role") == "tool"
    ]
    assert any("已裁剪" in content for content in tool_contents)
    assert any(content == "y" * 300 for content in tool_contents), "保留区内的小结果原文保留"
    assert result_messages[0]["role"] == "system"
    assert sse is None, "只裁剪不摘要时不发 compaction SSE"


def test_summary_keeps_system_current_question_and_reference_ids(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _window(monkeypatch, 100)
    summarizer = FakeSummarizer(summary="摘要：用户引用了 rpt_a，在看 BTC。")
    session_id = store.create_session().session_id
    _seed_turn(store, session_id, question="旧问题", tool_chars=300)
    _seed_turn(store, session_id, question="当前问题")
    service = ChatCompactionService(store=store, summarizer=summarizer)

    result_messages, sse = service.prepare_messages(
        session_id, _messages(store, session_id), model=_MODEL, reserved_output_tokens=0
    )

    summaries = [
        event for event in store.list_events(session_id) if event.type == "compaction/summary"
    ]
    assert len(summaries) == 1
    payload = summaries[0].payload
    assert payload["summary"] == "摘要：用户引用了 rpt_a，在看 BTC。"
    assert payload["reference_report_ids"] == ["rpt_a"]
    assert payload["model"] == _MODEL
    assert payload["web_enabled"] is False
    assert isinstance(payload["shadowed_seqs"], list) and payload["shadowed_seqs"]
    assert sse is not None
    assert sse.summary_seq == summaries[0].seq
    assert sse.shadowed_count == len(payload["shadowed_seqs"])

    # 最关键的回归：压缩后的请求仍然有 system、当前问题、保留区；旧问题被摘要遮挡。
    assert result_messages[0] == _SYSTEM
    assert "压缩摘要" in str(result_messages[1]["content"])
    assert "涉及的报告 ID：rpt_a" in str(result_messages[1]["content"])
    contents = " ".join(str(message.get("content")) for message in result_messages)
    assert "旧问题" not in contents, "被摘要的原话不再进投影"
    assert "当前问题" in contents, "当前问题绝不能被摘要吞掉"
    assert "旧问题" in summarizer.prompts[0]
    assert "当前问题" not in summarizer.prompts[0]


def test_summary_prompt_follows_the_session_language(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """摘要提示词按会话语言装配：EN 会话的摘要请求是英文指令与英文轨迹标签。

    摘要是会话内容，生成时定语言；EN 会话若收到中文提示词，摘要就会是中文。"""
    _window(monkeypatch, 100)
    summarizer = FakeSummarizer(summary="Summary: the user referenced rpt_a, watching BTC.")
    session_id = store.create_session().session_id
    _seed_turn(store, session_id, question="old question", tool_chars=300)
    _seed_turn(store, session_id, question="current question")
    service = ChatCompactionService(store=store, summarizer=summarizer)

    result_messages, sse = service.prepare_messages(
        session_id,
        _messages(store, session_id),
        model=_MODEL,
        reserved_output_tokens=0,
        language="en-US",
    )

    prompt = summarizer.prompts[0]
    assert "Compress the early conversation below into one summary" in prompt
    assert "[Session state] model: deepseek-flash; web: off." in prompt
    assert "[user] old question" in prompt
    assert "[current question]" not in prompt, "当前问题留在保留区，不进摘要输入"

    # 摘要事件的形状与语言无关；投影把它当作会话内容原样带回。
    summaries = [
        event for event in store.list_events(session_id) if event.type == "compaction/summary"
    ]
    assert summaries[0].payload["summary"] == "Summary: the user referenced rpt_a, watching BTC."
    assert "Summary: the user referenced rpt_a" in str(result_messages[1]["content"])
    assert sse is not None


def test_prune_then_summary_uses_the_pruned_transcript(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _window(monkeypatch, 100)
    summarizer = FakeSummarizer()
    session_id = store.create_session().session_id
    _seed_turn(store, session_id, question="旧问题", tool_chars=9_000)
    _seed_turn(store, session_id, question="当前问题")
    service = ChatCompactionService(store=store, summarizer=summarizer)

    service.prepare_messages(
        session_id, _messages(store, session_id), model=_MODEL, reserved_output_tokens=0
    )

    prompt = summarizer.prompts[0]
    assert "已裁剪" in prompt, "摘要输入必须用裁剪后的短版，而不是原文"
    assert "x" * 9_000 not in prompt


def test_summarizer_failure_propagates_instead_of_faking_success(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _window(monkeypatch, 100)
    session_id = store.create_session().session_id
    _seed_turn(store, session_id, question="旧问题", tool_chars=300)
    _seed_turn(store, session_id, question="当前问题")
    service = ChatCompactionService(
        store=store, summarizer=FakeSummarizer(summary=ChatProviderError("empty_summary"))
    )
    with pytest.raises(ChatProviderError):
        service.prepare_messages(
            session_id, _messages(store, session_id), model=_MODEL, reserved_output_tokens=0
        )
    types = [event.type for event in store.list_events(session_id)]
    assert "compaction/summary" not in types, "摘要失败不落任何摘要事件"


def test_second_compaction_is_cumulative_and_keeps_the_current_question(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _window(monkeypatch, 100)
    summarizer = FakeSummarizer(summary="第一轮摘要。")
    session_id = store.create_session().session_id
    _seed_turn(store, session_id, question="第一轮问题", tool_chars=300)
    _seed_turn(store, session_id, question="第二轮问题")
    service = ChatCompactionService(store=store, summarizer=summarizer)

    service.prepare_messages(
        session_id, _messages(store, session_id), model=_MODEL, reserved_output_tokens=0
    )
    # 再来一轮新对话，再次触发。
    _seed_turn(store, session_id, question="第三轮问题")
    result_messages, _sse = service.prepare_messages(
        session_id, _messages(store, session_id), model=_MODEL, reserved_output_tokens=0
    )

    summaries = [
        event for event in store.list_events(session_id) if event.type == "compaction/summary"
    ]
    assert len(summaries) == 2
    first_shadowed = set(cast(list[int], summaries[0].payload["shadowed_seqs"]))
    second_shadowed = set(cast(list[int], summaries[1].payload["shadowed_seqs"]))
    assert first_shadowed <= second_shadowed, "第二轮摘要必须覆盖第一轮，不能丢历史"
    assert summaries[1].payload["reference_report_ids"] == ["rpt_a"]
    assert "第一轮摘要。" in summarizer.prompts[1], "第二轮摘要必须把上一份摘要交给摘要器"
    assert result_messages[0] == _SYSTEM
    contents = " ".join(str(message.get("content")) for message in result_messages)
    assert "第三轮问题" in contents, "当前问题必须保留"
    assert "第一轮问题" not in contents


def test_summarizer_receives_the_turn_cancel_predicate(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _window(monkeypatch, 100)
    session_id = store.create_session().session_id
    _seed_turn(store, session_id, question="旧问题", tool_chars=300)
    _seed_turn(store, session_id, question="当前问题")
    service = ChatCompactionService(store=store, summarizer=CancellingSummarizer())

    with pytest.raises(ChatStreamCancelled):
        service.prepare_messages(
            session_id,
            _messages(store, session_id),
            model=_MODEL,
            reserved_output_tokens=0,
            should_stop=lambda: True,
        )
    types = [event.type for event in store.list_events(session_id)]
    assert "compaction/summary" not in types


def test_model_summarizer_requires_credentials() -> None:
    summarizer = ChatModelSummarizer(chat_client=_NeverClient(), credential_resolver=lambda: None)
    with pytest.raises(ChatProviderError) as missing:
        summarizer.summarize("p", model=_MODEL)
    assert missing.value.code == "api_key_missing"


class _NeverClient:
    def stream_chat(self, **kwargs: object) -> ChatStreamResult:  # 不应被调到
        raise AssertionError("没有凭据时不应发起模型请求")


def test_two_turn_compaction_summarizes_turn_zero_whole_without_headless_tail(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 2 轮会话且第 0 轮回答很长、保留起点落在第 0 轮内部时：对齐到第 1 轮起点，整轮摘要第 0 轮。
    _window(monkeypatch, 400)
    summarizer = FakeSummarizer(summary="Turn 0 summary")
    session_id = store.create_session().session_id
    _seed_turn(store, session_id, question="首轮问题", answer="详" * 240, report_id="rpt_0")
    store.append_event(session_id, "turn/start", {"turn_id": "t_cur", "model": _MODEL})
    store.append_user_message(
        session_id, content="第二轮追问", referenced_report_ids=[], language=None
    )
    service = ChatCompactionService(store=store, summarizer=summarizer)
    events = store.list_events(session_id)
    user_seqs = [ev.seq for ev in events if ev.type == "user/message"]
    assert len(user_seqs) == 2

    # 人工把 retain_start_seq 放在 turn 0 内部（user_seqs[0] < seq < user_seqs[1]）
    aligned = service._align_retain_start(events, user_seqs[0] + 1)
    assert aligned == user_seqs[1]

    result_messages, sse = service.prepare_messages(
        session_id, _messages(store, session_id), model=_MODEL, reserved_output_tokens=0
    )
    assert sse is not None
    roles = [m["role"] for m in result_messages]
    # system + summary(user) + current turn(user)，绝无第 0 轮无头 assistant 残留
    assert roles == ["system", "user", "user"]
    assert "第二轮追问" in str(result_messages[-1]["content"])
    assert "详" not in str(result_messages[-1]["content"])


def test_english_compaction_and_projection_emit_english_system_markers(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    _window(monkeypatch, 3000)
    summarizer = FakeSummarizer(summary="Discussed BTC support.")
    session_id = store.create_session().session_id
    _seed_turn(store, session_id, question="Check BTC", tool_chars=12000, answer="Checked.")
    store.append_event(session_id, "turn/start", {"turn_id": "t_en", "model": _MODEL})
    store.append_user_message(
        session_id, content="Follow-up in English", referenced_report_ids=[], language="en-US"
    )
    store.append_event(
        session_id, "step/start", {"turn_id": "t_en", "step": 2, "loop_notice": "Avoid repeating."}
    )
    service = ChatCompactionService(store=store, summarizer=summarizer)
    msgs = [_SYSTEM, *store.project_model_history(session_id, language="en-US")]
    result_messages, _sse = service.prepare_messages(
        session_id,
        msgs,
        model=_MODEL,
        reserved_output_tokens=0,
        language="en-US",
    )
    pruned_events = [e for e in store.list_events(session_id) if e.type == "tool/result_pruned"]
    assert pruned_events
    assert "[Tool output pruned:" in str(pruned_events[0].payload["content"])
    assert "工具结果已裁剪" not in str(pruned_events[0].payload["content"])

    projected_text = "\n".join(str(m.get("content") or "") for m in result_messages)
    assert "[System notice] Avoid repeating." in projected_text
    assert "[系统提醒]" not in projected_text
    assert (
        "[Referenced report rpt_a" in projected_text
        or "[Earlier conversation summary" in projected_text
    )
    assert "【引用报告" not in projected_text
    assert "【早期对话压缩摘要" not in projected_text
