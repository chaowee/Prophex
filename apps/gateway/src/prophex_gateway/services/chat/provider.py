"""Chat 的流式 provider 客户端：OpenAI 兼容 `/chat/completions` + `tools` + `stream`。

与 `DeepSeekProviderClient`（单轮、强制 JSON）共用 key/base_url 与错误分类的**语义**
（同一批 `http_*` / `request_timeout` / `network_error` 码），不复用它的连接与重试——
流式请求有独立的超时形状（读空闲超时管两个块之间的间隔），而且**请求一旦发出就不重试**
（工具调用会被重复执行）；只有连接阶段（请求根本没出去）允许重试一次。

取消语义：逐块读取，块间查停止旗标；旗标生效即刻断开连接、抛
`ChatStreamCancelled`——它不是错误，调用方把它翻成 `turn/end cancelled`。
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import httpx

from prophex_gateway.json_types import JSONObject, is_json_object
from prophex_gateway.models.chat import ChatToolCallPlan
from prophex_gateway.services.infra.http_client_pool import HttpClientPool
from prophex_gateway.services.infra.proxy import ProxyRuntime, redact_proxy_credentials

_SSE_DONE = "[DONE]"
_CONNECT_RETRIES = 1
_CONNECT_RETRY_DELAY_SECONDS = 0.5
_MAX_ERROR_BODY_BYTES = 16 * 1024
_CONTEXT_OVERFLOW_PHRASES = (
    "context length",
    "maximum context",
    "context_length_exceeded",
    "context window",
    "prompt is too long",
)


class ChatProviderError(RuntimeError):
    """provider 失败。`code` 与 `ProviderRegistryError` 同族；上下文超限单列
    `context_window_exceeded`（400 且报文提到 context），loop 据此给出专门文案。

    `message_key`/`message_params` 是可选的**语义面**：带键的错误让调用方从语言表取
    面向用户的句子（`ChatModelUnavailableError` 的路由路径就是这么做的）；
    `detail` 是日志面，不再直接上屏。"""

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
    ) -> None:
        # 每次请求带自己的 Timeout（读空闲超时是 per-turn 参数），client 只承载连接池。
        self._transport = transport
        self._proxy_runtime = proxy_runtime or ProxyRuntime()
        self._client_factory = client_factory
        self._pool = HttpClientPool(
            self._build_client, generation=lambda: self._proxy_runtime.generation
        )

    def _build_client(self) -> httpx.Client:
        if self._client_factory is not None:
            return self._client_factory()
        if self._transport is not None:
            return httpx.Client(transport=self._transport)
        return self._proxy_runtime.build_client()

    @contextmanager
    def _lease_for_url(self, target_url: str) -> Iterator[httpx.Client]:
        if self._client_factory is not None or self._transport is not None:
            with self._pool.lease() as pooled:
                yield pooled
            return
        default_plan = self._proxy_runtime.current()
        target_plan = self._proxy_runtime.current_for(target_url)
        if target_plan.egress_fingerprint != default_plan.egress_fingerprint:
            direct_client = self._proxy_runtime.build_client(target_url=target_url)
            try:
                yield direct_client
            finally:
                direct_client.close()
            return
        with self._pool.lease() as pooled:
            yield pooled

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
        cleaned_key = (api_key or "").replace("\r", "").replace("\n", "").strip()
        if not cleaned_key:
            raise ChatProviderError("api_key_missing")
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
        headers = {
            "Authorization": f"Bearer {cleaned_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        url = f"{base_url.rstrip('/')}/chat/completions"
        request_timeout = httpx.Timeout(
            connect=10.0, read=stream_idle_timeout_seconds, write=30.0, pool=30.0
        )
        attempts_left = _CONNECT_RETRIES + 1
        while True:
            try:
                with self._lease_for_url(url) as client:
                    return self._stream_once(
                        client,
                        url=url,
                        payload=payload,
                        headers=headers,
                        request_timeout=request_timeout,
                        should_stop=should_stop,
                        on_thinking_delta=on_thinking_delta,
                        on_text_delta=on_text_delta,
                    )
            except httpx.ProxyError as exc:
                raise ChatProviderError("proxy_error", redact_proxy_credentials(str(exc))) from exc
            except httpx.ConnectError as exc:
                # 连接阶段失败 = 请求没有出去，重试不会重复工具调用。
                attempts_left -= 1
                if attempts_left <= 0:
                    raise ChatProviderError("network_error", str(exc)) from exc
                time.sleep(_CONNECT_RETRY_DELAY_SECONDS)

    def _stream_once(
        self,
        client: httpx.Client,
        *,
        url: str,
        payload: dict[str, object],
        headers: dict[str, str],
        request_timeout: httpx.Timeout,
        should_stop: Callable[[], bool],
        on_thinking_delta: Callable[[str], None],
        on_text_delta: Callable[[str], None],
    ) -> ChatStreamResult:
        # 流式读必须走真流：`client.post()` 会把整份 SSE body 下载完才返回第一行，
        # 停止旗标与增量回调都退化为"下载完才生效"——已流出的正文也就无从保留。
        # read 超时因此按块生效（两个块之间超过它即断流），与 run_params 的注释同一口径。
        try:
            with client.stream(
                "POST", url, json=payload, headers=headers, timeout=request_timeout
            ) as response:
                if response.status_code != 200:
                    body = _read_bounded_error_body(response)
                    raise ChatProviderError(*_classify_error_status(response.status_code, body))
                return _consume_stream(
                    response.iter_lines(), should_stop, on_thinking_delta, on_text_delta
                )
        except httpx.TimeoutException as exc:
            raise ChatProviderError("request_timeout", str(exc)) from exc
        except (httpx.ConnectError, httpx.ProxyError):
            # 连接没有建立：交给外层决定"重试一次"或"代理错误直接失败"。
            raise
        except httpx.HTTPError as exc:
            raise ChatProviderError("network_error", str(exc)) from exc

    def close(self) -> None:
        self._pool.close()


def _read_bounded_error_body(response: httpx.Response, limit: int = _MAX_ERROR_BODY_BYTES) -> str:
    chunks: list[bytes] = []
    total = 0
    try:
        for chunk in response.iter_bytes():
            if not chunk:
                continue
            remaining = limit - total
            if len(chunk) >= remaining:
                chunks.append(chunk[:remaining])
                break
            chunks.append(chunk)
            total += len(chunk)
    except Exception:  # pragma: no cover - 错误报文读取异常时只报 HTTP 状态码
        return ""
    return b"".join(chunks).decode("utf-8", errors="replace")


def _classify_error_status(status_code: int, body: str) -> tuple[str, str | None]:
    """非 200 → (码, detail)。400 仅在明确上下文长度溢出短语命中时归为 `context_window_exceeded`。"""
    detail = body[:500] or None
    lowered = body.lower()
    if status_code == 400 and any(phrase in lowered for phrase in _CONTEXT_OVERFLOW_PHRASES):
        return "context_window_exceeded", detail
    if status_code == 429:
        return "http_429_rate_limited", detail
    if status_code == 401:
        return "http_401_unauthorized", detail
    if status_code == 402:
        return "http_402_quota", detail
    if status_code == 403:
        return "http_403_forbidden", detail
    if 500 <= status_code <= 599:
        return "http_5xx_server", detail
    return f"http_{status_code}", detail


def _consume_stream(
    lines: Iterator[str],
    should_stop: Callable[[], bool],
    on_thinking_delta: Callable[[str], None],
    on_text_delta: Callable[[str], None],
) -> ChatStreamResult:
    text_parts: list[str] = []
    thinking_parts: list[str] = []
    #: `tool_calls` 增量按 index 合并（OpenAI 流式形状：每片带 index 与部分参数）。
    tool_calls: dict[int, dict[str, str]] = {}
    finish_reason: str | None = None
    usage: JSONObject | None = None
    saw_done = False
    for raw_line in lines:
        # 每个块边界都是取消点：旗标生效立即断流（响应由调用方 finally 关闭）。
        if should_stop():
            raise ChatStreamCancelled()
        line = raw_line.strip()
        if not line.startswith("data:"):
            continue
        data = line[len("data:") :].strip()
        if data == _SSE_DONE:
            saw_done = True
            break
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError as exc:
            raise ChatProviderError("invalid_response_json", str(exc)) from exc
        if not is_json_object(chunk):
            raise ChatProviderError("invalid_response_shape")
        chunk_usage = chunk.get("usage")
        if is_json_object(chunk_usage):
            usage = _int_usage(chunk_usage)
        choices = chunk.get("choices")
        if not isinstance(choices, list) or not choices:
            continue
        choice = choices[0]
        if not is_json_object(choice):
            raise ChatProviderError("invalid_response_shape")
        choice_finish = choice.get("finish_reason")
        if isinstance(choice_finish, str) and choice_finish:
            finish_reason = choice_finish
        delta = choice.get("delta")
        if not is_json_object(delta):
            continue
        reasoning = delta.get("reasoning_content")
        if not isinstance(reasoning, str):
            # 兼容字段名差异（设计 §6.2：以 DeepSeek 实际返回为准，adapter 内消化）。
            reasoning = delta.get("reasoning")
        if isinstance(reasoning, str) and reasoning:
            thinking_parts.append(reasoning)
            on_thinking_delta(reasoning)
        content = delta.get("content")
        if isinstance(content, str) and content:
            text_parts.append(content)
            on_text_delta(content)
        delta_calls = delta.get("tool_calls")
        if isinstance(delta_calls, list):
            for piece in delta_calls:
                if not is_json_object(piece):
                    raise ChatProviderError("invalid_response_shape")
                index = piece.get("index")
                if not isinstance(index, int):
                    raise ChatProviderError("invalid_response_shape")
                slot = tool_calls.setdefault(index, {"call_id": "", "name": "", "arguments": ""})
                call_id = piece.get("id")
                if isinstance(call_id, str) and call_id:
                    slot["call_id"] = call_id
                function = piece.get("function")
                if is_json_object(function):
                    name = function.get("name")
                    if isinstance(name, str) and name:
                        slot["name"] = name
                    arguments = function.get("arguments")
                    if isinstance(arguments, str) and arguments:
                        slot["arguments"] += arguments
    if should_stop():
        raise ChatStreamCancelled()
    if finish_reason is None and not saw_done:
        raise ChatProviderError("stream_closed", "SSE stream ended before finish_reason/[DONE]")
    candidates = [
        ChatToolCallPlan(
            call_id=tool_calls[index]["call_id"],
            name=tool_calls[index]["name"],
            arguments=tool_calls[index]["arguments"],
        )
        for index in sorted(tool_calls)
    ]
    # max_tokens 截断时 tool_calls 的参数 JSON 可能只写了一半：不执行，按截断回答收尾。
    plans = [] if finish_reason == "length" else candidates
    if plans:
        missing_ids = [plan.call_id for plan in plans if not plan.call_id or not plan.name]
        if missing_ids:
            raise ChatProviderError(
                "invalid_response_shape", f"incomplete tool_calls: {missing_ids}"
            )
    if not text_parts and not thinking_parts and not plans and finish_reason != "length":
        raise ChatProviderError("empty_response", "provider returned an empty response")
    return ChatStreamResult(
        text="".join(text_parts),
        thinking="".join(thinking_parts),
        tool_calls=plans,
        finish_reason=finish_reason,
        usage=usage,
    )


def _int_usage(value: JSONObject) -> JSONObject:
    """上游的 `usage`：只留整数值，键名照抄（与分析侧 `_token_usage` 同一判据）。"""
    return {
        key: item
        for key, item in value.items()
        if isinstance(key, str) and isinstance(item, int) and not isinstance(item, bool)
    }
