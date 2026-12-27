"""按缺口分页取数、落库与最新一根重取。"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.models.market_store import CoverageRecord
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.coverage import downloadable_ranges, last_closed_epoch
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.time_utils import iso_to_epoch_ms
from prophex_gateway.services.market_store.coverage_facts import CoverageFacts
from prophex_gateway.services.market_store.fetch import MAX_PAGE_SIZE, fill_gaps
from prophex_gateway.services.market_store.store_support import (
    KlinesProvider,
    UpstreamPageCounter,
)

__all__ = ["StoreGapFetcher"]

WriteRange = Callable[[str, str, int, int, Sequence[Mapping[str, object]]], None]
ReadWindow = Callable[[str, str, int, int], list[dict[str, object]]]
CoverageLookup = Callable[[str, str], CoverageRecord | None]


class StoreGapFetcher:
    """把缺口计划接到上游分页与 `write_range`，并维护上游边界/空段事实。"""

    def __init__(
        self,
        *,
        coverage_facts: CoverageFacts,
        klines_provider: KlinesProvider,
        write_range: WriteRange,
        read_window: ReadWindow,
        coverage: CoverageLookup,
        now_ms: Callable[[], int],
        page_counter: UpstreamPageCounter,
        log_service: LogService | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._coverage_facts = coverage_facts
        self._klines_provider = klines_provider
        self._write_range = write_range
        self._read_window = read_window
        self._coverage = coverage
        self._now_ms = now_ms
        self._page_counter = page_counter
        self._log_service = log_service
        self._clock = clock

    def fill_gaps(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        max_pages: int | None,
        should_stop: Callable[[], bool] | None = None,
        gaps: Sequence[tuple[int, int]] | None = None,
        on_page: Callable[[int], None] | None = None,
    ) -> bool:
        """按给定缺口取数落库；返回**这次是否真的取到了数据**。

        循环本身在 `fetch.fill_gaps`；这里只接三件事：本次可补区间（显式传入，或从台账缓存
        取"还能去要"的段）、"取一页 + 落库"（`write_range` 是落库唯一入口）、以及短页确认出的
        上游边界与空段事实。空段只记录 `upstream_empty`，绝不销本地洞。

        `should_stop` 原样转交（只在页与页之间被问）；停止时台账仍自洽的理由在 `fill_gaps`。
        """

        def fetch_and_store(
            cursor: int, limit: int, page_start: int | None = None
        ) -> list[dict[str, object]]:
            fetched = self._fetch_klines(symbol, timeframe, cursor, limit, start_epoch=page_start)
            if fetched:
                self._write_range(
                    symbol,
                    timeframe,
                    iso_to_epoch_ms(str(fetched[0]["ts"])),
                    iso_to_epoch_ms(str(fetched[-1]["ts"])),
                    fetched,
                )
            return fetched

        def report_upstream_end(oldest_epoch: int) -> None:
            """经复核确认的上游起点落库（`record_earliest_known` 保证首次或更早才写）。"""
            self._coverage_facts.record_earliest_known(
                symbol, timeframe, oldest_epoch, self._clock.now_iso()
            )

        def report_upstream_empty(empty_start: int, empty_end: int) -> None:
            """上游已核实为空的一段：只记事实，不销本地洞；近期尾窗不记（可能是迟到/断流）。"""
            interval_ms = TIMEFRAME_MS[timeframe]
            if empty_end >= last_closed_epoch(self._now_ms(), timeframe) - interval_ms:
                return
            recorded = self._coverage_facts.record_upstream_empty(
                symbol, timeframe, empty_start, empty_end
            )
            if recorded and self._log_service is not None:
                self._log_service.info(
                    "gateway.market_store",
                    f"Upstream empty span recorded start={empty_start} end={empty_end}",
                    symbol=symbol,
                )

        if gaps is None:
            gaps = downloadable_ranges(
                self._coverage(symbol, timeframe), start_epoch, end_epoch, timeframe
            )
        resolved_gaps = list(gaps)
        return fill_gaps(
            symbol=symbol,
            timeframe=timeframe,
            start_epoch=start_epoch,
            end_epoch=end_epoch,
            max_pages=max_pages,
            read_gaps=lambda: resolved_gaps,
            fetch_and_store=fetch_and_store,
            report_upstream_end=report_upstream_end,
            report_upstream_empty=report_upstream_empty,
            should_stop=should_stop,
            on_page=on_page,
        )

    def refresh_newest(self, symbol: str, timeframe: str, fill_end: int) -> None:
        """强制重取最新一段（WS 断连时库里最新那根可能已经过时）。"""
        interval_ms = TIMEFRAME_MS[timeframe]
        rows = self._read_window(symbol, timeframe, fill_end - interval_ms, fill_end)
        oldest = iso_to_epoch_ms(str(rows[0]["ts"])) if rows else fill_end
        needed = min((fill_end - oldest) // interval_ms + 1, MAX_PAGE_SIZE)
        fetched = self._fetch_klines(symbol, timeframe, fill_end, max(1, needed))
        if not fetched:
            return
        self._write_range(
            symbol,
            timeframe,
            iso_to_epoch_ms(str(fetched[0]["ts"])),
            iso_to_epoch_ms(str(fetched[-1]["ts"])),
            fetched,
        )

    def _fetch_klines(
        self,
        symbol: str,
        timeframe: str,
        end_epoch: int,
        limit: int,
        *,
        start_epoch: int | None = None,
    ) -> list[dict[str, object]]:
        end_dt = datetime.fromtimestamp(end_epoch / 1000, tz=UTC)
        start_dt = (
            datetime.fromtimestamp(start_epoch / 1000, tz=UTC) if start_epoch is not None else None
        )
        # 计数在 try 之前：失败的那一次也真的打上去了，"这次请求去上游了吗"要算它。
        self._page_counter.count += 1
        try:
            if start_dt is not None:
                return self._klines_provider.get_klines(
                    symbol,
                    interval=timeframe,
                    limit=limit,
                    start_time=start_dt,
                    end_time=end_dt,
                )
            return self._klines_provider.get_klines(
                symbol, interval=timeframe, limit=limit, end_time=end_dt
            )
        except Exception as exc:
            if self._log_service is not None:
                message = f"fetch failed timeframe={timeframe} limit={limit}: {exc}"
                log = self._log_service.debug if limit <= 2 else self._log_service.warning
                log("gateway.market_store", message, symbol=symbol)
            raise
