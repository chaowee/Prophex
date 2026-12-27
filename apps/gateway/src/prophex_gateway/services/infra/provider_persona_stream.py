"""分析角色（Persona）的流式适配层。

SSE/JSON 解析、超时形状与错误分类由 `provider_client` / `provider_protocol` 统一承担；
这里只保留 persona 侧既有错误码面、取消异常类型与空文本/流截断校验。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from prophex_gateway.json_types import JSONObject
from prophex_gateway.services.infra.provider_client import ProviderClient
from prophex_gateway.services.infra.provider_protocol import (
    ParsedCompletion,
    ProviderClientError,
    ProviderStreamCancelled,
    build_stream_timeout,
    compact_provider_error,
)

_DEFAULT_CONNECT_TIMEOUT_SECONDS = 15.0
_DEFAULT_POOL_TIMEOUT_SECONDS = 15.0


class PersonaStreamCancelled(RuntimeError):
    """取消旗标在 SSE 流读取期间置位，连接已当场关闭。"""


@dataclass(frozen=True)
class RawStreamCompletion:
    content: str
    finish_reason: str | None = None
    usage: JSONObject | None = None


def stream_persona_completion(
    provider: ProviderClient,
    *,
    base_url: str,
    api_key: str | None,
    payload: JSONObject,
    read_timeout_seconds: float,
    cancel_check: Callable[[], bool] | None,
    error_factory: Callable[[str, str | None], Exception],
) -> RawStreamCompletion:
    """发起一次流式补全并在块边界响应 `cancel_check()`。"""
    read_timeout = max(1.0, read_timeout_seconds)
    timeout = build_stream_timeout(
        read_timeout,
        connect_timeout_seconds=min(_DEFAULT_CONNECT_TIMEOUT_SECONDS, read_timeout),
        pool_timeout_seconds=_DEFAULT_POOL_TIMEOUT_SECONDS,
    )
    try:
        parsed = provider.stream_completion(
            base_url=base_url,
            api_key=api_key,
            payload=payload,
            timeout=timeout,
            cancel_check=cancel_check,
        )
    except ProviderStreamCancelled:
        raise PersonaStreamCancelled("cancelled") from None
    except ProviderClientError as exc:
        code, detail = compact_provider_error(exc)
        raise error_factory(code, detail) from exc
    return _validate_persona_completion(parsed, error_factory)


def _validate_persona_completion(
    parsed: ParsedCompletion,
    error_factory: Callable[[str, str | None], Exception],
) -> RawStreamCompletion:
    if not parsed.text.strip():
        raise error_factory("empty_completion_text", None)
    if not parsed.saw_done and parsed.finish_reason is None:
        raise error_factory("network_error", "sse_stream_truncated_before_completion")
    return RawStreamCompletion(
        content=parsed.text,
        finish_reason=parsed.finish_reason,
        usage=parsed.usage,
    )
