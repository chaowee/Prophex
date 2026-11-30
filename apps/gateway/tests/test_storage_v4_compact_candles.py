"""行情库 v4 `WITHOUT ROWID` 无损紧凑存储、v3 旧库原地升级与业务库 v35 归档清理测试。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from _market_store_helpers import _kline

from prophex_gateway.services.infra.retire_migrations import _apply_drop_empty_v3_archives
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.market_store.candle_codec import (
    decode_candle_num,
    encode_candle_num,
)
from prophex_gateway.services.market_store.storage_tables import (
    MARKET_STORE_SCHEMA_VERSION,
    MarketStoreDatabase,
)
from prophex_gateway.services.market_store.time_utils import epoch_ms_to_iso


def test_candle_codec_roundtrips_integers_floats_and_extreme_precision_losslessly() -> None:
    assert MARKET_STORE_SCHEMA_VERSION == 5

    # 整数与全零串落为紧凑 int
    assert encode_candle_num("101") == 101
    assert encode_candle_num("101.00000000") == 101
    assert encode_candle_num("0.00000000") == 0
    assert decode_candle_num(encode_candle_num("0.00000000")) == "0"

    # 常规与小量级十进制落为 8 字节 float 且解码无科学计数法
    encoded_small = encode_candle_num("0.0000123400")
    assert isinstance(encoded_small, float)
    assert decode_candle_num(encoded_small) == "0.00001234"

    encoded_price = encode_candle_num("87234.12500000")
    assert isinstance(encoded_price, float)
    assert decode_candle_num(encoded_price) == "87234.125"

    # 超出 IEEE-754 双精度有效位数的极端十进制串回退为紧凑 TEXT，绝不丢位
    ultra_precise = "12345678901234567890.12345678"
    encoded_ultra = encode_candle_num(ultra_precise + "000")
    assert encoded_ultra == ultra_precise
    assert isinstance(encoded_ultra, str)
    assert decode_candle_num(encoded_ultra) == ultra_precise


def test_v3_market_store_migrates_in_place_to_v4_without_rowid_and_shrinks_disk_size(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "BTCUSDT.db"
    base_ts = 1_760_000_000_000
    hour_ms = 3_600_000

    # 构造真实的 v3 行情库（带 rowid、symbol、32 字节 updated_at 与 8 位尾随零字符串）
    v3_conn = sqlite3.connect(db_file)
    v3_conn.executescript(
        """
        PRAGMA journal_mode = WAL;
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
        PRAGMA user_version = 3;
        """
    )
    rows = [
        (
            "BTCUSDT",
            "1h",
            base_ts + idx * hour_ms,
            "87234.10000000",
            "87500.00000000",
            "86900.25000000",
            "87312.50000000" if idx > 0 else "12345678901234567890.1234567800",
            "1420.75000000",
            "123890123.50000000",
            15800 + idx,
            "710.25000000",
            "61945000.00000000",
            "2026-11-20T12:34:56.789012+00:00",
        )
        for idx in range(2500)
    ]
    v3_conn.executemany("INSERT INTO candles VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    v3_conn.commit()
    v3_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    v3_conn.close()
    size_before = db_file.stat().st_size

    # 只读路径首次打开老库时，在标的锁内自动完成 v4 升级与紧缩
    db = MarketStoreDatabase(tmp_path)
    loaded = db.read_candles("BTCUSDT", "1h", base_ts, base_ts + 2499 * hour_ms)
    db.close_all()
    size_after = db_file.stat().st_size

    assert len(loaded) == 2500
    assert loaded[0]["ts"] == epoch_ms_to_iso(base_ts)
    assert loaded[0]["open"] == "87234.1"
    assert loaded[0]["high"] == "87500"
    assert loaded[0]["close"] == "12345678901234567890.12345678"
    assert loaded[-1]["close"] == "87312.5"
    assert loaded[-1]["trade_count"] == 15800 + 2499
    assert size_after < size_before * 0.55, (
        f"v4 紧缩后体积应显著下降：before={size_before}, after={size_after}"
    )

    # 升级后继续写入新 K 线仍完全兼容
    db.insert_candles(
        "BTCUSDT",
        "1h",
        [_kline(base_ts + 2500 * hour_ms, close="88000.00000000", quote_volume="999.5000")],
        "2026-11-26T00:00:00+00:00",
    )
    tail = db.read_candles_latest("BTCUSDT", "1h", base_ts, base_ts + 2500 * hour_ms, 1)
    db.close_all()
    assert tail[0]["close"] == "88000"
    assert tail[0]["quote_volume"] == "999.5"


def test_v35_drops_empty_legacy_archives_but_preserves_populated_ones(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "fresh.db")
    storage.initialize()
    try:
        with storage.read_connection() as conn:
            tables = {
                str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
        assert "reports_v3_archived" not in tables
        assert "history_entries_v3_archived" not in tables
    finally:
        storage.close()

    # 若历史归档表仍有非空行，迁移保留数据不误删
    mem = sqlite3.connect(":memory:")
    mem.executescript(
        """
        CREATE TABLE reports_v3_archived (report_id TEXT PRIMARY KEY);
        CREATE TABLE history_entries_v3_archived (entry_id TEXT PRIMARY KEY);
        INSERT INTO reports_v3_archived VALUES ('r-legacy');
        """
    )
    _apply_drop_empty_v3_archives(mem)
    remaining = {
        str(r[0]) for r in mem.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert "reports_v3_archived" in remaining
    mem.close()
