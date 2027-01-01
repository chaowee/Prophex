"""客观事实的读取面快照：允许 cached，只读本地库、不等上游。

分析侧 `build_snapshot` 的 only-live 闸门不在这里、也不被这里放宽；本模块只服务客观背景/位读数
这类读取面。缺的数据如实报 `unavailable`，不去上游补；分析另有 `build_snapshot`。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from prophex_gateway.contracts.generated import (
    TIMEFRAME_MS,
    MarketDataSource,
)
from prophex_gateway.models.market import MarketChartResponse
from prophex_gateway.models.technical import MarketAnalysisSnapshot
from prophex_gateway.services.infra.coverage import last_closed_epoch
from prophex_gateway.services.infra.protocols import MarketDataStoreBackend
from prophex_gateway.services.market.analysis_window import ANALYSIS_WINDOW_BARS
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market.chart_windows import read_chart_window
from prophex_gateway.services.market.market_formatting import (
    ohlc_is_usable,
    snapshot_candles,
    status_message_for_source,
)
from prophex_gateway.services.market.refresh_backoff import localized_refresh_reason


class FactMarket(Protocol):
    """事实快照需要的 MarketService 切片；传 `self` 而不是八个小回调。"""

    def current_live_source(self) -> MarketDataSource: ...

    @property
    def _last_refresh_error(self) -> str | None: ...

    def get_chart_window(
        self,
        symbol: str,
        *,
        timeframe: str,
        limit: int,
        include_forming: bool,
        fill: bool = True,
    ) -> MarketChartResponse: ...

    def _record_fetch_error(self, error: str) -> None: ...

    _market_data_store: MarketDataStoreBackend | None
    _binance_client: BinanceClient | None


@dataclass(frozen=True)
class FactSnapshot:
    """事实读数的一帧：快照 + 来源 + 读到时刻。分析侧不读它。"""

    snapshot: MarketAnalysisSnapshot
    data_source: MarketDataSource
    refreshed_at: datetime | None


def read_fact_snapshot(
    service: FactMarket,
    symbol: str,
    timeframe: str,
    *,
    limit: int = ANALYSIS_WINDOW_BARS,
) -> FactSnapshot:
    """源 live 时从本地库读、否则走 `local_only` —— 两条分支都不补数，空库才 503。"""
    effective_limit = max(ANALYSIS_WINDOW_BARS, limit)
    if service.current_live_source() == "live":
        chart = service.get_chart_window(
            symbol,
            timeframe=timeframe,
            limit=effective_limit,
            include_forming=False,
            fill=False,
        )
    else:
        chart = read_chart_window(
            symbol=symbol,
            timeframe=timeframe,
            limit=effective_limit,
            end_time=None,
            response_source="cached",
            store=service._market_data_store,
            binance_client=service._binance_client,
            refresh_newest=False,
            status_message=status_message_for_source(
                "cached", localized_refresh_reason(service._last_refresh_error)
            ),
            on_fetch_error=service._record_fetch_error,
            include_forming=False,
            local_only=True,
        )
    if chart.data_source not in {"live", "cached"} or not chart.points:
        raise ValueError("market_unavailable")
    usable = [
        point
        for point in chart.points
        if ohlc_is_usable((point.open, point.high, point.low, point.close))
    ]
    if not usable:
        raise ValueError("market_unavailable")
    effective_source = chart.data_source
    store = service._market_data_store
    now_fn = getattr(store, "now", None) if store is not None else None
    if effective_source == "live" and callable(now_fn) and timeframe in TIMEFRAME_MS:
        expected_closed_ms = last_closed_epoch(int(now_fn()), timeframe)
        last_bar_ms = int(usable[-1].ts.timestamp() * 1000)
        if last_bar_ms < expected_closed_ms:
            effective_source = "cached"
    return FactSnapshot(
        snapshot=MarketAnalysisSnapshot(
            symbol=symbol,
            timeframe=chart.timeframe,
            candles=snapshot_candles(usable),
        ),
        data_source=effective_source,
        refreshed_at=chart.refreshed_at,
    )
