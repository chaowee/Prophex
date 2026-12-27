"""图表请求的合并与短缓存：同一 cache_key 只让一个请求去取，其余等它的结果。

**为什么单独一层**：这一段只关心"同一次取数被并发要了两遍时怎么办"，与行情源的判据、
本地库的补数策略、响应来源的盖章都无关。`MarketService` 只做装配与转发，
这张表独立成类后可分别验证并发、失败传播与 TTL 缓存。

**失败也要传给等在门口的人**：先到的那个取数失败时，后来者会拿到同一个异常，而不是自己再取
一次——一次上游抖动不该被放大成 N 次请求。失败不进缓存（TTL 缓存只存成功的结果）。
"""

from __future__ import annotations

from collections.abc import Callable

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.error_codes import MARKET_LIVE_UNAVAILABLE
from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.market import MarketChartResponse
from prophex_gateway.services.infra.cache_utils import TTLLRUCache
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.coverage import last_closed_epoch
from prophex_gateway.services.infra.single_flight import ResolvedValue, SingleFlightGate
from prophex_gateway.services.market.constants import CHART_CACHE_TTL_SECONDS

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


class ChartRequestCache:
    """按 `cache_key` 合并并缓存图表响应；`cache_key=None` 的请求不合并也不缓存。"""

    def __init__(
        self,
        *,
        max_size: int = CHART_CACHE_MAX_SIZE,
        ttl_seconds: float = CHART_CACHE_TTL_SECONDS,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._cache = TTLLRUCache[MarketChartResponse](
            max_size=max_size, ttl_seconds=ttl_seconds, clock=clock
        )
        self._flights = SingleFlightGate[MarketChartResponse]()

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

        acquired = self._flights.acquire(cache_key, resolve=lambda: self._cache.get(cache_key))
        if isinstance(acquired, ResolvedValue):
            return acquired.value
        flight = acquired.flight

        if not acquired.leader:
            flight.wait()
            shared_result = flight.result
            if shared_result is not None:
                return shared_result
            flight.raise_if_error()
            raise ValueError(MARKET_LIVE_UNAVAILABLE)

        try:
            result = fetch()
            if result.data_source == "live":
                self._cache.set(cache_key, result)
            flight.set_result(result)
            return result
        except Exception as exc:
            flight.set_error(exc)
            raise
        finally:
            self._flights.release(acquired)
