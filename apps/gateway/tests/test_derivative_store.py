"""`<symbol>.db` 衍生品序列与快照存储契约测试（Schema v3）。

验证四条核心不变量：
1. 只读查询（`read_series_tail` / `read_snapshot`）对不存在的交易对绝不在磁盘误建空 `.db` 文件；
2. 既有 v1 / v2 行情库打开后原位升级至 v3，原有 `candles` 与 `coverage` 数据完整保留；
3. `derivative_points` 按 `(series, period, ts)` 幂等覆盖并按时间升序截取尾窗；
4. 与 `MarketDataStore` 共享同一个 `MarketStoreDatabase` 时，`delete_store` 在 Windows NTFS 上
   一次性释放连接并删除主库及 WAL/SHM 旁文件，不发生文件句柄占用冲突。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from _market_store_helpers import _kline
from market_download_helpers import HOUR_MS, NOW_MS, _FakeKlinesProvider

from prophex_gateway.services.infra.store_errors import InvalidSymbolError
from prophex_gateway.services.market_store.derivative_store import DerivativeDataStore
from prophex_gateway.services.market_store.storage_tables import (
    MARKET_STORE_SCHEMA_VERSION,
    MarketStoreDatabase,
)
from prophex_gateway.services.market_store.store import MarketDataStore


def test_read_paths_never_create_database_file_for_missing_symbol(tmp_path: Path) -> None:
    db_dir = tmp_path / "market-data"
    database = MarketStoreDatabase(db_dir)
    store = DerivativeDataStore(database)
    try:
        assert store.read_series_tail("ETHUSDT", "global_ratio", "1h", 500) == []
        assert store.read_snapshot("ETHUSDT") is None
        assert not db_dir.exists()
    finally:
        database.close_all()


def test_legacy_v2_store_upgrades_in_place_to_v3_preserving_candles_and_coverage(
    tmp_path: Path,
) -> None:
    db_dir = tmp_path / "market-data"
    db_dir.mkdir(parents=True, exist_ok=True)
    db_path = db_dir / "BTCUSDT.db"

    legacy = sqlite3.connect(db_path)
    legacy.executescript(
        """
        CREATE TABLE candles (
            symbol TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            ts INTEGER NOT NULL,
            open TEXT NOT NULL,
            high TEXT NOT NULL,
            low TEXT NOT NULL,
            close TEXT NOT NULL,
            volume TEXT NOT NULL,
            quote_volume TEXT,
            trade_count INTEGER,
            taker_buy_base_volume TEXT,
            taker_buy_quote_volume TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (timeframe, ts)
        );
        CREATE TABLE coverage (
            timeframe TEXT NOT NULL PRIMARY KEY,
            covered_from INTEGER,
            covered_to INTEGER,
            holes TEXT NOT NULL DEFAULT '[]',
            earliest_known_epoch INTEGER,
            updated_at TEXT NOT NULL
        );
        INSERT INTO candles VALUES (
            'BTCUSDT', '1h', 1748772000000, '100', '105', '99', '102', '50',
            '5100', 120, '25', '2550', '2026-06-01T10:00:00+00:00'
        );
        INSERT INTO coverage VALUES (
            '1h', 1748772000000, 1748772000000, '[]', 1600000000000, '2026-06-01T10:00:00+00:00'
        );
        PRAGMA user_version = 2;
        """
    )
    legacy.commit()
    legacy.close()

    market_store = MarketDataStore(
        db_dir,
        _FakeKlinesProvider(),
        max_pages_per_request=2,
        auto_fill_limit=1000,
    )
    derivative_store = DerivativeDataStore(market_store.database)
    try:
        # 只读打开旧版 v2 库也能平滑升级至 v3 并保留原有 K 线与台账
        assert derivative_store.read_snapshot("BTCUSDT") is None
        candles = market_store.read_window("BTCUSDT", "1h", 1748772000000, 1748772000000)
        assert len(candles) == 1
        assert candles[0]["close"] == "102"
        cov = market_store.coverage("BTCUSDT", "1h")
        assert cov is not None and cov.earliest_known_epoch == 1600000000000

        derivative_store.upsert_series_points(
            "BTCUSDT",
            "global_ratio",
            "1h",
            [(1748772000000, {"longShortRatio": "1.25", "timestamp": "1748772000000"})],
        )
        derivative_store.save_snapshot(
            "BTCUSDT",
            {"symbol": "BTCUSDT", "collected_at": "2026-06-01T10:05:00+00:00"},
            "2026-06-01T10:05:00+00:00",
        )
        tail = derivative_store.read_series_tail("BTCUSDT", "global_ratio", "1h", 10)
        assert tail == [(1748772000000, {"longShortRatio": "1.25", "timestamp": "1748772000000"})]
        snapshot = derivative_store.read_snapshot("BTCUSDT")
        assert snapshot is not None
        assert snapshot[1] == "2026-06-01T10:05:00+00:00"
    finally:
        market_store.close()

    verify_conn = sqlite3.connect(db_path)
    try:
        version = int(verify_conn.execute("PRAGMA user_version").fetchone()[0])
        assert version == MARKET_STORE_SCHEMA_VERSION == 5
    finally:
        verify_conn.close()


def test_derivative_points_upsert_is_idempotent_and_returns_ascending_tail(tmp_path: Path) -> None:
    database = MarketStoreDatabase(tmp_path / "market-data")
    store = DerivativeDataStore(database)
    try:
        t1 = NOW_MS - 3 * HOUR_MS
        t2 = NOW_MS - 2 * HOUR_MS
        t3 = NOW_MS - HOUR_MS
        store.upsert_series_points(
            "BTCUSDT",
            "oi_stats",
            "1h",
            [
                (t3, {"sumOpenInterestValue": "300", "timestamp": str(t3)}),
                (t1, {"sumOpenInterestValue": "100", "timestamp": str(t1)}),
                (t2, {"sumOpenInterestValue": "200", "timestamp": str(t2)}),
            ],
        )
        # 同主键覆盖 t2，不影响其他周期（如 4h）
        store.upsert_series_points(
            "BTCUSDT",
            "oi_stats",
            "1h",
            [(t2, {"sumOpenInterestValue": "250", "timestamp": str(t2)})],
        )
        store.upsert_series_points(
            "BTCUSDT",
            "oi_stats",
            "4h",
            [(t2, {"sumOpenInterestValue": "999", "timestamp": str(t2)})],
        )

        tail_two = store.read_series_tail("BTCUSDT", "oi_stats", "1h", 2)
        assert [ts for ts, _ in tail_two] == [t2, t3]
        assert [row["sumOpenInterestValue"] for _, row in tail_two] == ["250", "300"]

        tail_all = store.read_series_tail("BTCUSDT", "oi_stats", "1h", 10)
        assert [ts for ts, _ in tail_all] == [t1, t2, t3]
    finally:
        database.close_all()


def test_shared_database_allows_clean_delete_store_after_derivative_writes(tmp_path: Path) -> None:
    db_dir = tmp_path / "market-data"
    market_store = MarketDataStore(
        db_dir,
        _FakeKlinesProvider(),
        max_pages_per_request=2,
        auto_fill_limit=1000,
    )
    market_store.now = lambda: NOW_MS
    derivative_store = DerivativeDataStore(market_store.database)
    try:
        bar_ts = NOW_MS - HOUR_MS
        market_store.write_range("BTCUSDT", "1h", bar_ts, bar_ts, [_kline(bar_ts)])
        derivative_store.upsert_series_points(
            "BTCUSDT",
            "taker_ratio",
            "1h",
            [(bar_ts, {"buySellRatio": "1.12", "timestamp": str(bar_ts)})],
        )
        derivative_store.save_snapshot(
            "BTCUSDT",
            {"symbol": "BTCUSDT", "collected_at": "2026-06-01T11:00:00+00:00"},
            "2026-06-01T11:00:00+00:00",
        )
        reclaimed = market_store.delete_store("BTCUSDT")
        assert reclaimed > 0
        assert not (db_dir / "BTCUSDT.db").exists()
        assert not (db_dir / "BTCUSDT.db-wal").exists()
        assert derivative_store.read_snapshot("BTCUSDT") is None
    finally:
        market_store.close()


def test_invalid_symbol_rejected_by_derivative_store(tmp_path: Path) -> None:
    database = MarketStoreDatabase(tmp_path / "market-data")
    store = DerivativeDataStore(database)
    try:
        with pytest.raises(InvalidSymbolError):
            store.read_snapshot("../bad")
    finally:
        database.close_all()
