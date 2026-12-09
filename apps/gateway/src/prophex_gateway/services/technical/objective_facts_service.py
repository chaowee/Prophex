"""按周期的客观事实：POC/VAH/VAL + 九条末根 K 线信号。

事实不是一份全局对象：POC/VAH/VAL 与九条信号都跟着 `(symbol, timeframe, 最后一根已收盘 K)`
走。本模块只提供**一套定义**，HTTP 识别页与分析编排都从这里取；区别只是缓存键里的
`data_source`（分析只吃 live，识别页可用 cached）。

不在这里做提示词定形、不读图层、不判断候选——那些是调用方的事。九条信号直接用
`candle_signals_at`，不为九条布尔重算一遍完整技术指标。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Final, Protocol

from prophex_gateway.models.technical import (
    CANDLE_SIGNAL_DIRECTIONS,
    MarketAnalysisSnapshot,
)
from prophex_gateway.services.infra.cache_utils import TTLLRUCache
from prophex_gateway.services.infra.price_metrics import reference_range
from prophex_gateway.services.market.fact_window import FactSnapshot
from prophex_gateway.services.market.market_levels import LevelReadout, volume_profile_levels
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS
from prophex_gateway.services.technical.candle_signals import SIGNAL_NAMES, candle_signals_at

FACTS_CACHE_MAX_SIZE: Final = 32
FACTS_CACHE_TTL_SECONDS: Final = 300.0


class FactSnapshotProvider(Protocol):
    """事实取数入口：真实现是 `MarketService.build_fact_snapshot`。"""

    def build_fact_snapshot(self, symbol: str, *, timeframe: str) -> FactSnapshot: ...


@dataclass(frozen=True)
class ObjectiveFacts:
    """一档的事实快照。`as_of` 是末根已收盘 K 的时间，不是计算墙钟。"""

    timeframe: str
    as_of: str | None
    data_source: str
    levels: tuple[LevelReadout, ...]
    candle_signals: tuple[dict[str, Any], ...]


def facts_for_snapshot(snapshot: MarketAnalysisSnapshot, *, data_source: str) -> ObjectiveFacts:
    """从一帧行情算出这一档的事实；`as_of` 取末根已收盘 K 线的收盘覆盖时刻。"""
    candles = snapshot.candles
    levels = tuple(volume_profile_levels(candles, reference_range(candles)))
    period_ms = TIMEFRAME_MS.get(snapshot.timeframe)
    coverage_dt = (
        candles[-1].ts + timedelta(milliseconds=period_ms)
        if candles and period_ms is not None
        else (candles[-1].ts if candles else None)
    )
    as_of = coverage_dt.isoformat().replace("+00:00", "Z") if coverage_dt is not None else None
    flags = candle_signals_at(candles, len(candles) - 1) if candles else {}
    signals = tuple(
        {
            "name": name,
            "active": bool(flags.get(name, False)),
            "direction": CANDLE_SIGNAL_DIRECTIONS[name],
        }
        for name in SIGNAL_NAMES
    )
    return ObjectiveFacts(
        timeframe=snapshot.timeframe,
        as_of=as_of,
        data_source=data_source,
        levels=levels,
        candle_signals=signals,
    )


class ObjectiveFactsService:
    """一档一份快照，按 `(symbol, timeframe, 末根 K, data_source)` 复用。

    缓存是**惰性预热**：谁先问谁触发计算，同一份快照不会在识别页与分析编排里算出两个值。
    `cached` 与 `live` 分开缓存：两者可能落在不同的最后一根 K 上，不能互相冒充。
    """

    def __init__(
        self,
        market_service: FactSnapshotProvider,
        *,
        cache: TTLLRUCache[ObjectiveFacts] | None = None,
    ) -> None:
        self._market_service = market_service
        self._cache = cache or TTLLRUCache[ObjectiveFacts](
            max_size=FACTS_CACHE_MAX_SIZE, ttl_seconds=FACTS_CACHE_TTL_SECONDS
        )

    def for_snapshot(self, snapshot: MarketAnalysisSnapshot, *, data_source: str) -> ObjectiveFacts:
        key = facts_cache_key(snapshot, data_source=data_source)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        facts = facts_for_snapshot(snapshot, data_source=data_source)
        self._cache.set(key, facts)
        return facts

    def read_many(
        self, symbol: str, timeframes: Sequence[str]
    ) -> tuple[list[ObjectiveFacts], list[str]]:
        """按档读取；某一档取不到只记进 `unavailable`，不让整页 503。

        底层快照只读本地（`build_fact_snapshot`），所以这是一条**读取面**方法：
        缺的档如实 `unavailable`，不为任何一档等上游。
        """
        items: list[ObjectiveFacts] = []
        unavailable: list[str] = []
        for timeframe in dict.fromkeys(timeframes):
            try:
                fact = self._market_service.build_fact_snapshot(symbol, timeframe=timeframe)
            except ValueError:
                unavailable.append(timeframe)
                continue
            items.append(self.for_snapshot(fact.snapshot, data_source=fact.data_source))
        return items, unavailable


def facts_cache_key(snapshot: MarketAnalysisSnapshot, *, data_source: str) -> str:
    """缓存身份含能改变事实的全部维度：标的、周期、起止已收盘 K、窗口根数与数据来源。"""
    first_bar = snapshot.candles[0].ts.isoformat() if snapshot.candles else "none"
    last_bar = snapshot.candles[-1].ts.isoformat() if snapshot.candles else "none"
    return (
        f"{snapshot.symbol}|{snapshot.timeframe}|{first_bar}|{last_bar}"
        f"|{len(snapshot.candles)}|{data_source}"
    )
