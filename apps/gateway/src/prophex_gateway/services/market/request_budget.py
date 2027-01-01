"""Binance 上游请求权重桶、衍生品 5 分钟窗口预算与前后台分层节流。

为什么拆出独立模块：
1. 保持 `BinanceClient` 专注协议编解码与 HTTP 传输，同时为后台长任务（显式历史下载、分析窗口补洞、
   自选衍生品预热）提供统一的线程局部节流上下文（`background_budget_pacing`），无需侵入
   `KlinesProvider` 签名或让 `market_store` 反向依赖 `market` 包。
2. 前台请求快速失败（`wait=False, reserve=0`），后台批量任务平滑等待并保留 `45` 权重余量
   （`wait=True, reserve=45`），既彻底终结下载超过 24 页即自爆 `local_rate_budget_exhausted`，
   又确保后台满载下载时前台 `get_ticker_24h (weight=40)` 随时放行。
"""

from __future__ import annotations

import contextvars
import threading
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK

FAPI_UPSTREAM_LIMIT_1M = 2400
FUTURES_DATA_WINDOW_SECONDS = 300.0
FUTURES_DATA_BUDGET_5M = 800
BACKGROUND_WEIGHT_RESERVE = 45
BACKGROUND_FUTURES_DATA_RESERVE = 40
_MAX_WAIT_SLICE_SECONDS = 0.2


@dataclass(frozen=True)
class PacingPolicy:
    wait: bool = False
    reserve: int = 0
    futures_reserve: int = 0
    should_stop: Callable[[], bool] | None = None


_DEFAULT_PACING_POLICY = PacingPolicy()
_PACING_POLICY: contextvars.ContextVar[PacingPolicy | None] = contextvars.ContextVar(
    "binance_pacing_policy",
    default=None,
)


def current_pacing_policy() -> PacingPolicy:
    policy = _PACING_POLICY.get()
    return _DEFAULT_PACING_POLICY if policy is None else policy


@contextmanager
def background_budget_pacing(
    *,
    should_stop: Callable[[], bool] | None = None,
    reserve: int = BACKGROUND_WEIGHT_RESERVE,
    futures_reserve: int = BACKGROUND_FUTURES_DATA_RESERVE,
) -> Iterator[None]:
    """将当前调用链标记为后台可等待节流模式，自动避让前台突发权重并响应取消旗标。"""
    token = _PACING_POLICY.set(
        PacingPolicy(
            wait=True,
            reserve=max(0, reserve),
            futures_reserve=max(0, futures_reserve),
            should_stop=should_stop,
        )
    )
    try:
        yield
    finally:
        _PACING_POLICY.reset(token)


class BinanceRequestBudget:
    """单出口 IP 的线程安全请求权重令牌桶，支持上游已用权重头对账与后台等待获取。"""

    def __init__(
        self,
        *,
        per_minute: int,
        burst: int = 120,
        clock: Callable[[], float] = SYSTEM_CLOCK.monotonic,
        sleeper: Callable[[float], None] = SYSTEM_CLOCK.sleep,
    ) -> None:
        self._per_minute = max(1, per_minute)
        self._capacity = min(self._per_minute, max(1, burst))
        self._clock = clock
        self._sleeper = sleeper
        self._tokens = float(self._capacity)
        self._updated_at = self._clock()
        self._egress_fingerprint: str | None = None
        self._lock = threading.Lock()

    @property
    def per_minute(self) -> int:
        return self._per_minute

    def _sync_egress_locked(self, egress_fingerprint: str | None, now: float) -> None:
        if egress_fingerprint is None:
            return
        if self._egress_fingerprint is None:
            self._egress_fingerprint = egress_fingerprint
            return
        if self._egress_fingerprint != egress_fingerprint:
            self._egress_fingerprint = egress_fingerprint
            self._tokens = float(self._capacity)
            self._updated_at = now

    def _refill_locked(self, now: float) -> None:
        elapsed = max(0.0, now - self._updated_at)
        self._tokens = min(
            float(self._capacity),
            self._tokens + elapsed * self._per_minute / 60.0,
        )
        self._updated_at = now

    def try_acquire(self, weight: int, *, egress_fingerprint: str | None = None) -> bool:
        return self.acquire(weight, wait=False, egress_fingerprint=egress_fingerprint)

    def acquire(
        self,
        weight: int,
        *,
        wait: bool = False,
        should_stop: Callable[[], bool] | None = None,
        reserve: int = 0,
        egress_fingerprint: str | None = None,
    ) -> bool:
        if weight <= 0:
            return True
        if weight > self._capacity:
            return False
        effective_reserve = min(max(0, reserve), max(0, self._capacity - weight))
        needed = float(weight + effective_reserve)
        while True:
            if should_stop is not None and should_stop():
                return False
            with self._lock:
                now = self._clock()
                self._sync_egress_locked(egress_fingerprint, now)
                self._refill_locked(now)
                if self._tokens >= needed:
                    self._tokens -= weight
                    return True
                if not wait:
                    return False
                deficit = needed - self._tokens
                sleep_seconds = min(
                    _MAX_WAIT_SLICE_SECONDS,
                    max(0.005, deficit * 60.0 / self._per_minute),
                )
            self._sleeper(sleep_seconds)

    def reconcile_used_weight(
        self, used_weight_1m: int, *, egress_fingerprint: str | None = None
    ) -> None:
        """按上游 `X-MBX-USED-WEIGHT-1M` 单向下调同出口突发余量，忽略跨出口在途回包污染。"""
        if used_weight_1m < 0:
            return
        with self._lock:
            now = self._clock()
            if egress_fingerprint is not None:
                if self._egress_fingerprint is None:
                    self._egress_fingerprint = egress_fingerprint
                elif self._egress_fingerprint != egress_fingerprint:
                    return
            self._refill_locked(now)
            upstream_limit = max(FAPI_UPSTREAM_LIMIT_1M, self._per_minute)
            upstream_remaining = max(0, upstream_limit - used_weight_1m)
            self._tokens = min(self._tokens, float(upstream_remaining))


class FuturesDataWindowBudget:
    """Binance `/futures/data/*` 独立的 5 分钟滑动窗口请求次数预算（上游硬上限 1000 次 / 5m）。"""

    def __init__(
        self,
        *,
        max_requests: int = FUTURES_DATA_BUDGET_5M,
        window_seconds: float = FUTURES_DATA_WINDOW_SECONDS,
        clock: Callable[[], float] = SYSTEM_CLOCK.monotonic,
        sleeper: Callable[[float], None] = SYSTEM_CLOCK.sleep,
    ) -> None:
        self._max_requests = max(1, max_requests)
        self._window_seconds = max(1.0, window_seconds)
        self._clock = clock
        self._sleeper = sleeper
        self._timestamps: deque[float] = deque()
        self._egress_fingerprint: str | None = None
        self._lock = threading.Lock()

    def _sync_egress_locked(self, egress_fingerprint: str | None) -> None:
        if egress_fingerprint is None:
            return
        if self._egress_fingerprint is None:
            self._egress_fingerprint = egress_fingerprint
            return
        if self._egress_fingerprint != egress_fingerprint:
            self._egress_fingerprint = egress_fingerprint
            self._timestamps.clear()

    def _evict_expired_locked(self, now: float) -> None:
        cutoff = now - self._window_seconds
        while self._timestamps and self._timestamps[0] <= cutoff:
            self._timestamps.popleft()

    def acquire(
        self,
        *,
        wait: bool = False,
        should_stop: Callable[[], bool] | None = None,
        reserve: int = 0,
        egress_fingerprint: str | None = None,
    ) -> bool:
        effective_reserve = min(max(0, reserve), max(0, self._max_requests - 1))
        limit = self._max_requests - effective_reserve
        while True:
            if should_stop is not None and should_stop():
                return False
            with self._lock:
                now = self._clock()
                self._sync_egress_locked(egress_fingerprint)
                self._evict_expired_locked(now)
                if len(self._timestamps) < limit:
                    self._timestamps.append(now)
                    return True
                if not wait:
                    return False
                oldest = self._timestamps[0]
                wait_until_release = max(0.005, (oldest + self._window_seconds) - now)
                sleep_seconds = min(_MAX_WAIT_SLICE_SECONDS, wait_until_release)
            self._sleeper(sleep_seconds)


def parse_http_server_ceiling_ms(raw_date: str | None) -> int | None:
    """将 HTTP `Date` 头解析为该秒上界毫秒（`+999ms`），无头或格式非法时返回 `None`。"""
    if not raw_date:
        return None
    try:
        parsed = parsedate_to_datetime(raw_date)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.astimezone(timezone.utc).timestamp() * 1000) + 999
