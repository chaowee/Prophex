"""设置页/下载面板的覆盖视图：把台账缓存翻成逐周期事实。

它是**缓存视图**：`missing_bars` 数本地缺失（已核实空段单列），`window_depth` 是分析窗口
口径；数据的事实口径在图表/分析读路径（`observed_coverage` + `WindowCoverageReader`）。
"""

from __future__ import annotations

from collections.abc import Callable

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.models.market_data import (
    MarketDataCoverage,
    MarketDataCoverageEntry,
    MarketDataWindowDepth,
)
from prophex_gateway.models.market_store import CoverageRecord
from prophex_gateway.services.infra.coverage import (
    count_bars,
    window_gaps,
)
from prophex_gateway.services.infra.protocols import MarketDataStoreBackend
from prophex_gateway.services.market.analysis_window import ANALYSIS_WINDOW_BARS
from prophex_gateway.services.market_store.observed_coverage import upstream_empty_bar_count


class MarketCoverageView:
    """一个自选交易对的逐周期覆盖与库文件占用。"""

    def __init__(
        self,
        store: MarketDataStoreBackend,
        *,
        last_closed: Callable[[str], int],
    ) -> None:
        self._store = store
        self._last_closed = last_closed

    def for_symbol(self, symbol: str) -> MarketDataCoverage:
        records_by_tf = self._store.all_coverage(symbol)
        entries = []
        for timeframe in TIMEFRAME_MS:
            record = records_by_tf.get(timeframe)
            entries.append(
                MarketDataCoverageEntry(
                    timeframe=timeframe,
                    covered_from=record.covered_from if record is not None else None,
                    covered_to=record.covered_to if record is not None else None,
                    missing_bars=self._missing_in_span(record, timeframe),
                    upstream_empty_bars=self._upstream_empty_in_span(record, timeframe),
                    # 上游起点原样透出（`None` = 尚未探测，与 `missing_bars` 的三态同一个约定）。
                    earliest_known_epoch=record.earliest_known_epoch
                    if record is not None
                    else None,
                    window_depth=self._window_depth(timeframe, record),
                )
            )
        return MarketDataCoverage(
            symbol=symbol,
            file_bytes=self._store.store_file_bytes(symbol),
            timeframes=entries,
        )

    def _window_depth(
        self, timeframe: str, record: CoverageRecord | None
    ) -> MarketDataWindowDepth | None:
        """分析窗口口径的那三个数：尚未下载过（`covered_from` 为空）的周期返回 `None`。"""
        if record is None or record.covered_from is None:
            return None
        judged = self._store.shortfall_for_record(record, timeframe, ANALYSIS_WINDOW_BARS)
        return MarketDataWindowDepth(
            requested_bars=judged.requested_bars,
            available_bars=judged.available_bars,
            unreachable_bars=judged.unreachable_bars,
            upstream_empty_bars=judged.upstream_empty_bars,
        )

    def _missing_in_span(self, record: CoverageRecord | None, timeframe: str) -> int | None:
        """已下过的那一段**之内**还缺几根；没有台账就是"无法判定"（`None`）。

        段外的历史不计入；已核实为空的那几根单列，不算还能下回来的缺口。
        """
        if record is None or record.covered_from is None or record.covered_to is None:
            return None
        gaps = window_gaps(
            record,
            start_epoch=record.covered_from,
            end_epoch=self._last_closed(timeframe),
            timeframe=timeframe,
            auto_fill_horizon=None,
        )
        return count_bars(
            [(gap.start, gap.end) for gap in gaps if gap.reason != "upstream_empty"],
            TIMEFRAME_MS[timeframe],
        )

    def _upstream_empty_in_span(self, record: CoverageRecord | None, timeframe: str) -> int | None:
        """已下过的那一段里"上游已核实为空"的根数；没有台账就是无法判定。"""
        if record is None or record.covered_from is None or record.covered_to is None:
            return None
        return upstream_empty_bar_count(
            record.empty_spans,
            record.covered_from,
            self._last_closed(timeframe),
            TIMEFRAME_MS[timeframe],
        )
