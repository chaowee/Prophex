"""行情管线、按标的 SQLite 库、实时流与限流预算边界硬化回归测试。"""

from __future__ import annotations

import queue
import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from _market_store_helpers import _kline, _window_ts
from market_download_helpers import _wait_for_terminal

from prophex_gateway.models.market_data import MarketDataDepth
from prophex_gateway.services.infra.protocols import SymbolStatusProvider
from prophex_gateway.services.market.binance_client import BinanceClient
from prophex_gateway.services.market.market_download_service import MarketDownloadService
from prophex_gateway.services.market.market_sentiment_collector import MarketSentimentCollector
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market.market_stream_service import MarketStreamService
from prophex_gateway.services.market.request_budget import (
    BACKGROUND_FUTURES_DATA_RESERVE,
    BinanceRequestBudget,
    FuturesDataWindowBudget,
    PacingPolicy,
    background_budget_pacing,
    current_pacing_policy,
)
from prophex_gateway.services.market.stream_health import (
    ILLIQUID_KLINE_SILENCE_CEILING_SECONDS,
    STREAM_SILENCE_THRESHOLD_SECONDS,
)
from prophex_gateway.services.market_store.coverage import grid_floor
from prophex_gateway.services.market_store.derivative_store import DerivativeDataStore
from prophex_gateway.services.market_store.storage_tables import MarketStoreDatabase
from prophex_gateway.services.market_store.store import TIMEFRAME_MS, MarketDataStore
from prophex_gateway.services.market_store.store_support import CorruptStoreError
from prophex_gateway.services.market_store.time_utils import (
    datetime_to_epoch_ms,
    epoch_ms_to_iso,
    iso_to_epoch_ms,
)

HOUR_MS = TIMEFRAME_MS["1h"]
FIVE_MIN_MS = 5 * 60_000
PERIOD_STEP_MS: dict[str, int] = {"5m": FIVE_MIN_MS, **TIMEFRAME_MS}
NOW_MS = iso_to_epoch_ms("2026-06-01T12:00:00+00:00")
LAST_CLOSED_MS = NOW_MS - HOUR_MS


def _period_floor(epoch_ms: int, period: str) -> int:
    if period in TIMEFRAME_MS:
        return grid_floor(epoch_ms, period)
    step = PERIOD_STEP_MS[period]
    return epoch_ms - (epoch_ms % step)


class _RightEdgeDroppingProvider:
    """模拟本机时钟略快导致每页最右端 1 根未收盘 K 线被裁掉的上游。"""

    def __init__(self, *, drop_first_page_right_edge: bool = True) -> None:
        self.calls: list[dict[str, object]] = []
        self._drop_first = drop_first_page_right_edge

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        self.calls.append(
            {
                "symbol": symbol,
                "interval": interval,
                "limit": limit,
                "start_time": start_time,
                "end_time": end_time,
            }
        )
        interval_ms = TIMEFRAME_MS[interval]
        assert end_time is not None
        end_ms = grid_floor(datetime_to_epoch_ms(end_time), interval)
        start_ms = (
            grid_floor(datetime_to_epoch_ms(start_time), interval)
            if start_time is not None
            else end_ms - (limit - 1) * interval_ms
        )
        rows = [_kline(ts) for ts in range(start_ms, end_ms + interval_ms, interval_ms)][:limit]
        if self._drop_first and len(self.calls) == 1 and len(rows) > 1:
            return rows[:-1]
        return rows


def test_right_edge_clock_drift_filter_does_not_abort_backfill_or_poison_earliest_known(
    tmp_path: Path,
) -> None:
    provider = _RightEdgeDroppingProvider()
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=4, auto_fill_limit=5_000)
    store.now = lambda: NOW_MS
    try:
        start_ms = LAST_CLOSED_MS - 1_499 * HOUR_MS
        filled = store.ensure_range("BTCUSDT", "1h", start_ms, LAST_CLOSED_MS, max_pages=None)
        assert filled is True
        assert len(provider.calls) == 2
        assert provider.calls[0]["start_time"] is not None
        record = store.coverage("BTCUSDT", "1h")
        assert record is not None
        assert record.earliest_known_epoch is None
        assert record.covered_from == start_ms
    finally:
        store.close()


class _HaltGapProvider:
    """模拟 `[halt_start, halt_end]` 交易所维护停盘无 K 线的上游。"""

    def __init__(self, *, halt_start: int, halt_end: int, earliest_ms: int) -> None:
        self.halt_start = halt_start
        self.halt_end = halt_end
        self.earliest_ms = earliest_ms
        self.calls: list[tuple[int | None, int | None, int]] = []

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        _ = symbol
        step = TIMEFRAME_MS[interval]
        s_ms = datetime_to_epoch_ms(start_time) if start_time is not None else None
        e_ms = datetime_to_epoch_ms(end_time) if end_time is not None else None
        self.calls.append((s_ms, e_ms, limit))
        if s_ms is not None and e_ms is None:
            return [_kline(self.earliest_ms)]
        assert e_ms is not None
        end_floor = grid_floor(e_ms, interval)
        if s_ms is not None:
            floor = max(self.earliest_ms, grid_floor(s_ms, interval))
            stamps = [
                ts
                for ts in range(floor, end_floor + step, step)
                if not (self.halt_start <= ts <= self.halt_end)
            ]
            return [_kline(ts) for ts in stamps[:limit]]
        stamps_desc: list[int] = []
        cursor = end_floor
        while cursor >= self.earliest_ms and len(stamps_desc) < limit:
            if not (self.halt_start <= cursor <= self.halt_end):
                stamps_desc.append(cursor)
            cursor -= step
        return [_kline(ts) for ts in reversed(stamps_desc)]


def test_maintenance_halt_splits_coverage_and_records_confirmed_empty_historical_span(
    tmp_path: Path,
) -> None:
    earliest = LAST_CLOSED_MS - 30 * HOUR_MS
    halt_start = LAST_CLOSED_MS - 12 * HOUR_MS
    halt_end = LAST_CLOSED_MS - 10 * HOUR_MS
    provider = _HaltGapProvider(halt_start=halt_start, halt_end=halt_end, earliest_ms=earliest)
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=4, auto_fill_limit=1_000)
    store.now = lambda: NOW_MS
    try:
        batch = [
            _kline(ts)
            for ts in range(LAST_CLOSED_MS - 15 * HOUR_MS, LAST_CLOSED_MS + HOUR_MS, HOUR_MS)
            if not (halt_start <= ts <= halt_end)
        ]
        store.write_range("BTCUSDT", "1h", LAST_CLOSED_MS - 15 * HOUR_MS, LAST_CLOSED_MS, batch)
        with_hole = store.coverage("BTCUSDT", "1h")
        assert with_hole is not None
        assert with_hole.holes == ((halt_start, halt_end),)

        rows = store.get_window("BTCUSDT", "1h", 25)
        assert len(rows) == 22
        after_fill = store.coverage("BTCUSDT", "1h")
        assert after_fill is not None
        # 本地洞不销：上游空段是另一条事实，声明按它给 upstream_empty 理由。
        assert after_fill.holes == ((halt_start, halt_end),)
        assert after_fill.empty_spans == ((halt_start, halt_end),)
        assert after_fill.earliest_known_epoch is None

        calls_after_first = len(provider.calls)
        store.get_window("BTCUSDT", "1h", 25)
        assert len(provider.calls) == calls_after_first
    finally:
        store.close()


def test_hot_tail_buffer_retains_unpersisted_closed_bar_alongside_forming_bar(
    tmp_path: Path,
) -> None:
    provider = _RightEdgeDroppingProvider(drop_first_page_right_edge=False)
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=1_000)
    store.now = lambda: NOW_MS
    try:
        persisted_end = LAST_CLOSED_MS - HOUR_MS
        stamps = _window_ts(persisted_end, 5)
        store.write_range("BTCUSDT", "1h", stamps[0], stamps[-1], [_kline(ts) for ts in stamps])

        just_closed = _kline(LAST_CLOSED_MS, close="105")
        newly_forming = _kline(NOW_MS, close="106")
        store.apply_realtime_kline("BTCUSDT", "1h", just_closed, closed=False)
        store.apply_realtime_kline("BTCUSDT", "1h", newly_forming, closed=False)

        window = store.get_window("BTCUSDT", "1h", 5, fill=False)
        assert [iso_to_epoch_ms(str(row["ts"])) for row in window[-2:]] == [LAST_CLOSED_MS, NOW_MS]
        assert [row["close"] for row in window[-2:]] == ["105", "106"]

        store.write_range("BTCUSDT", "1h", LAST_CLOSED_MS, LAST_CLOSED_MS, [just_closed])
        window_after_commit = store.get_window("BTCUSDT", "1h", 6, fill=False)
        assert [iso_to_epoch_ms(str(row["ts"])) for row in window_after_commit[-2:]] == [
            LAST_CLOSED_MS,
            NOW_MS,
        ]
    finally:
        store.close()


def test_store_database_concurrent_reads_and_delete_plus_lru_eviction_and_wal_recovery(
    tmp_path: Path,
) -> None:
    small_pool = MarketStoreDatabase(tmp_path / "lru_pool", max_pooled_symbols=2)
    try:
        for sym in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
            small_pool.insert_candles(
                sym, "1h", [_kline(LAST_CLOSED_MS)], "2026-06-01T12:00:00+00:00"
            )
        assert len(small_pool.store_symbols()) == 3
    finally:
        small_pool.close_all()

    provider = _RightEdgeDroppingProvider(drop_first_page_right_edge=False)
    store = MarketDataStore(
        tmp_path,
        provider,
        max_pages_per_request=2,
        auto_fill_limit=1_000,
    )
    try:
        for sym in ("BTCUSDT", "ETHUSDT", "SOLUSDT"):
            store.write_range(sym, "1h", LAST_CLOSED_MS, LAST_CLOSED_MS, [_kline(LAST_CLOSED_MS)])
        assert len(store.list_stores()) == 3

        errors: list[BaseException] = []
        stop_readers = threading.Event()

        def reader() -> None:
            while not stop_readers.is_set():
                try:
                    store.read_window("BTCUSDT", "1h", LAST_CLOSED_MS, LAST_CLOSED_MS)
                except BaseException as exc:
                    errors.append(exc)
                    break

        threads = [threading.Thread(target=reader) for _ in range(4)]
        for thread in threads:
            thread.start()
        time.sleep(0.02)
        store.delete_store("BTCUSDT")
        stop_readers.set()
        for thread in threads:
            thread.join(timeout=2)
        assert errors == []
        assert not (tmp_path / "BTCUSDT.db").exists()
    finally:
        store.close()

    # 模拟异常退出留下的旧版本/未恢复库文件以及损坏文件
    legacy_path = tmp_path / "LEGACYUSDT.db"
    raw = sqlite3.connect(legacy_path)
    raw.execute("PRAGMA journal_mode=WAL")
    raw.execute(
        "CREATE TABLE coverage ("
        "timeframe TEXT NOT NULL PRIMARY KEY, covered_from INTEGER, covered_to INTEGER, "
        "holes TEXT NOT NULL DEFAULT '[]', updated_at TEXT NOT NULL)"
    )
    raw.execute(
        "INSERT INTO coverage (timeframe, covered_from, covered_to, holes, updated_at) "
        "VALUES ('1h', 1000, 2000, '[]', '2026-06-01T00:00:00+00:00')"
    )
    raw.execute("PRAGMA user_version = 1")
    raw.commit()
    raw.close()

    corrupt_path = tmp_path / "CORRUPTUSDT.db"
    corrupt_path.write_bytes(b"not-a-valid-sqlite-database-header")

    reopened = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=1_000)
    try:
        recovered = reopened.coverage("LEGACYUSDT", "1h")
        assert recovered is not None
        assert (recovered.covered_from, recovered.covered_to) == (1000, 2000)
        with pytest.raises(CorruptStoreError):
            reopened.coverage("CORRUPTUSDT", "1h")
    finally:
        reopened.close()


class _CatalogAndStaleBinanceFake:
    egress_fingerprint = "direct"
    SYMBOLS = ("BTCUSDT", "HALTUSDT", "SUSDT", "SOLUSDT", "1000SATSUSDT", "WUSDT", "WIFUSDT")

    def __init__(self, *, stale_hours: int = 6) -> None:
        self.stale_hours = stale_hours

    def get_usdtm_symbols(self) -> list[dict[str, Any]]:
        return [{"symbol": sym} for sym in self.SYMBOLS]

    def get_ticker_24h(self) -> dict[str, dict[str, str]]:
        return {sym: {"price": "10", "change_pct": "0.5", "volume": "100"} for sym in self.SYMBOLS}

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        _ = (start_time, end_time, limit)
        step = TIMEFRAME_MS[interval]
        latest = (
            LAST_CLOSED_MS - self.stale_hours * step if symbol == "HALTUSDT" else LAST_CLOSED_MS
        )
        return [_kline(latest - step), _kline(latest)]


def test_delisted_or_stale_symbol_downgrades_to_cached_and_single_char_search_ranks_exact_base(
    tmp_path: Path,
) -> None:
    fake = _CatalogAndStaleBinanceFake(stale_hours=6)
    store = MarketDataStore(tmp_path, fake, max_pages_per_request=2, auto_fill_limit=1_000)
    store.now = lambda: NOW_MS
    try:
        store.write_range(
            "DELISTUSDT",
            "1h",
            LAST_CLOSED_MS - HOUR_MS,
            LAST_CLOSED_MS,
            [_kline(LAST_CLOSED_MS - HOUR_MS), _kline(LAST_CLOSED_MS)],
        )
        service = MarketService(
            task_service=cast(
                SymbolStatusProvider, SimpleNamespace(get_symbol_status=lambda _s: "idle")
            ),
            binance_client=cast(BinanceClient, fake),
            market_data_store=store,
        )
        service.refresh_readiness(force=True)
        assert service._symbol_service.is_symbol_trading("BTCUSDT") is True
        assert service._symbol_service.is_symbol_trading("DELISTUSDT") is False

        delisted_chart = service.get_chart_window("DELISTUSDT", timeframe="1h", limit=100)
        assert delisted_chart.data_source == "cached"
        with pytest.raises(ValueError, match="market_unavailable"):
            service.build_snapshot("DELISTUSDT", timeframe="1h")

        halted_chart = service.get_chart_window("HALTUSDT", timeframe="1h", limit=100)
        assert halted_chart.data_source == "cached"
        assert halted_chart.snapshot_at is None
        with pytest.raises(ValueError, match="market_unavailable"):
            service.build_snapshot("HALTUSDT", timeframe="1h")

        s_matches, _ = service.list_symbols(query="s", limit=8)
        assert s_matches[0].symbol == "SUSDT"
        w_matches, _ = service.list_symbols(query="w", limit=8)
        assert w_matches[0].symbol == "WUSDT"
    finally:
        store.close()


def test_cold_all_download_clamps_pre_listing_bars_and_warmer_respects_failure_and_cancel(
    tmp_path: Path,
) -> None:
    earliest = LAST_CLOSED_MS - 49 * HOUR_MS
    provider = _HaltGapProvider(halt_start=-1, halt_end=-1, earliest_ms=earliest)
    store = MarketDataStore(tmp_path, provider, max_pages_per_request=2, auto_fill_limit=10)
    store.now = lambda: NOW_MS
    watchlist = SimpleNamespace(
        list_symbols=lambda: ["BTCUSDT", "NEWUSDT"],
        list_items=lambda: [SimpleNamespace(symbol="BTCUSDT"), SimpleNamespace(symbol="NEWUSDT")],
    )
    warmed: list[str] = []
    warmer_entered = threading.Event()
    warmer_release = threading.Event()

    def warmer(symbol: str, should_stop: Callable[[], bool]) -> None:
        _ = should_stop
        warmed.append(symbol)
        if symbol == "NEWUSDT":
            warmer_entered.set()
            warmer_release.wait(timeout=3)

    service = MarketDownloadService(
        store,
        cast(Any, watchlist),
        market_source_state=lambda: "live",
        pace_seconds=0.0,
        now=lambda: NOW_MS,
        derivatives_warmer=warmer,
    )
    try:
        # 尚未下载但探测过上游起点的周期：window_depth 保持 None，避免前端卡片重复归类
        assert store.probe_earliest_known("BTCUSDT", "4h") == earliest
        cov = {
            entry.timeframe: entry
            for item in service.coverage()
            if item.symbol == "BTCUSDT"
            for entry in item.timeframes
        }
        assert cov["4h"].covered_from is None
        assert cov["4h"].window_depth is None

        warmer_release.set()
        cold = service.start_download(["BTCUSDT"], ["1h"], MarketDataDepth(preset="all"))
        snap = _wait_for_terminal(service, cold.job_id)
        assert snap.status == "done"
        assert snap.entries[0].fetched_bars == 50
        assert snap.entries[0].missing_bars == 0
        assert snap.entries[0].start_epoch == earliest
        assert warmed == ["BTCUSDT"]

        # 在衍生品预热阶段请求取消时，任务终态如实落为 cancelled
        warmed.clear()
        warmer_entered.clear()
        warmer_release.clear()
        job2 = service.start_download(["NEWUSDT"], ["1h"], MarketDataDepth(bars=10))
        assert warmer_entered.wait(timeout=3)
        service.cancel_download(job2.job_id)
        warmer_release.set()
        snap2 = _wait_for_terminal(service, job2.job_id)
        assert snap2.status == "cancelled"
    finally:
        warmer_release.set()
        service.shutdown()
        store.close()


class _SentimentBinanceFake:
    def __init__(self, now_fn: Any) -> None:
        self._now = now_fn
        self.calls: list[tuple[str, str, int]] = []
        self.observed_policies: list[PacingPolicy] = []

    def _record(self, name: str, period: str, limit: int) -> None:
        self.observed_policies.append(current_pacing_policy())
        self.calls.append((name, period, limit))

    def get_funding_rate_history(self, symbol: str, limit: int = 2) -> list[dict[str, str]]:
        _ = symbol
        self._record("funding", "1h", limit)
        latest = grid_floor(self._now(), "1h")
        return [
            {
                "fundingRate": f"{0.0001 + idx * 0.00002:.6f}",
                "fundingTime": str(latest - (limit - 1 - idx) * HOUR_MS),
            }
            for idx in range(limit)
        ]

    def get_open_interest(self, symbol: str) -> str:
        _ = symbol
        self._record("oi_live", "live", 1)
        return "50000"

    def _series(
        self, name: str, period: str, limit: int, row_fn: Callable[[int], dict[str, str]]
    ) -> list[dict[str, str]]:
        self._record(name, period, limit)
        step = PERIOD_STEP_MS[period]
        base = _period_floor(self._now(), period) - (step if name == "taker_ratio" else 0)
        return [row_fn(base - (limit - 1 - idx) * step) for idx in range(limit)]

    def get_open_interest_stats(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        _ = symbol
        return self._series(
            "oi_hist",
            period,
            limit,
            lambda ts: {
                "sumOpenInterest": "50000",
                "sumOpenInterestValue": "5000000",
                "timestamp": str(ts),
            },
        )

    def get_long_short_account_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        _ = symbol
        return self._series(
            "ls_ratio",
            period,
            limit,
            lambda ts: {
                "longShortRatio": "1.10",
                "longAccount": "0.52",
                "shortAccount": "0.48",
                "timestamp": str(ts),
            },
        )

    def get_top_trader_long_short_account_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        return self.get_long_short_account_ratio(symbol, period, limit)

    def get_top_trader_long_short_position_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        return self.get_long_short_account_ratio(symbol, period, limit)

    def get_taker_buy_sell_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        _ = symbol
        return self._series(
            "taker_ratio",
            period,
            limit,
            lambda ts: {
                "buySellRatio": "1.05",
                "buyVol": "105",
                "sellVol": "100",
                "timestamp": str(ts),
            },
        )

    def get_premium_index(self, symbol: str) -> dict[str, str]:
        _ = symbol
        self._record("premium", "live", 1)
        return {
            "markPrice": "100000",
            "indexPrice": "99950",
            "lastFundingRate": "0.00058",
            "nextFundingTime": str(_period_floor(self._now(), "1h") + HOUR_MS),
            "interestRate": "0.0001",
        }

    def get_premium_index_klines(
        self, symbol: str, interval: str = "1h", limit: int = 24
    ) -> list[dict[str, str]]:
        _ = symbol
        return self._series(
            "premium_klines",
            interval,
            limit,
            lambda ts: {
                "open": "0.0003",
                "high": "0.0005",
                "low": "0.0002",
                "close": "0.0004",
                "timestamp": str(ts),
            },
        )

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
    ) -> list[dict[str, object]]:
        _ = (symbol, start_time, end_time)
        self._record("klines", interval, limit)
        base = _period_floor(self._now(), interval)
        step = PERIOD_STEP_MS[interval]
        return [_kline(base - (limit - 1 - idx) * step) for idx in range(limit)]


def test_sentiment_collector_propagates_contextvar_caches_taker_and_computes_24h_funding(
    tmp_path: Path,
) -> None:
    clock = {"now": NOW_MS + 2 * 60_000}
    fake = _SentimentBinanceFake(lambda: clock["now"])
    deriv_db = MarketStoreDatabase(tmp_path / "deriv")
    deriv_store = DerivativeDataStore(deriv_db)
    try:
        collector = MarketSentimentCollector(
            binance_client=cast(BinanceClient, fake),
            log_service=None,
            derivative_store=deriv_store,
            now_ms=lambda: clock["now"],
        )
        with background_budget_pacing():
            first = collector.live_sentiment_window("BTCUSDT").values
        assert fake.observed_policies
        assert all(p.wait is True for p in fake.observed_policies)
        assert all(
            p.futures_reserve == BACKGROUND_FUTURES_DATA_RESERVE for p in fake.observed_policies
        )
        # 25 条每小时结算费率从 0.00010 递增至 0.00058，24 小时变动约 +4.8 bps（而非最后两行的 +0.2 bps）
        assert first.funding_rate_24h_change_bps is not None
        assert float(first.funding_rate_24h_change_bps.removesuffix("bps")) > 4.0

        # 清空内存 TTL 缓存以直接检验 SQLite 衍生品库的网格命中率
        collector._cache.clear()
        fake.calls.clear()
        collector.live_sentiment_window("BTCUSDT")
        taker_calls = [c for c in fake.calls if c[0] == "taker_ratio"]
        funding_calls = [c for c in fake.calls if c[0] == "funding"]
        assert taker_calls == []
        assert funding_calls == []

        # 停止信号在工作线程发 HTTP 前即拦截
        fake.calls.clear()
        clock["now"] += 2 * FIVE_MIN_MS
        with background_budget_pacing(should_stop=lambda: True):
            collector.live_sentiment_window("ETHUSDT")
        assert fake.calls == []
    finally:
        deriv_db.close_all()


def test_stream_resubscribe_retains_closed_kline_suppresses_rejected_loop_and_spares_illiquid_kline() -> (
    None
):
    market_stub = SimpleNamespace(
        apply_stream_ticker=lambda *_a, **_k: None,
        apply_stream_kline=lambda *_a, **_k: None,
    )
    sent_controls: list[str] = []
    fake_conn = SimpleNamespace(send=sent_controls.append, close=lambda: None)
    stream = MarketStreamService(
        cast(MarketService, market_stub), stream_url="wss://stream.example.invalid"
    )
    client_id, client_queue = stream.open_client()
    stream.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])
    # 排空初始 connection + snapshot
    while True:
        try:
            client_queue.get(timeout=0.0)
        except queue.Empty:
            break

    closed_ts = NOW_MS
    open_ts = NOW_MS + HOUR_MS
    stream.handle_raw_event(
        f'{{"data":{{"e":"kline","s":"BTCUSDT","k":{{"i":"1h","t":{closed_ts},'
        f'"o":"100","h":"102","l":"99","c":"101","v":"10","x":true}}}}}}'
    )
    stream.handle_raw_event(
        f'{{"data":{{"e":"kline","s":"BTCUSDT","k":{{"i":"1h","t":{open_ts},'
        f'"o":"101","h":"103","l":"101","c":"102","v":"2","x":false}}}}}}'
    )
    # 同图仅变更自选列表：队列中尚未消费的 closed=True K 线不得被清空
    stream.subscribe(
        client_id,
        symbol="BTCUSDT",
        timeframe="1h",
        watchlist_symbols=["BTCUSDT", "BADUSDT"],
    )
    events: list[dict[str, object]] = []
    while True:
        try:
            events.append(client_queue.get(timeout=0.0))
        except queue.Empty:
            break
    queued_closed = [ev for ev in events if ev.get("type") == "kline" and ev.get("closed") is True]
    assert len(queued_closed) == 1
    assert cast(dict[str, object], queued_closed[0]["point"])["ts"] == epoch_ms_to_iso(closed_ts)
    snapshots = [ev for ev in events if ev.get("type") == "snapshot"]
    assert len(snapshots) == 1
    assert len(cast(list[object], snapshots[0]["klines"])) == 2

    # 控制消息被拒后不再每 5 秒重复发送同一被拒流；移除并重加后重新放行一次
    stream._applied_streams = frozenset({"btcusdt@ticker", "btcusdt@kline_1h"})
    stream._last_control_at = 0.0
    stream._control_retry_after = 0.0
    assert stream._apply_subscription_changes(fake_conn) is True
    assert len(sent_controls) == 1
    stream.handle_raw_event('{"code":2,"msg":"Invalid stream","id":1}')
    stream._last_control_at = 0.0
    stream._control_retry_after = 0.0
    assert stream._apply_subscription_changes(fake_conn) is True
    assert len(sent_controls) == 1

    stream.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])
    stream.subscribe(
        client_id,
        symbol="BTCUSDT",
        timeframe="1h",
        watchlist_symbols=["BTCUSDT", "BADUSDT"],
    )
    stream._last_control_at = 0.0
    stream._control_retry_after = 0.0
    assert stream._apply_subscription_changes(fake_conn) is True
    assert len(sent_controls) == 2

    # 同连接 ticker 15 秒内活跃时，低流动性 kline 在 60~300 秒内不拆共享连接
    now_mono = time.monotonic()
    stream._applied_streams = frozenset({"btcusdt@ticker", "btcusdt@kline_1h"})
    stream._last_family_monotonic = {
        "ticker": now_mono - 3.0,
        "kline": now_mono - (STREAM_SILENCE_THRESHOLD_SECONDS + 30.0),
    }
    assert stream._stream_is_silent() is False
    stream._last_family_monotonic["kline"] = now_mono - (
        ILLIQUID_KLINE_SILENCE_CEILING_SECONDS + 5.0
    )
    assert stream._stream_is_silent() is True


def test_request_and_futures_budgets_isolate_egress_switches() -> None:
    clock = {"now": 1_000.0}
    req_budget = BinanceRequestBudget(per_minute=600, clock=lambda: clock["now"])
    assert req_budget.acquire(10, egress_fingerprint="proxy:node-a") is True
    req_budget.reconcile_used_weight(2400, egress_fingerprint="proxy:node-a")
    assert req_budget.acquire(1, egress_fingerprint="proxy:node-a") is False

    # 切换到新代理出口后立即恢复满配额，且迟到的旧出口响应头不会污染新出口
    assert req_budget.acquire(50, egress_fingerprint="proxy:node-b") is True
    req_budget.reconcile_used_weight(2400, egress_fingerprint="proxy:node-a")
    assert req_budget.acquire(50, egress_fingerprint="proxy:node-b") is True

    fut_budget = FuturesDataWindowBudget(max_requests=2, clock=lambda: clock["now"])
    assert fut_budget.acquire(egress_fingerprint="proxy:node-a") is True
    assert fut_budget.acquire(egress_fingerprint="proxy:node-a") is True
    assert fut_budget.acquire(egress_fingerprint="proxy:node-a") is False
    assert fut_budget.acquire(egress_fingerprint="proxy:node-b") is True
