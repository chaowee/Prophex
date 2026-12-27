"""OpenAI 兼容 provider 的共享协议层：响应解析、用量归一、超时形状与错误分类。

Chat 流、注册表探测与 persona 流式推理共用这一份解析与分类口径；各适配层只保留
自己的公开异常类型、错误码命名与业务校验（例如 chat 的工具调用是否可执行）。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import httpx

from prophex_gateway.json_types import JSONObject, is_json_object
from prophex_gateway.services.infra.proxy import redact_proxy_credentials

SSE_DONE = "[DONE]"
MAX_ERROR_BODY_BYTES = 16 * 1024
MAX_ERROR_DETAIL_CHARS = 500
STREAM_WRITE_TIMEOUT_SECONDS = 30.0
_CONTEXT_OVERFLOW_PHRASES = (
    "context length",
    "maximum context",
    "context_length_exceeded",
    "context window",
    "prompt is too long",
)


class ProviderClientError(RuntimeError):
    """共享 provider 失败分类。

    `code` 使用 Chat 侧的描述性码（`http_401_unauthorized`、`http_5xx_server` 等），
    `status_code` 保留下游状态码，供探测/persona 适配层换算成既有的紧凑码 `http_<status>`。
    """

    def __init__(
        self, code: str, detail: str | None = None, *, status_code: int | None = None
    ) -> None:
        self.code = code
        self.detail = detail
        self.status_code = status_code
        super().__init__(f"{code}:{detail}" if detail else code)


class ProviderStreamCancelled(Exception):
    """取消旗标在流块边界生效：中断不是失败。"""


@dataclass(frozen=True)
class ProviderToolCall:
    call_id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class ParsedCompletion:
    """一次补全解析后的统一形状；`saw_done=True` 同时表示单包 JSON 响应已完整读完。"""

    text: str
    thinking: str
    tool_calls: tuple[ProviderToolCall, ...]
    finish_reason: str | None
    usage: JSONObject | None
    saw_done: bool


@dataclass(frozen=True)
class ProviderHttpFailure:
    code: str
    status_code: int
    detail: str | None


@dataclass
class _StreamState:
    text_parts: list[str] = field(default_factory=list)
    thinking_parts: list[str] = field(default_factory=list)
    tool_calls: dict[int, dict[str, str]] = field(default_factory=dict)
    finish_reason: str | None = None
    usage: JSONObject | None = None
    saw_done: bool = False


def classify_http_status(status_code: int, body: str) -> ProviderHttpFailure:
    """非成功状态 → 共享分类；400 仅在明确上下文长度溢出短语命中时归为超限。"""
    detail = body[:MAX_ERROR_DETAIL_CHARS] or None
    if status_code == 400 and _mentions_context_overflow(body):
        return ProviderHttpFailure("context_window_exceeded", status_code, detail)
    return ProviderHttpFailure(_http_error_code(status_code), status_code, detail)


def classify_transport_error(exc: httpx.HTTPError) -> ProviderClientError:
    """传输/代理/超时异常 → 共享错误分类；代理凭据一律脱敏。"""
    if isinstance(exc, httpx.ProxyError):
        return ProviderClientError("proxy_error", redact_proxy_credentials(str(exc)))
    if isinstance(exc, httpx.TimeoutException):
        return ProviderClientError("request_timeout", str(exc))
    return ProviderClientError("network_error", redact_proxy_credentials(str(exc)))


def compact_provider_error(exc: ProviderClientError) -> tuple[str, str | None]:
    """换算成探测/persona 既有错误码面。

    HTTP 状态统一回 `http_<status>`（429 保留 `http_429_rate_limited`），且不携带上游
    响应体；其余码原样，只有代理错误保留脱敏后的详情。
    """
    if exc.status_code is not None:
        if exc.code == "http_429_rate_limited":
            return exc.code, None
        return f"http_{exc.status_code}", None
    if exc.code == "proxy_error":
        return exc.code, exc.detail
    return exc.code, None


def build_stream_timeout(
    read_timeout_seconds: float,
    *,
    connect_timeout_seconds: float,
    pool_timeout_seconds: float,
) -> httpx.Timeout:
    return httpx.Timeout(
        connect=connect_timeout_seconds,
        read=read_timeout_seconds,
        write=STREAM_WRITE_TIMEOUT_SECONDS,
        pool=pool_timeout_seconds,
    )


def normalize_request_timeout(
    timeout_seconds: float | httpx.Timeout | None,
) -> httpx.Timeout | None:
    if timeout_seconds is None:
        return None
    if isinstance(timeout_seconds, httpx.Timeout):
        return timeout_seconds
    return httpx.Timeout(timeout_seconds)


def finish_reason_of(choice: JSONObject) -> str | None:
    value = choice.get("finish_reason")
    return value if isinstance(value, str) and value else None


def token_usage(value: object) -> JSONObject | None:
    """上游 `usage`：只留整数值，键名照抄；cache 命中统一映射为 `prompt_cache_hit_tokens`。"""
    if not is_json_object(value):
        return None
    usage: JSONObject = {
        key: item
        for key, item in value.items()
        if isinstance(key, str) and isinstance(item, int) and not isinstance(item, bool)
    }
    prompt_details = value.get("prompt_tokens_details")
    if is_json_object(prompt_details):
        cached = prompt_details.get("cached_tokens")
        if (
            isinstance(cached, int)
            and not isinstance(cached, bool)
            and "prompt_cache_hit_tokens" not in usage
        ):
            usage["prompt_cache_hit_tokens"] = cached
    return usage or None


def parse_json_object_response(raw_text: str) -> JSONObject:
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ProviderClientError("invalid_response_json", str(exc)) from exc
    if not is_json_object(parsed):
        raise ProviderClientError("invalid_response_shape")
    return parsed


def parse_completion_json(raw_text: str) -> ParsedCompletion:
    return parse_completion_payload(parse_json_object_response(raw_text))


def parse_completion_payload(parsed: JSONObject) -> ParsedCompletion:
    """单包 OpenAI completion 响应（非流式或 SSE 兜底时的完整 JSON 体）。"""
    choices = parsed.get("choices")
    if not isinstance(choices, list) or not choices or not is_json_object(choices[0]):
        raise ProviderClientError("invalid_completion_payload")
    choice = choices[0]
    message = choice.get("message")
    if not is_json_object(message):
        raise ProviderClientError("invalid_completion_payload")
    content = message.get("content")
    return ParsedCompletion(
        text=content if isinstance(content, str) else "",
        thinking=_reasoning_text(message),
        tool_calls=tuple(_parse_message_tool_calls(message)),
        finish_reason=finish_reason_of(choice),
        usage=token_usage(parsed.get("usage")),
        saw_done=True,
    )


def parse_sse_stream(
    lines: Iterator[str],
    *,
    on_text_delta: Callable[[str], None] | None = None,
    on_thinking_delta: Callable[[str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> ParsedCompletion:
    """逐行消费 OpenAI 兼容 SSE 流，块边界检查取消旗标。"""
    state = _StreamState()
    for raw_line in lines:
        _raise_if_cancelled(cancel_check)
        line = raw_line.strip()
        if not line.startswith("data:"):
            continue
        data = line[len("data:") :].strip()
        if data == SSE_DONE:
            state.saw_done = True
            break
        _apply_sse_chunk(state, _decode_stream_json(data), on_text_delta, on_thinking_delta)
    _raise_if_cancelled(cancel_check)
    return _stream_result(state)


def _mentions_context_overflow(body: str) -> bool:
    lowered = body.lower()
    return any(phrase in lowered for phrase in _CONTEXT_OVERFLOW_PHRASES)


def _http_error_code(status_code: int) -> str:
    if status_code == 429:
        return "http_429_rate_limited"
    if status_code == 401:
        return "http_401_unauthorized"
    if status_code == 402:
        return "http_402_quota"
    if status_code == 403:
        return "http_403_forbidden"
    if 500 <= status_code <= 599:
        return "http_5xx_server"
    return f"http_{status_code}"


def _raise_if_cancelled(cancel_check: Callable[[], bool] | None) -> None:
    if cancel_check is not None and cancel_check():
        raise ProviderStreamCancelled()


def _decode_stream_json(data: str) -> JSONObject:
    try:
        chunk = json.loads(data)
    except json.JSONDecodeError as exc:
        raise ProviderClientError("invalid_response_json", str(exc)) from exc
    if not is_json_object(chunk):
        raise ProviderClientError("invalid_response_shape")
    return chunk


def _reasoning_text(payload: JSONObject) -> str:
    reasoning = payload.get("reasoning_content")
    if not isinstance(reasoning, str):
        reasoning = payload.get("reasoning")
    return reasoning if isinstance(reasoning, str) else ""


def _apply_sse_chunk(
    state: _StreamState,
    chunk: JSONObject,
    on_text_delta: Callable[[str], None] | None,
    on_thinking_delta: Callable[[str], None] | None,
) -> None:
    parsed_usage = token_usage(chunk.get("usage"))
    if parsed_usage is not None:
        state.usage = parsed_usage
    choices = chunk.get("choices")
    if not isinstance(choices, list) or not choices:
        return
    choice = choices[0]
    if not is_json_object(choice):
        raise ProviderClientError("invalid_response_shape")
    choice_finish = finish_reason_of(choice)
    if choice_finish is not None:
        state.finish_reason = choice_finish
    delta = choice.get("delta")
    if is_json_object(delta):
        _apply_stream_fields(state, delta, on_text_delta, on_thinking_delta)
        return
    message = choice.get("message")
    if is_json_object(message):
        _apply_message_fields(state, message, on_text_delta, on_thinking_delta)


def _apply_stream_fields(
    state: _StreamState,
    delta: JSONObject,
    on_text_delta: Callable[[str], None] | None,
    on_thinking_delta: Callable[[str], None] | None,
) -> None:
    reasoning = _reasoning_text(delta)
    if reasoning:
        state.thinking_parts.append(reasoning)
        if on_thinking_delta is not None:
            on_thinking_delta(reasoning)
    content = delta.get("content")
    if isinstance(content, str) and content:
        state.text_parts.append(content)
        if on_text_delta is not None:
            on_text_delta(content)
    delta_calls = delta.get("tool_calls")
    if isinstance(delta_calls, list):
        for piece in delta_calls:
            _merge_tool_call_piece(state.tool_calls, piece)


def _apply_message_fields(
    state: _StreamState,
    message: JSONObject,
    on_text_delta: Callable[[str], None] | None,
    on_thinking_delta: Callable[[str], None] | None,
) -> None:
    reasoning = _reasoning_text(message)
    if reasoning:
        state.thinking_parts.append(reasoning)
        if on_thinking_delta is not None:
            on_thinking_delta(reasoning)
    content = message.get("content")
    if isinstance(content, str) and content:
        state.text_parts.append(content)
        if on_text_delta is not None:
            on_text_delta(content)
    for index, call in enumerate(_parse_message_tool_calls(message)):
        slot = state.tool_calls.setdefault(index, {"call_id": "", "name": "", "arguments": ""})
        slot["call_id"] = call.call_id
        slot["name"] = call.name
        slot["arguments"] = call.arguments


def _parse_message_tool_calls(message: JSONObject) -> list[ProviderToolCall]:
    raw_calls = message.get("tool_calls")
    if not isinstance(raw_calls, list):
        return []
    calls: list[ProviderToolCall] = []
    for piece in raw_calls:
        if not is_json_object(piece):
            raise ProviderClientError("invalid_response_shape")
        call_id = piece.get("id")
        function = piece.get("function")
        name: object = None
        arguments: object = None
        if is_json_object(function):
            name = function.get("name")
            arguments = function.get("arguments")
        calls.append(
            ProviderToolCall(
                call_id=call_id if isinstance(call_id, str) else "",
                name=name if isinstance(name, str) else "",
                arguments=arguments if isinstance(arguments, str) else "",
            )
        )
    return calls


def _merge_tool_call_piece(tool_calls: dict[int, dict[str, str]], piece: object) -> None:
    if not is_json_object(piece):
        raise ProviderClientError("invalid_response_shape")
    index = piece.get("index")
    if not isinstance(index, int):
        raise ProviderClientError("invalid_response_shape")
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


def _stream_result(state: _StreamState) -> ParsedCompletion:
    calls = tuple(
        ProviderToolCall(call_id=slot["call_id"], name=slot["name"], arguments=slot["arguments"])
        for _, slot in sorted(state.tool_calls.items())
    )
    return ParsedCompletion(
        text="".join(state.text_parts),
        thinking="".join(state.thinking_parts),
        tool_calls=calls,
        finish_reason=state.finish_reason,
        usage=state.usage,
        saw_done=state.saw_done,
    )
