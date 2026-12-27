"""行情库清理闸门使用的在途写入标的汇总。"""

from __future__ import annotations

from typing import Protocol


class _DownloadInFlightReader(Protocol):
    def in_flight_symbols(self) -> dict[str, str]: ...


class _DailyHistoryInFlightReader(Protocol):
    def active_daily_history_symbols(self) -> dict[str, str]: ...


def collect_in_flight_symbols(
    market_download: _DownloadInFlightReader,
    sync_jobs: _DailyHistoryInFlightReader,
) -> dict[str, str]:
    active = dict(market_download.in_flight_symbols())
    active.update(sync_jobs.active_daily_history_symbols())
    return active
