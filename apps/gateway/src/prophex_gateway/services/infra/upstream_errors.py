"""全仓统一的上游 HTTP 传输异常与状态码分类底座。"""

from __future__ import annotations

import re
from typing import Literal

import httpx

from prophex_gateway.services.infra.proxy import redact_proxy_credentials

UpstreamErrorKind = Literal[
    "region_restricted_451",
    "region_restricted_403",
    "rate_limited",
    "proxy_error",
    "request_timeout",
    "network_error",
    "server_error",
    "other",
]

_HTTP_5XX_RE = re.compile(r"(?:^|\b)http[_ ]5\d\d(?:\b|$)")


def classify_httpx_transport_error(exc: httpx.HTTPError) -> tuple[str, str]:
    """将 httpx 传输异常统一映射为 `(code, redacted_detail)`。"""
    detail = redact_proxy_credentials(str(exc))
    if isinstance(exc, httpx.ProxyError):
        return "proxy_error", detail
    if isinstance(exc, httpx.TimeoutException):
        return "request_timeout", detail
    return "network_error", detail


def classify_upstream_http_health(
    status_code: int,
) -> Literal["region_restricted", "rate_limited", "error"]:
    """区分地区/访问受限（451/403）、限流（429/418）与普通上游错误。"""
    if status_code in {451, 403}:
        return "region_restricted"
    if status_code in {429, 418}:
        return "rate_limited"
    return "error"


def classify_upstream_error_text(
    code_or_text: str | None,
    detail: str | None = None,
) -> UpstreamErrorKind:
    """将错误码或诊断短语统一归类，供行情刷新、路由信封、选美与诊断页共用。"""
    combined = " ".join(part.strip().lower() for part in (code_or_text or "", detail or "") if part)
    if not combined:
        return "other"
    if combined.startswith("proxy_error") or "live probe proxy_error" in combined:
        return "proxy_error"
    if "http_451" in combined or "http 451" in combined:
        return "region_restricted_451"
    if "http_403" in combined or "http 403" in combined:
        return "region_restricted_403"
    if "region_restricted" in combined or "restricted" in combined:
        return "region_restricted_451"
    if (
        "http_418" in combined
        or "http_429" in combined
        or "http 418" in combined
        or "http 429" in combined
        or "rate_limited" in combined
        or "rate limited" in combined
    ):
        return "rate_limited"
    if combined.startswith("request_timeout") or "live probe request_timeout" in combined:
        return "request_timeout"
    if combined.startswith("network_error") or "live probe network_error" in combined:
        return "network_error"
    if _HTTP_5XX_RE.search(combined) is not None:
        return "server_error"
    return "other"
