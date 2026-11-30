"""Chat 思考模式多步工具链、压缩批次完整性与多步投影诚实性回归测试。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import cast

import httpx
import pytest
from chat_harness import FakeChatClient, FakeCompaction, FakeToolExecutor, _text_result, _wait_turn

from prophex_gateway.models.chat import (
    ChatRunParams,
    ChatToolCallPlan,
    ChatToolOutcome,
    ChatUiAssistantMessage,
    ChatUiErrorItem,
)
from prophex_gateway.services.chat import compaction as compaction_module
from prophex_gateway.services.chat.agent_loop import ChatAgentLoop
from prophex_gateway.services.chat.compaction import ChatCompactionService, estimate_tokens
from prophex_gateway.services.chat.live_stream import ChatLiveAttempt
from prophex_gateway.services.chat.projection import build_model_projection
from prophex_gateway.services.chat.provider import (
    ChatProviderError,
    ChatStreamCancelled,
    ChatStreamResult,
    DeepSeekChatClient,
)
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.turn_bus import ChatEventBroker, ChatTurnRegistry
from prophex_gateway.services.infra.provider_catalog import DEEPSEEK_VISION_MODELS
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


class ThinkingSettingsSource:
    def __init__(self, *, thinking_enabled: bool = True) -> None:
        self.thinking_enabled = thinking_enabled

    def resolve_run_params(self, session_model: str | None) -> ChatRunParams:
        model = session_model or "deepseek-v4-pro"
        return ChatRunParams(
            model=model,
            base_url="https://mock",
            api_key="sk-test",
            max_tokens=100,
            thinking_enabled=self.thinking_enabled,
            reasoning_effort="high" if self.thinking_enabled else None,
            supports_vision=model in DEEPSEEK_VISION_MODELS,
        )


class DummyReferenceLoader:
    def load_reference(self, report_id: str) -> dict[str, object]:
        return {"report_id": report_id, "report": {"title": report_id}, "inputs": {}}


class FakeSummarizer:
    def __init__(self, text: str = "累积摘要") -> None:
        self.text = text
        self.prompts: list[str] = []

    def summarize(self, prompt: str, *, model: str, should_stop: object = None) -> str:
        self.prompts.append(prompt)
        return self.text


def test_thinking_mode_multi_step_turn_sends_reasoning_content_only_for_active_turn(
    store: ChatSessionStore,
) -> None:
    call_1 = ChatToolCallPlan(
        call_id="c1", name="get_market_snapshot", arguments='{"symbol":"BTCUSDT"}'
    )
    call_2 = ChatToolCallPlan(
        call_id="c2", name="get_market_snapshot", arguments='{"symbol":"ETHUSDT"}'
    )
    client = FakeChatClient(
        [
            ChatStreamResult(
                text="先看 BTC",
                thinking="第一步推理",
                tool_calls=[call_1],
                finish_reason="tool_calls",
                usage=None,
            ),
            ChatStreamResult(
                text="",
                thinking="",
                tool_calls=[call_2],
                finish_reason="tool_calls",
                usage=None,
            ),
            _text_result("两项都看完了", thinking="第三步推理"),
            _text_result("下一轮回答", thinking="新一轮推理"),
        ]
    )
    executor = FakeToolExecutor(
        {"get_market_snapshot": ChatToolOutcome(content='{"price":"68000"}', is_error=False)}
    )
    registry = ChatTurnRegistry()
    broker = ChatEventBroker()
    loop = ChatAgentLoop(
        store=store,
        registry=registry,
        broker=broker,
        chat_client=client,
        tool_executor=executor,
        compaction=FakeCompaction(),
        settings_source=ThinkingSettingsSource(thinking_enabled=True),
        reference_loader=DummyReferenceLoader(),
        prompt_source=ChatPromptSource(),
    )
    session_id = store.create_session(model="deepseek-v4-pro").session_id

    loop.start_turn(session_id, content="对比 BTC 和 ETH", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    step_events = [e for e in store.list_events(session_id) if e.type == "assistant/step"]
    assert [e.payload.get("thinking") for e in step_events] == ["第一步推理", ""]

    step_2_messages = cast(list[dict[str, object]], client.calls[1]["messages"])
    step_2_assistant = next(m for m in step_2_messages if m.get("tool_calls"))
    assert step_2_assistant["reasoning_content"] == "第一步推理"

    step_3_messages = cast(list[dict[str, object]], client.calls[2]["messages"])
    step_3_assistants = [m for m in step_3_messages if m.get("tool_calls")]
    assert [m.get("reasoning_content") for m in step_3_assistants] == ["第一步推理", ""]

    # 新一轮提问开始后，已完成上一轮的 tool_calls 消息不再回传 reasoning_content。
    loop.start_turn(session_id, content="继续", referenced_report_ids=[], language=None)
    _wait_turn(registry, session_id)

    turn_2_messages = cast(list[dict[str, object]], client.calls[3]["messages"])
    prior_tool_assistants = [m for m in turn_2_messages if m.get("tool_calls")]
    assert len(prior_tool_assistants) == 2
    assert all("reasoning_content" not in m for m in prior_tool_assistants)


def test_retry_turn_preserves_reasoning_content_on_active_retry_steps(
    store: ChatSessionStore,
) -> None:
    session_id = store.create_session(model="deepseek-v4-pro").session_id
    store.append_event(session_id, "turn/start", {"turn_id": "t1", "model": "deepseek-v4-pro"})
    store.append_user_message(session_id, content="看盘", referenced_report_ids=[], language=None)
    store.append_event(
        session_id,
        "assistant/message",
        {"turn_id": "t1", "message_id": "m1", "text": "旧回答", "finish_reason": "stop"},
    )
    store.append_event(session_id, "turn/end", {"turn_id": "t1", "status": "completed"})

    store.append_event(
        session_id,
        "turn/start",
        {"turn_id": "t2", "model": "deepseek-v4-pro", "retry_of_turn_id": "t1"},
    )
    store.append_event(
        session_id,
        "assistant/step",
        {"turn_id": "t2", "step": 1, "text": "", "thinking": ""},
    )
    store.append_event(
        session_id,
        "tool/call",
        {"call_id": "c_retry", "name": "get_market_snapshot", "arguments": "{}", "step": 1},
    )
    store.append_event(
        session_id,
        "tool/result",
        {"call_id": "c_retry", "name": "get_market_snapshot", "content": "{}", "is_error": False},
    )

    events = store.list_events(session_id)
    projected_on = build_model_projection(events, thinking_enabled=True)
    tool_assistant_on = next(m for m in projected_on if m.get("tool_calls"))
    assert tool_assistant_on["reasoning_content"] == ""

    projected_off = build_model_projection(events, thinking_enabled=False)
    tool_assistant_off = next(m for m in projected_off if m.get("tool_calls"))
    assert "reasoning_content" not in tool_assistant_off


def test_provider_400_context_overflow_requires_specific_phrase_and_bounds_error_body() -> None:
    def generic_400(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text='{"error": "invalid context parameter in request"}')

    client = DeepSeekChatClient(transport=httpx.MockTransport(generic_400))
    with pytest.raises(ChatProviderError) as generic_exc:
        client.stream_chat(
            base_url="https://mock",
            api_key="sk-test",
            model="deepseek-flash",
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            max_tokens=100,
            thinking_enabled=False,
            reasoning_effort=None,
            stream_idle_timeout_seconds=5.0,
            should_stop=lambda: False,
            on_thinking_delta=lambda _: None,
            on_text_delta=lambda _: None,
        )
    assert generic_exc.value.code == "http_400"

    read_chunks = 0

    def huge_error_chunks() -> Iterator[bytes]:
        nonlocal read_chunks
        for _ in range(100):
            read_chunks += 1
            yield b"prompt is too long " + (b"x" * 4096)

    def overflow_400(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, content=huge_error_chunks())

    overflow_client = DeepSeekChatClient(transport=httpx.MockTransport(overflow_400))
    with pytest.raises(ChatProviderError) as overflow_exc:
        overflow_client.stream_chat(
            base_url="https://mock",
            api_key="sk-test",
            model="deepseek-flash",
            messages=[{"role": "user", "content": "hi"}],
            tools=None,
            max_tokens=100,
            thinking_enabled=False,
            reasoning_effort=None,
            stream_idle_timeout_seconds=5.0,
            should_stop=lambda: False,
            on_thinking_delta=lambda _: None,
            on_text_delta=lambda _: None,
        )
    assert overflow_exc.value.code == "context_window_exceeded"
    assert read_chunks <= 5, "错误报文按上限流式截断，不下载无限响应体"


def test_compaction_keeps_parallel_tool_batch_and_assistant_step_intact(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(compaction_module, "context_window_for", lambda _model: 200)
    session_id = store.create_session(model="deepseek-flash").session_id

    # 第一轮：历史轮次，供首轮摘要压缩。
    store.append_event(session_id, "turn/start", {"turn_id": "t0", "model": "deepseek-flash"})
    store.append_user_message(
        session_id, content="最早的问题" * 12, referenced_report_ids=[], language=None
    )
    store.append_event(
        session_id,
        "assistant/message",
        {"turn_id": "t0", "message_id": "m0", "text": "最早的回答" * 12, "finish_reason": "stop"},
    )
    store.append_event(session_id, "turn/end", {"turn_id": "t0", "status": "completed"})

    # 第二轮：同一步内并行调用两个工具，预算边界若落在该步第二个结果上，整步与本轮头部都不得被劈开。
    store.append_event(session_id, "turn/start", {"turn_id": "t1", "model": "deepseek-flash"})
    store.append_user_message(
        session_id, content="并行查两项", referenced_report_ids=[], language=None
    )
    store.append_event(
        session_id,
        "assistant/step",
        {"turn_id": "t1", "step": 1, "text": "同时拉取两份快照", "thinking": "并行推理"},
    )
    store.append_event(
        session_id,
        "tool/call",
        {
            "call_id": "p1",
            "name": "get_market_snapshot",
            "arguments": '{"symbol":"BTCUSDT"}',
            "step": 1,
        },
    )
    store.append_event(
        session_id,
        "tool/call",
        {
            "call_id": "p2",
            "name": "get_market_snapshot",
            "arguments": '{"symbol":"ETHUSDT"}',
            "step": 1,
        },
    )
    store.append_event(
        session_id,
        "tool/result",
        {
            "call_id": "p1",
            "name": "get_market_snapshot",
            "content": "结果甲" * 10,
            "is_error": False,
        },
    )
    store.append_event(
        session_id,
        "tool/result",
        {
            "call_id": "p2",
            "name": "get_market_snapshot",
            "content": "结果乙" * 10,
            "is_error": False,
        },
    )
    store.append_event(
        session_id,
        "assistant/message",
        {"turn_id": "t1", "message_id": "m1", "text": "汇总完毕", "finish_reason": "stop"},
    )
    store.append_event(session_id, "turn/end", {"turn_id": "t1", "status": "completed"})

    # 第三轮：当前问题。
    store.append_event(session_id, "turn/start", {"turn_id": "t2", "model": "deepseek-flash"})
    store.append_user_message(
        session_id, content="现在怎么看", referenced_report_ids=[], language=None
    )

    summarizer = FakeSummarizer("第一轮压缩摘要")
    service = ChatCompactionService(store=store, summarizer=summarizer)
    sys_msg: dict[str, object] = {"role": "system", "content": "SYS"}
    messages = [sys_msg, *store.project_model_history(session_id)]

    compacted, sse = service.prepare_messages(
        session_id, messages, model="deepseek-flash", reserved_output_tokens=0
    )
    assert sse is not None
    # 检查投影中若保留了并行工具轮，则 assistant(tool_calls) 同时含 p1/p2 且带 step 正文，绝不拆散。
    tool_assistants = [m for m in compacted if m.get("tool_calls")]
    for assistant_msg in tool_assistants:
        calls = cast(list[dict[str, object]], assistant_msg["tool_calls"])
        assert [c["id"] for c in calls] == ["p1", "p2"]
        assert assistant_msg["content"] == "同时拉取两份快照"
    tool_ids = [m.get("tool_call_id") for m in compacted if m.get("role") == "tool"]
    if tool_assistants:
        assert tool_ids == ["p1", "p2"]


def test_second_compaction_skips_already_shadowed_history_and_counts_vision_tokens(
    store: ChatSessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(compaction_module, "context_window_for", lambda _model: 2000)
    session_id = store.create_session(model="deepseek-flash").session_id

    for idx, text in enumerate(("甲轮" * 200, "乙轮" * 100, "丙轮" * 200)):
        tid = f"turn_{idx}"
        store.append_event(session_id, "turn/start", {"turn_id": tid, "model": "deepseek-flash"})
        store.append_user_message(session_id, content=text, referenced_report_ids=[], language=None)
        store.append_event(
            session_id,
            "assistant/message",
            {"turn_id": tid, "message_id": f"m_{idx}", "text": "简答", "finish_reason": "stop"},
        )
        store.append_event(session_id, "turn/end", {"turn_id": tid, "status": "completed"})

    summarizer = FakeSummarizer("第一份累积摘要")
    service = ChatCompactionService(store=store, summarizer=summarizer)
    sys_msg: dict[str, object] = {"role": "system", "content": "SYS"}
    first_msgs = [sys_msg, *store.project_model_history(session_id)]
    _, first_sse = service.prepare_messages(
        session_id, first_msgs, model="deepseek-flash", reserved_output_tokens=1000
    )
    assert first_sse is not None

    # 第二次压缩：追加第四轮后再次触发压缩，累积合并第一份摘要；且当未遮挡对话短于保留预算时，
    # _retain_start_seq 跳过已被第一份摘要遮挡的早期事件。
    store.append_event(session_id, "turn/start", {"turn_id": "turn_3", "model": "deepseek-flash"})
    store.append_user_message(
        session_id, content="丁轮" * 200, referenced_report_ids=[], language=None
    )
    second_msgs = [sys_msg, *store.project_model_history(session_id)]
    _, second_sse = service.prepare_messages(
        session_id, second_msgs, model="deepseek-flash", reserved_output_tokens=1000
    )
    assert second_sse is not None
    assert second_sse.shadowed_count > first_sse.shadowed_count

    # 切到大窗口使保留预算 (4000 * 0.16 = 640) 大于未遮挡的 turn_3 (~400)：_retain_start_seq 绝不退回已遮挡区间。
    monkeypatch.setattr(compaction_module, "context_window_for", lambda _model: 4000)
    turn_3_user_seq = next(
        ev.seq
        for ev in store.list_events(session_id)
        if ev.type == "user/message" and "丁轮" in str(ev.payload.get("content") or "")
    )
    assert (
        service._retain_start_seq(store.list_events(session_id), "deepseek-flash")
        == turn_3_user_seq
    )

    # 视觉模型的单张图片按 1600 token 计入保留预算：保留起点停在最新带图消息。
    store.append_event(session_id, "turn/end", {"turn_id": "turn_3", "status": "completed"})
    store.append_event(session_id, "turn/start", {"turn_id": "turn_4", "model": "deepseek-flash"})
    store.append_event(
        session_id,
        "user/message",
        {
            "message_id": "m_img",
            "content": "带图提问",
            "attachments": [
                {
                    "attachment_id": "att_1",
                    "mime": "image/png",
                    "width": 100,
                    "height": 100,
                    "bytes": 512,
                    "name": "a.png",
                }
            ],
        },
    )
    events = store.list_events(session_id)
    retain_seq_vision = service._retain_start_seq(events, "deepseek-flash")
    assert retain_seq_vision == events[-1].seq
    assert (
        estimate_tokens(
            [{"role": "assistant", "content": None, "reasoning_content": "思考十个汉字"}]
        )
        > 8
    )


def test_ui_projection_persists_step_prose_and_projects_partial_on_step2_cancel_or_failure(
    store: ChatSessionStore,
) -> None:
    live = ChatLiveAttempt(turn_id="t_live")
    live.append_thinking("思考一")
    live.append_text("步骤一正文")
    live.take_due_frames(force=True)
    live.start_step()
    live.append_thinking("思考二")
    live.append_text("步骤二正文")
    live.take_due_frames(force=True)
    snap = live.snapshot()
    assert snap.text == "步骤一正文\n\n步骤二正文"
    assert snap.thinking == "思考一\n\n思考二"

    # 完成态：第一步的正文与思考合并进最终 assistant/message。
    done_session = store.create_session().session_id
    store.append_event(done_session, "turn/start", {"turn_id": "t_done", "model": "deepseek-flash"})
    store.append_user_message(
        done_session, content="查一下", referenced_report_ids=[], language=None
    )
    store.append_event(
        done_session,
        "assistant/step",
        {"turn_id": "t_done", "step": 1, "text": "先查行情", "thinking": "第一步思考"},
    )
    store.append_event(
        done_session,
        "tool/call",
        {"call_id": "c1", "name": "get_market_snapshot", "arguments": "{}", "step": 1},
    )
    store.append_event(
        done_session,
        "tool/result",
        {"call_id": "c1", "name": "get_market_snapshot", "content": "{}", "is_error": False},
    )
    store.append_event(
        done_session, "assistant/thinking", {"turn_id": "t_done", "text": "第二步思考"}
    )
    store.append_event(
        done_session,
        "assistant/message",
        {"turn_id": "t_done", "message_id": "m_done", "text": "最终结论", "finish_reason": "stop"},
    )
    store.append_event(done_session, "turn/end", {"turn_id": "t_done", "status": "completed"})

    done_ui = store.project_ui_messages(done_session)
    answer = done_ui.items[1]
    assert isinstance(answer, ChatUiAssistantMessage)
    assert answer.text == "先查行情\n\n最终结论"
    assert answer.thinking == "第一步思考\n\n第二步思考"
    assert len(answer.tool_trace) == 1

    # 第二步首 token 前取消：保留第一步真实输出与工具轨迹为 partial=True，不谎报“没有已流出的正文”。
    cancel_session = store.create_session().session_id
    call = ChatToolCallPlan(call_id="c_cancel", name="get_market_snapshot", arguments="{}")
    cancel_registry = ChatTurnRegistry()
    cancel_broker = ChatEventBroker()
    cancel_client = FakeChatClient(
        [
            ChatStreamResult(
                text="已查完第一步",
                thinking="第一步推理",
                tool_calls=[call],
                finish_reason="tool_calls",
                usage=None,
            ),
            ChatStreamCancelled(),
        ]
    )
    cancel_loop = ChatAgentLoop(
        store=store,
        registry=cancel_registry,
        broker=cancel_broker,
        chat_client=cancel_client,
        tool_executor=FakeToolExecutor(
            {"get_market_snapshot": ChatToolOutcome(content='{"ok":true}', is_error=False)}
        ),
        compaction=FakeCompaction(),
        settings_source=ThinkingSettingsSource(thinking_enabled=True),
        reference_loader=DummyReferenceLoader(),
        prompt_source=ChatPromptSource(),
    )
    cancel_loop.start_turn(
        cancel_session, content="中途取消", referenced_report_ids=[], language=None
    )
    _wait_turn(cancel_registry, cancel_session)

    cancelled_ui = store.project_ui_messages(cancel_session)
    assert [item.kind for item in cancelled_ui.items] == ["user", "assistant"]
    partial = cancelled_ui.items[1]
    assert isinstance(partial, ChatUiAssistantMessage)
    assert partial.partial is True
    assert partial.finish_reason == "cancelled"
    assert partial.text == "已查完第一步"
    assert partial.thinking == "第一步推理"
    assert [trace.name for trace in partial.tool_trace] == ["get_market_snapshot"]

    # 第二步失败（带 session/error）：partial 回答排在该轮 error 之前。
    fail_session = store.create_session().session_id
    store.append_event(fail_session, "turn/start", {"turn_id": "t_fail", "model": "deepseek-flash"})
    store.append_user_message(
        fail_session, content="中途失败", referenced_report_ids=[], language=None
    )
    store.append_event(
        fail_session,
        "tool/call",
        {"call_id": "c_fail", "name": "get_market_snapshot", "arguments": "{}", "step": 1},
    )
    store.append_event(
        fail_session,
        "tool/result",
        {"call_id": "c_fail", "name": "get_market_snapshot", "content": "{}", "is_error": False},
    )
    store.append_event(
        fail_session,
        "session/error",
        {
            "turn_id": "t_fail",
            "code": "http_5xx_server",
            "message": "上游错误",
            "stage": "provider",
            "recoverable": True,
        },
    )
    store.append_event(fail_session, "turn/end", {"turn_id": "t_fail", "status": "failed"})

    failed_ui = store.project_ui_messages(fail_session)
    assert [item.kind for item in failed_ui.items] == ["user", "assistant", "error"]
    assert isinstance(failed_ui.items[1], ChatUiAssistantMessage)
    assert failed_ui.items[1].partial is True
    assert isinstance(failed_ui.items[2], ChatUiErrorItem)
