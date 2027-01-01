from __future__ import annotations

import re
import threading
from typing import Protocol

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.upstream_errors import classify_upstream_error_text


class RateLimitErrorView(Protocol):
    code: str
    detail: str | None
    retry_after_seconds: float | None
    egress_fingerprint: str | None


class MarketRefreshBackoff:
    """Cooldown after Binance rate-limits a refresh.

    冷却只由上游限流（429/418）触发：那是上游"过 X 秒再来"的协议义务，必须遵守，
    显式重连也不例外。瞬时失败（超时/网络错误）**不记账**——自动路径各有自己的节拍
    （刷新线、流的指数退避），再叠一层冷却只会静默吞掉用户的显式取证。

    冷却针对**发生错误的那次请求实际使用的出口**（错误自带 `egress_fingerprint`），
    出口指纹变了就视同过期——旧出口的限流/封禁对新出口不成立，不能拿旧出口的
    等待时间拦新出口的取证（"用户后开代理"的自愈就靠这条）。
    """

    RATE_LIMIT_FALLBACK_SECONDS = 60
    MAX_RATE_LIMIT_SECONDS = 15 * 60

    def __init__(self, *, clock: Clock = SYSTEM_CLOCK) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._until: float | None = None
        self._egress: str | None = None

    def is_active(self, egress: str) -> bool:
        with self._lock:
            return self._is_active_locked(egress)

    def _is_active_locked(self, egress: str) -> bool:
        if self._until is None:
            return False
        if egress != self._egress:
            self._until = None
            return False
        if self._clock.monotonic() >= self._until:
            self._until = None
            return False
        return True

    def record(self, error: RateLimitErrorView) -> str:
        """非限流错误只交还原话（不记账）；限流错误记冷却并返回稳定短语。"""
        if error.code not in {"http_418", "http_429"}:
            return str(error)
        cooldown = self.RATE_LIMIT_FALLBACK_SECONDS
        if error.retry_after_seconds is not None:
            cooldown = max(1, min(self.MAX_RATE_LIMIT_SECONDS, round(error.retry_after_seconds)))
        match = re.search(r"banned until\s+(\d+)", error.detail or "", flags=re.IGNORECASE)
        if match is not None:
            ban_until_seconds = int(match.group(1)) / 1000
            cooldown = max(
                1,
                min(
                    self.MAX_RATE_LIMIT_SECONDS,
                    int(ban_until_seconds - self._clock.now().timestamp()),
                ),
            )
        with self._lock:
            self._egress = error.egress_fingerprint
            self._until = self._clock.monotonic() + cooldown
        return f"binance_rate_limited_retry_after_{cooldown}s"

    def retry_after_seconds(self, egress: str) -> float | None:
        """剩余冷却秒数；没有生效中的退避（含出口已变）时为 None。"""
        with self._lock:
            if not self._is_active_locked(egress) or self._until is None:
                return None
            return max(0.0, self._until - self._clock.monotonic())

    def clear(self) -> None:
        with self._lock:
            self._until = None


def localized_refresh_reason(error: str | None) -> str | None:
    """把"上次刷新为什么失败"翻译成 readiness detail 里那句人话。

    `BinanceClientError` 的原话（`code:detail`）进日志与事件；这一层只负责面向用户的
    稳定短语——认不出的原样返回，不编一个原因。
    """
    if error is None:
        return None
    if error == "binance_snapshot_unavailable":
        return "Binance snapshot unavailable"
    kind = classify_upstream_error_text(error)
    if kind == "region_restricted_451" and error == "http_451":
        return "Binance region restricted (HTTP 451)"
    if kind == "region_restricted_403" and error == "http_403":
        return "Binance access forbidden (HTTP 403)"
    if kind == "server_error" and re.fullmatch(r"http_5\d\d", error):
        return f"Binance upstream error (HTTP {error.removeprefix('http_')})"
    if kind == "network_error":
        return "Binance live probe network_error"
    if kind == "proxy_error":
        return "Binance live probe proxy_error"
    if kind == "request_timeout":
        return "Binance live probe request_timeout"
    if error.startswith("binance_rate_limited"):
        return error.replace("_", " ")
    return error
