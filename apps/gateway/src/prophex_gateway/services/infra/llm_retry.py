"""全仓统一的 LLM 结构化可重试错误判据与可协作取消退避等待。"""

from __future__ import annotations

from collections.abc import Callable

import httpx

from prophex_gateway.services.infra.cancellable_pool import sleep_cancellable
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock

#: 结构化可自动重试的瞬态 provider 错误码（分析、战略研报、对话与压缩共用）。
RETRYABLE_LLM_ERROR_CODES = frozenset(
    {
        "http_429_rate_limited",
        "http_5xx_server",
        "stream_closed",
        "request_timeout",
        "network_error",
        "provider_request_failed",
        "empty_response",
    }
)


def is_retryable_llm_error(exc: Exception) -> bool:
    """优先依据异常结构化 `code` 判定是否属于可重试瞬态故障；对原始 httpx 网络异常放行。"""
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code:
        if code in RETRYABLE_LLM_ERROR_CODES:
            return True
        if code.startswith("http_429") or code.startswith("http_5"):
            return True
        return False
    if isinstance(exc, (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError)):
        return True
    text = str(exc).lower()
    return any(
        token in text for token in ("http_429", "http_5", "network_error", "request_timeout")
    )


def wait_retry_backoff(
    delay_seconds: float,
    *,
    cancel_check: Callable[[], bool] | None = None,
    deadline_at: float | None = None,
    clock: Clock = SYSTEM_CLOCK,
) -> str | None:
    """按时间片等待退避；返回 `'cancelled'` / `'timeout'` 或 `None`（正常等满）。"""
    effective_delay = max(0.0, delay_seconds)
    if deadline_at is not None:
        remaining = deadline_at - clock.monotonic()
        if remaining <= 0:
            return "timeout"
        effective_delay = min(effective_delay, remaining)
    cancelled = sleep_cancellable(
        effective_delay,
        cancel_check=cancel_check,
        poll_interval=0.1,
        clock=clock,
    )
    if cancelled:
        return "cancelled"
    if deadline_at is not None and clock.monotonic() >= deadline_at:
        return "timeout"
    return None
