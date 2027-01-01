"""Binance Vision 静态月度归档预取器：加速高频长历史下载且零 REST 权重。

仅面向 `15m / 30m / 1h` 且缺口超过单页上限（> 1,000 根）的显式历史下载；按已完成 UTC
整月从新到旧拉取 `data.binance.vision` USDⓈ-M 永续 K 线 ZIP（12 列含主动买量与成交笔数），
逐月经 `write_range` 落库记账。任何归档缺失或网络错误均温和收工，由后续 `ensure_range`
经 `fapi` REST 无缝补齐剩余缺口与当月尾部。
"""

from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Final

import httpx

from prophex_gateway.contracts.generated import TIMEFRAME_MS
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.coverage import (
    count_bars,
    downloadable_ranges,
    grid_floor,
    last_closed_epoch,
)
from prophex_gateway.services.infra.http_client_pool import HttpClientPool, build_pooled_client
from prophex_gateway.services.infra.http_security import HttpSecurityError, read_bounded_bytes
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import ArchivePrefetchStoreBackend
from prophex_gateway.services.infra.proxy import ProxyRuntime
from prophex_gateway.services.infra.upstream_errors import classify_httpx_transport_error
from prophex_gateway.services.market_store.fetch import MAX_PAGE_SIZE

DEFAULT_ARCHIVE_BASE_URL: Final[str] = "https://data.binance.vision"
ARCHIVE_ELIGIBLE_TIMEFRAMES: Final[frozenset[str]] = frozenset({"15m", "30m", "1h"})
# Binance USDⓈ-M 永续合约公开归档最早起点（2019-09 UTC）。
_USDTM_LAUNCH_YM: Final[tuple[int, int]] = (2019, 9)
_MAX_ZIP_BYTES: Final[int] = 32 * 1024 * 1024
_MAX_CSV_BYTES: Final[int] = 64 * 1024 * 1024
_CONNECT_TIMEOUT: Final[float] = 10.0
_READ_TIMEOUT: Final[float] = 20.0
_LOG_CATEGORY: Final[str] = "gateway.market_archive"


def _prev_ym(year: int, month: int) -> tuple[int, int]:
    return (year - 1, 12) if month == 1 else (year, month - 1)


def _month_bounds_ms(year: int, month: int) -> tuple[int, int]:
    start = int(datetime(year, month, 1, tzinfo=UTC).timestamp() * 1000)
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    end_inclusive = int(datetime(next_year, next_month, 1, tzinfo=UTC).timestamp() * 1000) - 1
    return start, end_inclusive


def _normalize_epoch_ms(raw_digits: str) -> int:
    val = int(raw_digits)
    # 兼容未来微秒级时间戳（16 位）与标准毫秒时间戳（13 位）。
    return val // 1000 if val >= 10**14 else val


def candidate_archive_months_desc(
    gaps: Sequence[tuple[int, int]],
    *,
    now_ms: int,
) -> list[tuple[int, int]]:
    """计算与待补缺口重叠的已完成 UTC 整月列表（从新到旧，不早于 2019-09）。"""
    if not gaps:
        return []
    min_gap_start = min(start for start, _end in gaps)
    now_dt = datetime.fromtimestamp(now_ms / 1000, tz=UTC)
    ym = _prev_ym(now_dt.year, now_dt.month)
    months: list[tuple[int, int]] = []
    while ym >= _USDTM_LAUNCH_YM:
        month_start, month_end = _month_bounds_ms(ym[0], ym[1])
        if month_end < min_gap_start:
            break
        if any(gap_start <= month_end and gap_end >= month_start for gap_start, gap_end in gaps):
            months.append(ym)
        ym = _prev_ym(ym[0], ym[1])
    return months


def parse_vision_kline_zip(
    raw_zip: bytes,
    *,
    timeframe: str,
    start_epoch: int,
    end_epoch: int,
    now_ms: int,
) -> list[dict[str, object]]:
    """解析 Binance Vision 月度 K 线 ZIP；自动跳过表头，过滤窗口外/未收盘/失格行。"""
    if len(raw_zip) > _MAX_ZIP_BYTES:
        raise ValueError("archive_zip_too_large")
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as zf:
        csv_info = next(
            (info for info in zf.infolist() if info.filename.lower().endswith(".csv")),
            None,
        )
        if csv_info is None:
            raise ValueError("archive_csv_missing")
        if csv_info.file_size > _MAX_CSV_BYTES:
            raise ValueError("archive_csv_too_large")
        with zf.open(csv_info, "r") as handle:
            raw_csv = handle.read(_MAX_CSV_BYTES + 1)
    if len(raw_csv) > _MAX_CSV_BYTES:
        raise ValueError("archive_csv_too_large")

    text = raw_csv.decode("utf-8", errors="replace")
    by_ts: dict[int, dict[str, object]] = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 6:
            continue
        raw_open = row[0].strip()
        if not raw_open.isdigit():
            continue
        ts_ms = _normalize_epoch_ms(raw_open)
        if ts_ms < start_epoch or ts_ms > end_epoch:
            continue
        if grid_floor(ts_ms, timeframe) != ts_ms:
            continue
        if len(row) > 6:
            raw_close_ts = row[6].strip()
            if raw_close_ts.isdigit() and _normalize_epoch_ms(raw_close_ts) > now_ms:
                continue
        raw_trades = row[8].strip() if len(row) > 8 else ""
        trade_count: int | None = int(raw_trades) if raw_trades.isdigit() else None
        quote_vol = row[7].strip() if len(row) > 7 else ""
        taker_base = row[9].strip() if len(row) > 9 else ""
        taker_quote = row[10].strip() if len(row) > 10 else ""
        by_ts[ts_ms] = {
            "ts": datetime.fromtimestamp(ts_ms / 1000, tz=UTC).isoformat(),
            "open": row[1].strip(),
            "high": row[2].strip(),
            "low": row[3].strip(),
            "close": row[4].strip(),
            "volume": row[5].strip(),
            "quote_volume": quote_vol or None,
            "trade_count": trade_count,
            "taker_buy_base_volume": taker_base or None,
            "taker_buy_quote_volume": taker_quote or None,
        }
    return [by_ts[ts] for ts in sorted(by_ts)]


class BinanceVisionArchiveClient:
    """`data.binance.vision` 月度 K 线归档预取客户端（共用 ProxyRuntime 代际池）。"""

    def __init__(
        self,
        store: ArchivePrefetchStoreBackend,
        *,
        base_url: str = DEFAULT_ARCHIVE_BASE_URL,
        proxy_runtime: ProxyRuntime | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
        log_service: LogService | None = None,
        now_ms: Callable[[], int] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._store = store
        self._base_url = base_url.rstrip("/")
        self._proxy_runtime = proxy_runtime or ProxyRuntime()
        self._client_factory = client_factory
        self._log_service = log_service
        self._now_ms = now_ms or clock.now_ms
        self._pool = HttpClientPool(
            lambda: build_pooled_client(
                client_factory=self._client_factory,
                proxy_runtime=self._proxy_runtime,
                timeout=httpx.Timeout(_CONNECT_TIMEOUT, read=_READ_TIMEOUT),
                target_url=self._base_url,
            ),
            generation=lambda: self._proxy_runtime.generation,
        )

    def shutdown(self) -> None:
        self._pool.close()

    def prefetch_range(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        *,
        should_stop: Callable[[], bool] | None = None,
    ) -> int:
        """按月倒序预取已完成月份归档并落库，返回本次写入根数；异常温和收工交由 REST 兜底。"""
        if timeframe not in ARCHIVE_ELIGIBLE_TIMEFRAMES or end_epoch < start_epoch:
            return 0
        now_ms = self._now_ms()
        effective_end = min(end_epoch, last_closed_epoch(now_ms, timeframe))
        if effective_end < start_epoch:
            return 0
        record = self._store.coverage(symbol, timeframe)
        gaps = downloadable_ranges(record, start_epoch, effective_end, timeframe)
        if count_bars(gaps, TIMEFRAME_MS[timeframe]) <= MAX_PAGE_SIZE:
            return 0
        months = candidate_archive_months_desc(gaps, now_ms=now_ms)
        if not months:
            return 0

        now_dt = datetime.fromtimestamp(now_ms / 1000, tz=UTC)
        grace_ym = _prev_ym(now_dt.year, now_dt.month)
        seen_data = False
        written_bars = 0

        for year, month in months:
            if should_stop is not None and should_stop():
                break
            url = (
                f"{self._base_url}/data/futures/um/monthly/klines/"
                f"{symbol}/{timeframe}/{symbol}-{timeframe}-{year:04d}-{month:02d}.zip"
            )
            raw_zip: bytes | None = None
            status_code: int | None = None
            try:
                with self._pool.lease_for_url(
                    self._proxy_runtime,
                    url,
                    force_pool=self._client_factory is not None,
                    timeout=httpx.Timeout(_CONNECT_TIMEOUT, read=_READ_TIMEOUT),
                ) as (client, _is_direct):
                    with client.stream("GET", url) as response:
                        status_code = response.status_code
                        if response.is_success:
                            raw_zip = read_bounded_bytes(
                                response, max_bytes=_MAX_ZIP_BYTES, fail_on_overflow=True
                            )
            except HttpSecurityError as exc:
                self._warn(
                    symbol,
                    f"Archive fetch aborted ({timeframe} {year:04d}-{month:02d}): "
                    f"{exc.detail or exc.code}",
                )
                break
            except httpx.HTTPError as exc:
                _code, detail = classify_httpx_transport_error(exc)
                self._warn(
                    symbol,
                    f"Archive fetch aborted ({timeframe} {year:04d}-{month:02d}): {detail}",
                )
                break
            if status_code == 404:
                # 月初 1-2 日上月月报可能尚未发布，仅对紧邻上月宽限跳过一次；更早月份 404 说明未上线。
                if not seen_data and (year, month) == grace_ym:
                    continue
                break
            if raw_zip is None:
                self._warn(
                    symbol,
                    f"Archive fetch aborted ({timeframe} {year:04d}-{month:02d}): "
                    f"HTTP {status_code}",
                )
                break
            try:
                points = parse_vision_kline_zip(
                    raw_zip,
                    timeframe=timeframe,
                    start_epoch=start_epoch,
                    end_epoch=effective_end,
                    now_ms=now_ms,
                )
            except (zipfile.BadZipFile, ValueError, OSError) as exc:
                self._warn(
                    symbol,
                    f"Archive parse aborted ({timeframe} {year:04d}-{month:02d}): {exc}",
                )
                break
            if points:
                first_ms = int(datetime.fromisoformat(str(points[0]["ts"])).timestamp() * 1000)
                last_ms = int(datetime.fromisoformat(str(points[-1]["ts"])).timestamp() * 1000)
                self._store.write_range(symbol, timeframe, first_ms, last_ms, points)
                written_bars += len(points)
                seen_data = True

        if written_bars > 0 and self._log_service is not None:
            self._log_service.info(
                _LOG_CATEGORY,
                f"Archive prefetched {written_bars} bar(s) ({timeframe}) via Binance Vision",
                symbol=symbol,
            )
        return written_bars

    def _warn(self, symbol: str, message: str) -> None:
        if self._log_service is not None:
            self._log_service.warning(_LOG_CATEGORY, message, symbol=symbol)
