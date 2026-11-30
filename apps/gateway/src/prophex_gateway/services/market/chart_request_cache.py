"""图表请求的合并与短缓存：同一 cache_key 只让一个请求去取，其余等它的结果。

**为什么单独一层**：这一段只关心"同一次取数被并发要了两遍时怎么办"，与行情源的判据、
本地库的补数策略、响应来源的盖章都无关。搬出来之后 `MarketService` 仍然只做装配与转发，
这张表也能被直接测（并发、失败传播、TTL 缓存三件事各有一个入口）。

**失败也要传给等在门口的人**：先到的那个取数失败时，后来者会拿到同一个异常，而不是自己再取
一次——一次上游抖动不该被放大成 N 次请求。失败不进缓存（TTL 缓存只存成功的结果）。
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass

from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.market import MarketChartResponse
from prophex_gateway.services.infra.cache_utils import TTLLRUCache
from prophex_gateway.services.market.constants import CHART_CACHE_TTL_SECONDS
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS, last_closed_epoch

CHART_CACHE_MAX_SIZE = 50


def build_chart_cache_key(
    *,
    symbol: str,
    timeframe: str,
    limit: int,
    fill: bool,
    output_language: str,
    now_ms: int,
) -> str:
    """图表窗口缓存键：绑定最近已收盘格点，跨收盘边界立即失效。"""
    closed_slot = last_closed_epoch(now_ms, timeframe) if timeframe in TIMEFRAME_MS else 0
    return (
        f"{symbol}:{timeframe}:{limit}:closed-{closed_slot}:"
        f"fill-{fill}:{normalize_output_language(output_language)}"
    )


@dataclass
class ChartFetchInFlight:
    event: threading.Event
    result: MarketChartResponse | None = None
    error: Exception | None = None


class ChartRequestCache:
    """按 `cache_key` 合并并缓存图表响应；`cache_key=None` 的请求不合并也不缓存。"""

    def __init__(
        self,
        *,
        max_size: int = CHART_CACHE_MAX_SIZE,
        ttl_seconds: float = CHART_CACHE_TTL_SECONDS,
    ) -> None:
        self._cache = TTLLRUCache[MarketChartResponse](max_size=max_size, ttl_seconds=ttl_seconds)
        self._lock = threading.Lock()
        self._fetches: dict[str, ChartFetchInFlight] = {}

    def clear(self) -> None:
        self._cache.clear()

    def get_or_fetch(
        self,
        cache_key: str | None,
        fetch: Callable[[], MarketChartResponse],
    ) -> MarketChartResponse:
        if cache_key is None:
            return fetch()

        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        with self._lock:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return cached
            in_flight = self._fetches.get(cache_key)
            if in_flight is None:
                in_flight = ChartFetchInFlight(event=threading.Event())
                self._fetches[cache_key] = in_flight
                owns_fetch = True
            else:
                owns_fetch = False

        if not owns_fetch:
            in_flight.event.wait()
            if in_flight.result is not None:
                return in_flight.result
            if in_flight.error is not None:
                raise in_flight.error
            raise ValueError(MARKET_LIVE_UNAVAILABLE)

        try:
            result = fetch()
            if result.data_source == "live":
                self._cache.set(cache_key, result)
            in_flight.result = result
            return result
        except Exception as exc:
            in_flight.error = exc
            raise
        finally:
            with self._lock:
                self._fetches.pop(cache_key, None)
                in_flight.event.set()
