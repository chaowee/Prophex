"""Binance Vision 月度归档预取与显式下载联调离线测试（100% 离线，固定时钟）。"""

from __future__ import annotations

import io
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from prophex_gateway.models.market import MarketSymbolListItem
from prophex_gateway.models.market_data import MarketDataDepth
from prophex_gateway.services.market.binance_vision_archive import (
    BinanceVisionArchiveClient,
    parse_vision_kline_zip,
)
from prophex_gateway.services.market.market_download_service import MarketDownloadService
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS
from prophex_gateway.services.market_store.store import MarketDataStore

_HOUR_MS = TIMEFRAME_MS["1h"]


def _zip_csv(filename: str, text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(filename, text.encode("utf-8"))
    return buf.getvalue()


def _month_1h_zip(
    symbol: str,
    year: int,
    month: int,
    *,
    with_header: bool = False,
    first_hour_offset: int = 0,
    microseconds: bool = False,
) -> bytes:
    start_ms = int(datetime(year, month, 1, tzinfo=UTC).timestamp() * 1000)
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    end_ms = int(datetime(next_year, next_month, 1, tzinfo=UTC).timestamp() * 1000)
    lines: list[str] = []
    if with_header:
        lines.append(
            "open_time,open,high,low,close,volume,close_time,quote_volume,"
            "count,taker_buy_volume,taker_buy_quote_volume,ignore"
        )
    ts = start_ms + first_hour_offset * _HOUR_MS
    while ts < end_ms:
        close_ts = ts + _HOUR_MS - 1
        open_out = ts * 1000 if microseconds else ts
        close_out = close_ts * 1000 if microseconds else close_ts
        lines.append(f"{open_out},100.0,105.0,95.0,102.0,50.0,{close_out},5100.0,42,28.0,2856.0,0")
        ts += _HOUR_MS
    return _zip_csv(f"{symbol}-1h-{year:04d}-{month:02d}.csv", "\n".join(lines) + "\n")


class _StaticKlinesProvider:
    def __init__(self, *, earliest_ms: int, now_ms: int) -> None:
        self.earliest_ms = earliest_ms
        self.now_ms = now_ms
        self.calls: list[tuple[str, str, int, int | None, int | None]] = []

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        interval_ms = TIMEFRAME_MS[interval]
        start_ms = int(start_time.timestamp() * 1000) if start_time is not None else None
        end_ms = int(end_time.timestamp() * 1000) if end_time is not None else None
        self.calls.append((symbol, interval, limit, start_ms, end_ms))
        last_closed = ((self.now_ms // interval_ms) - 1) * interval_ms
        hi = min(end_ms if end_ms is not None else last_closed, last_closed)
        lo = max(start_ms if start_ms is not None else self.earliest_ms, self.earliest_ms)
        if lo > hi:
            return []
        if start_ms is None and end_ms is not None:
            first = max(self.earliest_ms, hi - (limit - 1) * interval_ms)
        else:
            first = lo
        rows: list[dict[str, object]] = []
        cursor = first
        while cursor <= hi and len(rows) < limit:
            rows.append(
                {
                    "ts": datetime.fromtimestamp(cursor / 1000, tz=UTC).isoformat(),
                    "open": "100.0",
                    "high": "105.0",
                    "low": "95.0",
                    "close": "102.0",
                    "volume": "50.0",
                    "quote_volume": "5100.0",
                    "trade_count": 42,
                    "taker_buy_base_volume": "28.0",
                    "taker_buy_quote_volume": "2856.0",
                }
            )
            cursor += interval_ms
        return rows


class _WatchlistStub:
    def __init__(self, symbols: list[str]) -> None:
        self._symbols = symbols

    def list_items(self) -> list[MarketSymbolListItem]:
        return []

    def list_symbols(self) -> list[str]:
        return list(self._symbols)


def test_parse_vision_kline_zip_handles_header_microseconds_and_filters_unclosed() -> None:
    t0 = int(datetime(2026, 2, 1, 0, 0, tzinfo=UTC).timestamp() * 1000)
    t1 = t0 + _HOUR_MS
    off_grid = t0 + 1000
    unclosed = t0 + 2 * _HOUR_MS
    now_ms = unclosed + 5 * 60 * 1000
    csv_body = "\n".join(
        [
            "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,taker_buy_quote_volume,ignore",
            f"{t0 * 1000},10,12,9,11,100,{(t0 + _HOUR_MS - 1) * 1000},1100,15,60,660,0",
            f"{off_grid},10,12,9,11,100,{off_grid + _HOUR_MS - 1},1100,15,60,660,0",
            f"{t1},11,13,10,12,200,{t1 + _HOUR_MS - 1},2400,25,120,1440,0",
            f"{unclosed},12,14,11,13,300,{unclosed + _HOUR_MS - 1},3900,30,150,1950,0",
        ]
    )
    raw = _zip_csv("BTCUSDT-1h-2026-02.csv", csv_body)
    rows = parse_vision_kline_zip(
        raw,
        timeframe="1h",
        start_epoch=t0,
        end_epoch=unclosed,
        now_ms=now_ms,
    )
    assert len(rows) == 2
    assert rows[0]["ts"] == datetime.fromtimestamp(t0 / 1000, tz=UTC).isoformat()
    assert rows[0]["trade_count"] == 15
    assert rows[0]["taker_buy_base_volume"] == "60"
    assert rows[0]["taker_buy_quote_volume"] == "660"
    assert rows[1]["ts"] == datetime.fromtimestamp(t1 / 1000, tz=UTC).isoformat()

    with pytest.raises(zipfile.BadZipFile):
        parse_vision_kline_zip(
            b"not-a-zip", timeframe="1h", start_epoch=t0, end_epoch=t1, now_ms=now_ms
        )


def test_archive_client_skips_high_timeframes_and_small_gaps(tmp_path: Path) -> None:
    now_ms = int(datetime(2026, 4, 5, 12, 0, tzinfo=UTC).timestamp() * 1000)
    provider = _StaticKlinesProvider(
        earliest_ms=int(datetime(2025, 1, 1, tzinfo=UTC).timestamp() * 1000),
        now_ms=now_ms,
    )
    store = MarketDataStore(
        tmp_path / "md", provider, max_pages_per_request=2, auto_fill_limit=1000
    )
    store.now = lambda: now_ms
    urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        urls.append(str(request.url))
        return httpx.Response(200, content=b"")

    archive = BinanceVisionArchiveClient(
        store,
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
        now_ms=lambda: now_ms,
    )
    try:
        start_1y = int(datetime(2025, 4, 1, tzinfo=UTC).timestamp() * 1000)
        assert archive.prefetch_range("BTCUSDT", "4h", start_1y, now_ms) == 0
        assert archive.prefetch_range("BTCUSDT", "1d", start_1y, now_ms) == 0
        # 1h 仅缺 500 根（<= 单页 1000 根上限）时不走月度归档
        assert archive.prefetch_range("BTCUSDT", "1h", now_ms - 500 * _HOUR_MS, now_ms) == 0
        assert urls == []
    finally:
        archive.shutdown()
        store.close()


def test_archive_client_walks_newest_to_oldest_handles_grace_404_and_stops_at_listing(
    tmp_path: Path,
) -> None:
    now_ms = int(datetime(2026, 4, 1, 6, 0, tzinfo=UTC).timestamp() * 1000)
    feb_zip = _month_1h_zip("BTCUSDT", 2026, 2, with_header=True)
    jan_zip = _month_1h_zip("BTCUSDT", 2026, 1, with_header=False)
    provider = _StaticKlinesProvider(
        earliest_ms=int(datetime(2026, 1, 1, tzinfo=UTC).timestamp() * 1000),
        now_ms=now_ms,
    )
    store = MarketDataStore(
        tmp_path / "md", provider, max_pages_per_request=2, auto_fill_limit=1000
    )
    store.now = lambda: now_ms
    requested_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        if request.url.path.endswith("2026-03.zip"):
            return httpx.Response(404)
        if request.url.path.endswith("2026-02.zip"):
            return httpx.Response(200, content=feb_zip)
        if request.url.path.endswith("2026-01.zip"):
            return httpx.Response(200, content=jan_zip)
        return httpx.Response(404)

    archive = BinanceVisionArchiveClient(
        store,
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
        now_ms=lambda: now_ms,
    )
    try:
        written = archive.prefetch_range("BTCUSDT", "1h", 0, now_ms)
        # 2026-02 (28*24=672) + 2026-01 (31*24=744) = 1416 根
        assert written == 672 + 744
        # 必须从新到旧请求：上月 2026-03 宽限跳过 → 02 → 01 → 2025-12 404 后立即早停（不再请求更早年份）
        assert [p.rsplit("-", 2)[-2] + "-" + p.rsplit("-", 1)[-1] for p in requested_paths] == [
            "2026-03.zip",
            "2026-02.zip",
            "2026-01.zip",
            "2025-12.zip",
        ]
    finally:
        archive.shutdown()
        store.close()


def test_archive_client_respects_should_stop_and_gracefully_aborts_on_error(
    tmp_path: Path,
) -> None:
    now_ms = int(datetime(2026, 4, 10, 6, 0, tzinfo=UTC).timestamp() * 1000)
    mar_zip = _month_1h_zip("BTCUSDT", 2026, 3)
    provider = _StaticKlinesProvider(
        earliest_ms=int(datetime(2025, 1, 1, tzinfo=UTC).timestamp() * 1000),
        now_ms=now_ms,
    )
    store = MarketDataStore(
        tmp_path / "md", provider, max_pages_per_request=2, auto_fill_limit=1000
    )
    store.now = lambda: now_ms
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(200, content=mar_zip)
        return httpx.Response(503)

    archive = BinanceVisionArchiveClient(
        store,
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
        now_ms=lambda: now_ms,
    )
    try:
        # 遇 503 时保留已写入月份并温和收工，不抛出异常
        written = archive.prefetch_range("BTCUSDT", "1h", 0, now_ms)
        assert written == 31 * 24
        assert calls == 2

        # 取消旗标生效时零请求返回
        calls = 0
        assert archive.prefetch_range("BTCUSDT", "1h", 0, now_ms, should_stop=lambda: True) == 0
        assert calls == 0
    finally:
        archive.shutdown()
        store.close()


def test_download_service_uses_archive_prefetch_and_converges_cold_all_download(
    tmp_path: Path,
) -> None:
    now_ms = int(datetime(2026, 4, 3, 12, 0, tzinfo=UTC).timestamp() * 1000)
    earliest_ms = int(datetime(2026, 1, 1, 0, 0, tzinfo=UTC).timestamp() * 1000)
    zips = {
        "2026-03.zip": _month_1h_zip("BTCUSDT", 2026, 3, with_header=True),
        "2026-02.zip": _month_1h_zip("BTCUSDT", 2026, 2),
        "2026-01.zip": _month_1h_zip("BTCUSDT", 2026, 1),
    }
    provider = _StaticKlinesProvider(earliest_ms=earliest_ms, now_ms=now_ms)
    store = MarketDataStore(
        tmp_path / "md", provider, max_pages_per_request=2, auto_fill_limit=1000
    )
    store.now = lambda: now_ms

    def handler(request: httpx.Request) -> httpx.Response:
        for suffix, payload in zips.items():
            if request.url.path.endswith(suffix):
                return httpx.Response(200, content=payload)
        return httpx.Response(404)

    archive = BinanceVisionArchiveClient(
        store,
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
        now_ms=lambda: now_ms,
    )
    svc = MarketDownloadService(
        store,
        _WatchlistStub(["BTCUSDT"]),
        market_source_state=lambda: "live",
        archive_prefetcher=archive,
        pace_seconds=0.0,
        now=lambda: now_ms,
    )
    try:
        job = svc.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(preset="all"))
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            snap = svc.job_progress(job.job_id)
            if snap.status in {"done", "failed", "cancelled"}:
                break
            time.sleep(0.02)
        final = svc.job_progress(job.job_id)
        assert final.status == "done"
        entry = final.entries[0]
        assert entry.status == "done"
        assert entry.missing_bars == 0
        assert entry.start_epoch == earliest_ms
        # 归档承接了 1-3 月（2160 根），REST 仅需 1 次起点探测 + 1 次 4 月尾部补齐（远少于纯 REST 的 3+ 页）
        assert len(provider.calls) <= 2
    finally:
        svc.shutdown()
        archive.shutdown()
        store.close()
