"""Chat loop 测试的假件与夹具。

`test_chat_agent_loop.py` 与 `test_chat_retry.py` 共用：provider 按剧本出牌、工具
执行器记录批次、压缩/设置源/引用装载都是最小假件。测试不联网、不碰真实设置。
"""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable

from prophex_gateway.models.chat import (
    ChatCompactionSse,
    ChatRunParams,
    ChatToolCallPlan,
    ChatToolOutcome,
)
from prophex_gateway.services.chat.agent_loop import ChatAgentLoop
from prophex_gateway.services.chat.attachments import ChatAttachmentService
from prophex_gateway.services.chat.contracts import ToolRunBudget
from prophex_gateway.services.chat.live_stream import ChatLiveAttempt
from prophex_gateway.services.chat.provider import ChatStreamResult
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.turn_budget import TurnBudget
from prophex_gateway.services.chat.turn_bus import (
    ChatEventBroker,
    ChatSseItem,
    ChatSubscriberItem,
    ChatTurnRegistry,
)
from prophex_gateway.services.infra.provider_catalog import DEEPSEEK_VISION_MODELS
from prophex_gateway.services.settings.chat_prompt import ChatPromptSource


class FakeChatClient:
    """按剧本出牌：每个 step 弹一个结果（或异常）；正文结果先回调一次增量再返回。

    `text_chunks` 可选：每次调用按列表逐块回调（用来测合并/revision）；不给时沿用
    “整段一次回调”的旧行为。
    """

    def __init__(
        self,
        script: list[ChatStreamResult | Exception],
        *,
        text_chunks: list[list[str]] | None = None,
        before_chunk: Callable[[], None] | None = None,
        before_call: Callable[[], None] | None = None,
    ) -> None:
        self.script = list(script)
        self.calls: list[dict[str, object]] = []
        self.text_chunks = list(text_chunks) if text_chunks is not None else None
        self.before_chunk = before_chunk
        self.before_call = before_call
        #: 可选阻塞闸门：测试用它把 turn 卡在流里（测 409）。
        self.gate: threading.Event | None = None

    def stream_chat(
        self,
        *,
        base_url: str,
        api_key: str | None,
        model: str,
        messages: list[dict[str, object]],
        tools: list[dict[str, object]] | None,
        max_tokens: int,
        thinking_enabled: bool,
        reasoning_effort: str | None,
        stream_idle_timeout_seconds: float,
        should_stop: Callable[[], bool],
        on_thinking_delta: Callable[[str], None],
        on_text_delta: Callable[[str], None],
    ) -> ChatStreamResult:
        self.calls.append({"model": model, "messages": messages, "tools": tools})
        if self.before_call is not None:
            self.before_call()
        if self.gate is not None:
            assert self.gate.wait(timeout=5), "测试闸门没有被打开"
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        if self.text_chunks is not None:
            for chunk in self.text_chunks.pop(0):
                if self.before_chunk is not None:
                    self.before_chunk()
                on_text_delta(chunk)
        elif step.text and not step.tool_calls:
            on_text_delta(step.text)
        return step


class FakeToolExecutor:
    def __init__(self, outcomes: dict[str, ChatToolOutcome]) -> None:
        self.outcomes = outcomes
        self.batches: list[list[ChatToolCallPlan]] = []
        #: 可选回调：工具执行完顺手做点事（测 step 边界取消）。
        self.after_execute: Callable[[], None] | None = None

    def tool_schemas(self, *, web_enabled: bool) -> list[dict[str, object]]:
        return [
            {"type": "function", "function": {"name": name, "parameters": {"type": "object"}}}
            for name in self.outcomes
        ]

    def execute_batch(
        self,
        calls: list[ChatToolCallPlan],
        *,
        web_enabled: bool,
        budget: ToolRunBudget,
        should_stop: Callable[[], bool],
    ) -> list[ChatToolOutcome]:
        self.batches.append(list(calls))
        if self.after_execute is not None:
            self.after_execute()
        return [self.outcomes[call.name] for call in calls]


class FakeCompaction:
    def __init__(self) -> None:
        self.calls = 0
        self.emit: ChatCompactionSse | None = None

    def prepare_messages(
        self,
        session_id: str,
        messages: list[dict[str, object]],
        *,
        model: str,
        reserved_output_tokens: int,
        web_enabled: bool = False,
        extra_input_tokens: int = 0,
        should_stop: Callable[[], bool] | None = None,
        language: str | None = None,
        thinking_enabled: bool = False,
    ) -> tuple[list[dict[str, object]], ChatCompactionSse | None]:
        self.calls += 1
        return messages, self.emit


class FakeSettingsSource:
    def __init__(
        self,
        *,
        thinking_enabled: bool = False,
        default_model: str = "deepseek-flash",
    ) -> None:
        self.thinking_enabled = thinking_enabled
        self.default_model = default_model

    def resolve_run_params(self, session_model: str | None) -> ChatRunParams:
        model = session_model or self.default_model
        return ChatRunParams(
            model=model,
            base_url="https://mock",
            api_key="sk-test",
            max_tokens=100,
            thinking_enabled=self.thinking_enabled,
            reasoning_effort="high" if self.thinking_enabled else None,
            supports_vision=model in DEEPSEEK_VISION_MODELS,
        )


class FakeReferenceLoader:
    def load_reference(self, report_id: str) -> dict[str, object]:
        return {"report_id": report_id, "report": {"title": f"T-{report_id}"}, "inputs": {}}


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


def _text_result(text: str, *, thinking: str = "") -> ChatStreamResult:
    return ChatStreamResult(
        text=text, thinking=thinking, tool_calls=[], finish_reason="stop", usage=None
    )


def _loop(
    store: ChatSessionStore,
    *,
    client: FakeChatClient | None = None,
    executor: FakeToolExecutor | None = None,
    compaction: FakeCompaction | None = None,
    live_factory: Callable[[str], ChatLiveAttempt] | None = None,
    turn_budget_factory: Callable[[], TurnBudget] | None = None,
    attachment_service: ChatAttachmentService | None = None,
) -> tuple[ChatAgentLoop, ChatTurnRegistry, ChatEventBroker]:
    registry = ChatTurnRegistry()
    broker = ChatEventBroker()
    loop = ChatAgentLoop(
        store=store,
        registry=registry,
        broker=broker,
        chat_client=client or FakeChatClient([_text_result("好的")]),
        tool_executor=executor or FakeToolExecutor({}),
        compaction=compaction or FakeCompaction(),
        settings_source=FakeSettingsSource(),
        reference_loader=FakeReferenceLoader(),
        prompt_source=ChatPromptSource(),
        live_factory=live_factory,
        turn_budget_factory=turn_budget_factory,
        attachment_service=attachment_service,
    )
    return loop, registry, broker


def _drain(subscriber: queue.Queue[ChatSubscriberItem]) -> list[ChatSseItem]:
    items: list[ChatSseItem] = []
    while True:
        try:
            item = subscriber.get_nowait()
        except queue.Empty:
            return items
        if isinstance(item, ChatSseItem):
            items.append(item)


def _wait_turn(registry: ChatTurnRegistry, session_id: str) -> None:
    """等该会话的 turn 收工，但**不假设 start_* 返回时它还挂在注册表里**。

    worker 可能在主线程读到注册表之前就跑完并注销：全量并行跑时真实出现过
    `registry.get(...) is None` 的偶发失败。注册表里没有这个会话的 turn，等价于
    "已经收工"——turn 的行为断言在事件日志/投影上，不在"线程还活着"上。
    """
    deadline = time.monotonic() + 5
    running = registry.get(session_id)
    if running is None:
        return
    thread = running.thread
    assert thread is not None, "turn was registered but never got a thread"
    thread.join(timeout=max(0.0, deadline - time.monotonic()))
    assert not thread.is_alive(), "turn did not finish within 5s"
