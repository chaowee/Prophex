"""窗口覆盖的读数：实际 K 线派生缺口、理由、完整性。

台账是缓存，数据是事实。本模块只做"这一屏/这个窗口实际缺什么、为什么缺、还算不算欠账"；
它不碰连接池、不写库，只通过显式回调读台账与本屏行。`MarketDataStore` 把它的方法暴露给
API/分析层。

窗口右端必须收在已收盘那一格（`closed_boundary`）：正在形成的那根不算缺口。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime

from prophex_gateway.models.market_store import CoverageRecord, ShortfallReport, WindowGap
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.market_store.coverage import (
    TIMEFRAME_MS,
    auto_fill_horizon,
    build_shortfall,
    closed_boundary,
    last_closed_epoch,
    window_gaps,
)
from prophex_gateway.services.market_store.observed_coverage import (
    observed_window_gaps,
    shortfall_from_gaps,
    upstream_empty_bar_count,
)
from prophex_gateway.services.market_store.store_support import window_bounds
from prophex_gateway.services.market_store.time_utils import (
    datetime_to_epoch_ms,
    iso_to_epoch_ms,
)


class WindowCoverageReader:
    """按实际 K 线派生一个窗口的缺口与短fall；台账只提供上游边界/已核实空段。"""

    def __init__(
        self,
        *,
        coverage: Callable[[str, str], CoverageRecord | None],
        read_window: Callable[[str, str, int, int], list[dict[str, object]]],
        now: Callable[[], int],
        auto_fill_limit: int,
        log_service: LogService | None,
    ) -> None:
        self._coverage = coverage
        self._read_window = read_window
        self._now = now
        self._auto_fill_limit = auto_fill_limit
        self._log_service = log_service

    def observed_gaps_for_span(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        *,
        record: CoverageRecord | None,
        bar_opens: Sequence[int],
        now_ms: int,
        apply_auto_fill_limit: bool,
    ) -> list[WindowGap]:
        """用实际 K 线派生一段窗口的缺口；台账只提供边界/空段事实，不提供"缺哪几段"。"""
        horizon = (
            auto_fill_horizon(now_ms, timeframe, auto_fill_limit=self._auto_fill_limit)
            if apply_auto_fill_limit
            else None
        )
        return observed_window_gaps(
            bar_opens,
            start_epoch=start_epoch,
            end_epoch=end_epoch,
            timeframe=timeframe,
            earliest_known_epoch=record.earliest_known_epoch if record is not None else None,
            empty_spans=record.empty_spans if record is not None else (),
            auto_fill_horizon=horizon,
        )

    def window_gaps(
        self,
        symbol: str,
        timeframe: str,
        limit: int,
        end_time: datetime | None = None,
        *,
        bar_opens: Sequence[int] | None = None,
        apply_auto_fill_limit: bool = True,
    ) -> list[WindowGap]:
        """这一刻这个窗口里**实际**缺的那几段、每段为什么缺——交出去的完整性声明就是它。"""
        now_ms = self._now()
        start_epoch, end_epoch = window_bounds(limit, timeframe, end_time, lambda: now_ms)
        closed_end = min(
            closed_boundary(timeframe, end_epoch, ends_now=end_time is None),
            last_closed_epoch(now_ms, timeframe),
        )
        record = self._coverage(symbol, timeframe)
        if bar_opens is None:
            rows = self._read_window(symbol, timeframe, start_epoch, end_epoch)
            bar_opens = [iso_to_epoch_ms(str(row["ts"])) for row in rows]
        gaps = self.observed_gaps_for_span(
            symbol,
            timeframe,
            start_epoch,
            closed_end,
            record=record,
            bar_opens=bar_opens,
            now_ms=now_ms,
            apply_auto_fill_limit=apply_auto_fill_limit,
        )
        if self._log_service is not None:
            ledger_gaps = window_gaps(
                record,
                start_epoch=start_epoch,
                end_epoch=closed_end,
                timeframe=timeframe,
                auto_fill_horizon=(
                    auto_fill_horizon(now_ms, timeframe, auto_fill_limit=self._auto_fill_limit)
                    if apply_auto_fill_limit
                    else None
                ),
            )
            observed_key = [(gap.start, gap.end, gap.reason) for gap in gaps]
            ledger_key = [(gap.start, gap.end, gap.reason) for gap in ledger_gaps]
            if observed_key != ledger_key:
                self._log_service.warning(
                    "gateway.market_store",
                    f"Coverage ledger drift timeframe={timeframe}"
                    f" ledger_updated_at={record.updated_at if record is not None else 'none'}"
                    f" observed={observed_key} ledger={ledger_key}",
                    symbol=symbol,
                )
        return gaps

    def window_gaps_for_span(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[WindowGap]:
        """指定闭区间内的实测缺口（分析重判/补数用，不受图表 auto-fill 上限约束）。"""
        rows = self._read_window(symbol, timeframe, start_epoch, end_epoch)
        return self.observed_gaps_for_span(
            symbol,
            timeframe,
            start_epoch,
            end_epoch,
            record=self._coverage(symbol, timeframe),
            bar_opens=[iso_to_epoch_ms(str(row["ts"])) for row in rows],
            now_ms=self._now(),
            apply_auto_fill_limit=False,
        )

    def coverage_shortfall(
        self, symbol: str, timeframe: str, limit: int, end_time: datetime | None = None
    ) -> ShortfallReport:
        """判断 `get_window(limit)` 那个窗口**实际**够不够完整——取数前的判据。"""
        interval_ms = TIMEFRAME_MS[timeframe]
        now_ms = self._now()
        end_epoch = now_ms if end_time is None else datetime_to_epoch_ms(end_time)
        aligned_end = closed_boundary(timeframe, end_epoch, ends_now=end_time is None)
        start_epoch = aligned_end - (limit - 1) * interval_ms
        gaps = self.window_gaps_for_span(symbol, timeframe, start_epoch, aligned_end)
        return shortfall_from_gaps(
            gaps,
            interval_ms=interval_ms,
            requested_bars=limit,
            window_start=start_epoch,
            window_end=aligned_end,
        )

    def shortfall_for_record(
        self,
        record: CoverageRecord | None,
        timeframe: str,
        limit: int,
        end_time: datetime | None = None,
    ) -> ShortfallReport:
        """基于台账缓存算窗口短fall（设置页视图，零额外查库）。"""
        interval_ms = TIMEFRAME_MS[timeframe]
        end_epoch = self._now() if end_time is None else datetime_to_epoch_ms(end_time)
        aligned_end = closed_boundary(timeframe, end_epoch, ends_now=end_time is None)
        start_epoch = aligned_end - (limit - 1) * interval_ms
        report = build_shortfall(
            record,
            start_epoch,
            aligned_end,
            interval_ms,
            limit,
            earliest_known_epoch=None if record is None else record.earliest_known_epoch,
        )
        if record is not None:
            empty_start = start_epoch
            if record.earliest_known_epoch is not None:
                empty_start = max(empty_start, record.earliest_known_epoch)
            empty_bars = upstream_empty_bar_count(
                record.empty_spans, empty_start, aligned_end, interval_ms
            )
            if empty_bars > 0:
                report = replace(
                    report,
                    unreachable_bars=min(report.missing_bars, report.unreachable_bars + empty_bars),
                    upstream_empty_bars=empty_bars,
                )
        return report
