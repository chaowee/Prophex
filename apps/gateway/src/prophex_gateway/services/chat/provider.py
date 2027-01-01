"""Chat 的流式 provider 适配层：OpenAI 兼容 `/chat/completions` + `tools` + `stream`。

HTTP 连接池、代理解析、SSE/JSON 解析、usage 归一与错误分类统一由
`services/infra/provider_client.py` 与 `provider_protocol.py` 承担；这里只负责
chat 的请求体形状、工具调用可执行性校验、chat 侧错误码面与取消异常转换。

流式请求一旦发出就不重试（工具调用会被重复执行）；只有连接阶段（请求根本没出去）
允许重试一次。取消语义：逐块读取，块间查停止旗标；旗标生效即刻断开连接、抛
`ChatStreamCancelled`——它不是错误，调用方把它翻成 `turn/end cancelled`。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from prophex_gateway.json_types import JSONObject
from prophex_gateway.models.chat import ChatToolCallPlan
from prophex_gateway.services.infra.provider_client import ProviderClient
from prophex_gateway.services.infra.provider_protocol import (
    ParsedCompletion,
    ProviderClientError,
    ProviderStreamCancelled,
    build_stream_timeout,
)
from prophex_gateway.services.infra.proxy import ProxyRuntime

_CONNECT_RETRIES = 1
_CONNECT_RETRY_DELAY_SECONDS = 0.5
_STREAM_CONNECT_TIMEOUT_SECONDS = 10.0
_STREAM_POOL_TIMEOUT_SECONDS = 30.0


class ChatProviderError(RuntimeError):
    """provider 失败。`code` 与 `ProviderRegistryError` 同族；上下文超限单列
    `context_window_exceeded`（400 且报文提到 context），loop 据此给出专门文案。

    `message_key`/`message_params` 是可选的**语义面**：带键的错误让调用方从语言表取
    面向用户的句子（`ChatModelUnavailableError` 的路由路径就是这么做的）；
    `detail` 是日志面，不直接上屏。"""

    def __init__(
        self,
        code: str,
        detail: str | None = None,
        *,
        message_key: str | None = None,
        message_params: dict[str, Any] | None = None,
    ) -> None:
        self.code, self.detail = code, detail
        self.message_key = message_key
        self.message_params = message_params
        super().__init__(f"{code}:{detail}" if detail else code)


class ChatStreamCancelled(Exception):
    """停止旗标在流块边界生效：中断不是失败。"""


@dataclass(frozen=True)
class ChatStreamResult:
    """一次流式补全的成品：增量已在回调里发过，这里只交付**要落库**的汇总。"""

    text: str
    thinking: str
    tool_calls: list[ChatToolCallPlan]
    finish_reason: str | None
    usage: JSONObject | None


class DeepSeekChatClient:
    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        proxy_runtime: ProxyRuntime | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
        provider_client: ProviderClient | None = None,
    ) -> None:
        self._owns_provider = provider_client is None
        self._provider = provider_client or ProviderClient(
            transport=transport,
            proxy_runtime=proxy_runtime,
            client_factory=client_factory,
        )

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
        """一次流式请求：增量经回调交付，返回合并后的成品。取消走 `ChatStreamCancelled`，
        provider 失败走 `ChatProviderError`——都不当成"模型说了什么"。"""
        # API key 清洗与空值校验统一交由 `ProviderClient` 处理，避免两层重复清洗。
        # 请求体只序列化不取值，用宽形状（消息与 tools 来自投影/registry，值类型是 object）。
        payload: dict[str, object] = {
            "model": model,
            "messages": messages,
            "stream": True,
            # usage 要进 `assistant/message` 事件（成本记账的唯一来源），显式要。
            "stream_options": {"include_usage": True},
            "max_tokens": max_tokens,
            "thinking": {"type": "enabled" if thinking_enabled else "disabled"},
        }
        if thinking_enabled and reasoning_effort:
            thinking = payload["thinking"]
            if isinstance(thinking, dict):
                thinking["reasoning_effort"] = reasoning_effort
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        timeout = build_stream_timeout(
            stream_idle_timeout_seconds,
            connect_timeout_seconds=_STREAM_CONNECT_TIMEOUT_SECONDS,
            pool_timeout_seconds=_STREAM_POOL_TIMEOUT_SECONDS,
        )
        try:
            parsed = self._provider.stream_completion(
                base_url=base_url,
                api_key=api_key,
                payload=payload,
                timeout=timeout,
                cancel_check=should_stop,
                on_thinking_delta=on_thinking_delta,
                on_text_delta=on_text_delta,
                connect_retries=_CONNECT_RETRIES,
                connect_retry_delay_seconds=_CONNECT_RETRY_DELAY_SECONDS,
            )
        except ProviderStreamCancelled:
            raise ChatStreamCancelled() from None
        except ProviderClientError as exc:
            raise ChatProviderError(exc.code, exc.detail) from exc
        return _validate_chat_completion(parsed)

    def close(self) -> None:
        if self._owns_provider:
            self._provider.close()


def _validate_chat_completion(parsed: ParsedCompletion) -> ChatStreamResult:
    if parsed.finish_reason is None and not parsed.saw_done:
        raise ChatProviderError("stream_closed", "SSE stream ended before finish_reason/[DONE]")
    candidates = [
        ChatToolCallPlan(call_id=call.call_id, name=call.name, arguments=call.arguments)
        for call in parsed.tool_calls
    ]
    # max_tokens 截断时 tool_calls 的参数 JSON 可能只写了一半：不执行，按截断回答收尾。
    plans = [] if parsed.finish_reason == "length" else candidates
    if plans:
        missing_ids = [plan.call_id for plan in plans if not plan.call_id or not plan.name]
        if missing_ids:
            raise ChatProviderError(
                "invalid_response_shape", f"incomplete tool_calls: {missing_ids}"
            )
    if not parsed.text and not parsed.thinking and not plans and parsed.finish_reason != "length":
        raise ChatProviderError("empty_response", "provider returned an empty response")
    return ChatStreamResult(
        text=parsed.text,
        thinking=parsed.thinking,
        tool_calls=plans,
        finish_reason=parsed.finish_reason,
        usage=parsed.usage,
    )
