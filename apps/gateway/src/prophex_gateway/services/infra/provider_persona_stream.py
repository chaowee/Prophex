"""分析角色（Persona）专用 SSE 流式推理读取器与即时断流器。

为什么与 `chat/provider.py` 一样采用真流（`client.stream` + `stream=True`）：
1. 阻塞式 `client.request("POST")` 必须等上游整份长推理（`thinking_level=high/max` 常达数十秒）全部
   生成完毕才会返回首字节——期间用户点击「取消任务」只能让外层轮询先返回，工作线程仍死卡在连接上继续
   消耗远端推理算力与工作池槽位。
2. 改用 SSE 逐行消费并在每一行边界检查 `cancel_check()` 后，一旦任务取消或超时，立即退出
   `with client.stream(...)` 关闭底层 TCP/TLS 流，当场终止远端生成计费并归还工作线程。
3. 同时兼容返回 `application/json` 单包的 OpenAI 兼容服务端或测试桩，无需双套调用路径。
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime

import httpx

from prophex_gateway.json_types import JSONObject, is_json_object
from prophex_gateway.services.infra.proxy import redact_proxy_credentials

_SSE_DONE = "[DONE]"
_DEFAULT_CONNECT_TIMEOUT_SECONDS = 15.0
_DEFAULT_WRITE_TIMEOUT_SECONDS = 30.0
_DEFAULT_POOL_TIMEOUT_SECONDS = 15.0


class PersonaStreamCancelled(RuntimeError):
    """取消旗标在 SSE 流读取期间置位，连接已当场关闭。"""


@dataclass(frozen=True)
class RawStreamCompletion:
    content: str
    finish_reason: str | None = None
    usage: JSONObject | None = None


def parse_retry_after_seconds(raw_value: str | None, *, default: float = 0.5) -> float:
    """安全解析 `Retry-After`（支持秒数与 HTTP-date 两种 RFC 格式，上限 30s）。"""
    if not raw_value:
        return default
    stripped = raw_value.strip()
    with contextlib.suppress(ValueError):
        return min(30.0, max(0.0, float(stripped)))
    try:
        parsed = parsedate_to_datetime(stripped)
    except (TypeError, ValueError):
        return default
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    from datetime import datetime

    delta = (parsed.astimezone(timezone.utc) - datetime.now(timezone.utc)).total_seconds()
    return min(30.0, max(0.0, delta))


def _finish_reason(choice: JSONObject) -> str | None:
    value = choice.get("finish_reason")
    return value if isinstance(value, str) and value else None


def _token_usage(value: object) -> JSONObject | None:
    if not isinstance(value, dict):
        return None
    usage: JSONObject = {
        key: item
        for key, item in value.items()
        if isinstance(key, str) and isinstance(item, int) and not isinstance(item, bool)
    }
    prompt_details = value.get("prompt_tokens_details")
    if isinstance(prompt_details, dict):
        cached = prompt_details.get("cached_tokens")
        if (
            isinstance(cached, int)
            and not isinstance(cached, bool)
            and "prompt_cache_hit_tokens" not in usage
        ):
            usage["prompt_cache_hit_tokens"] = cached
    return usage or None


def _parse_single_json_completion(
    raw_text: str,
    *,
    error_factory: Callable[[str, str | None], Exception],
) -> RawStreamCompletion:
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise error_factory("invalid_response_json", None) from exc
    if not is_json_object(parsed):
        raise error_factory("invalid_response_shape", None)
    choices = parsed.get("choices")
    if not isinstance(choices, list) or not choices or not is_json_object(choices[0]):
        raise error_factory("invalid_completion_payload", None)
    message = choices[0].get("message")
    if not is_json_object(message):
        raise error_factory("invalid_completion_payload", None)
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise error_factory("empty_completion_text", None)
    return RawStreamCompletion(
        content=content,
        finish_reason=_finish_reason(choices[0]),
        usage=_token_usage(parsed.get("usage")),
    )


def _consume_sse_lines(
    lines: Iterator[str],
    *,
    cancel_check: Callable[[], bool] | None,
    error_factory: Callable[[str, str | None], Exception],
) -> RawStreamCompletion:
    content_parts: list[str] = []
    finish_reason: str | None = None
    usage: JSONObject | None = None
    for raw_line in lines:
        if cancel_check is not None and cancel_check():
            raise PersonaStreamCancelled("cancelled")
        line = raw_line.strip()
        if not line or not line.startswith("data:"):
            continue
        data = line[len("data:") :].strip()
        if data == _SSE_DONE:
            break
        try:
            chunk = json.loads(data)
        except json.JSONDecodeError as exc:
            raise error_factory("invalid_response_json", None) from exc
        if not is_json_object(chunk):
            raise error_factory("invalid_response_shape", None)
        parsed_usage = _token_usage(chunk.get("usage"))
        if parsed_usage is not None:
            usage = parsed_usage
        choices = chunk.get("choices")
        if not isinstance(choices, list) or not choices or not is_json_object(choices[0]):
            continue
        choice = choices[0]
        raw_finish = _finish_reason(choice)
        if raw_finish is not None:
            finish_reason = raw_finish
        delta = choice.get("delta")
        if is_json_object(delta):
            piece = delta.get("content")
            if isinstance(piece, str) and piece:
                content_parts.append(piece)
        else:
            message = choice.get("message")
            if is_json_object(message):
                piece = message.get("content")
                if isinstance(piece, str) and piece:
                    content_parts.append(piece)
    content = "".join(content_parts)
    if not content.strip():
        raise error_factory("empty_completion_text", None)
    return RawStreamCompletion(content=content, finish_reason=finish_reason, usage=usage)


def stream_persona_completion(
    client: httpx.Client,
    *,
    url: str,
    payload_bytes: bytes,
    headers: dict[str, str],
    read_timeout_seconds: float,
    cancel_check: Callable[[], bool] | None,
    error_factory: Callable[[str, str | None], Exception],
) -> RawStreamCompletion:
    """发起一次流式补全请求并在块边界响应 `cancel_check()`。"""
    if cancel_check is not None and cancel_check():
        raise PersonaStreamCancelled("cancelled")
    timeout = httpx.Timeout(
        connect=min(_DEFAULT_CONNECT_TIMEOUT_SECONDS, max(1.0, read_timeout_seconds)),
        read=max(1.0, read_timeout_seconds),
        write=_DEFAULT_WRITE_TIMEOUT_SECONDS,
        pool=_DEFAULT_POOL_TIMEOUT_SECONDS,
    )
    try:
        with client.stream(
            "POST",
            url,
            content=payload_bytes,
            headers=headers,
            timeout=timeout,
        ) as response:
            if not response.is_success:
                response.read()
                if response.status_code == 429:
                    raise error_factory("http_429_rate_limited", None)
                raise error_factory(f"http_{response.status_code}", None)
            content_type = (response.headers.get("Content-Type") or "").lower()
            if "text/event-stream" not in content_type:
                raw_body = response.read().decode("utf-8", errors="replace")
                if "data:" in raw_body and _SSE_DONE in raw_body:
                    return _consume_sse_lines(
                        iter(raw_body.splitlines()),
                        cancel_check=cancel_check,
                        error_factory=error_factory,
                    )
                return _parse_single_json_completion(raw_body, error_factory=error_factory)
            return _consume_sse_lines(
                response.iter_lines(),
                cancel_check=cancel_check,
                error_factory=error_factory,
            )
    except PersonaStreamCancelled:
        raise
    except httpx.ProxyError as exc:
        raise error_factory("proxy_error", redact_proxy_credentials(str(exc))) from exc
    except httpx.TimeoutException as exc:
        raise error_factory("request_timeout", None) from exc
    except (httpx.NetworkError, httpx.RemoteProtocolError) as exc:
        raise error_factory("network_error", None) from exc
    except httpx.HTTPError as exc:
        raise error_factory("network_error", redact_proxy_credentials(str(exc))) from exc
