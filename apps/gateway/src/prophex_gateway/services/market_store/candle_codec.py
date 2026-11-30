"""K 线数值的无损紧凑编解码与 v4 `WITHOUT ROWID` 存储迁移。

利用 SQLite 动态存储类（`BLOB` 无亲和性列）：
- 可用 64 位有符号整数精确表达的读数存为 `INTEGER`（0–8 字节变长编码，`0` 仅占头部 0 数据字节）；
- 可经 IEEE-754 双精度浮点逐位无损往返的十进制数存为 `REAL`（8 字节）；
- 超过双精度有效位数的极端高精度字符串原样保留紧凑十进制 `TEXT`，绝不发生静默舍入。
"""

from __future__ import annotations

import contextlib
import sqlite3
from decimal import Decimal

_INT64_MIN = -(1 << 63)
_INT64_MAX = (1 << 63) - 1

CANDLES_V4_DDL = """
CREATE TABLE IF NOT EXISTS candles (
    timeframe TEXT NOT NULL,
    ts INTEGER NOT NULL,
    open BLOB NOT NULL,
    high BLOB NOT NULL,
    low BLOB NOT NULL,
    close BLOB NOT NULL,
    volume BLOB NOT NULL,
    quote_volume BLOB,
    trade_count INTEGER,
    taker_buy_base_volume BLOB,
    taker_buy_quote_volume BLOB,
    PRIMARY KEY (timeframe, ts)
) WITHOUT ROWID;
"""


def _strip_decimal_text(raw: str) -> str:
    text = raw.strip()
    if not text:
        return "0"
    if "." in text and "e" not in text and "E" not in text:
        text = text.rstrip("0").rstrip(".")
        if text in ("", "-", "+", "-0", "+0"):
            return "0"
    if text.startswith("+"):
        text = text[1:]
    if text == "-0":
        return "0"
    return text


def _float_to_plain_str(value: float) -> str:
    rendered = repr(value)
    if "e" not in rendered and "E" not in rendered:
        if rendered.endswith(".0"):
            head = rendered[:-2]
            return "0" if head == "-0" else head
        return rendered
    plain = format(Decimal(rendered), "f")
    if "." in plain:
        plain = plain.rstrip("0").rstrip(".")
    return "0" if plain in ("", "-0", "+0") else plain


def encode_candle_num(value: object) -> int | float | str:
    """将 K 线价格/成交量编码为最小无损 SQLite 存储类型（int / float / str）。"""
    if isinstance(value, int) and not isinstance(value, bool):
        return value if _INT64_MIN <= value <= _INT64_MAX else str(value)
    if isinstance(value, float):
        if value.is_integer() and _INT64_MIN <= int(value) <= _INT64_MAX:
            return int(value)
        return value
    canonical = _strip_decimal_text(str(value))
    if "." not in canonical and "e" not in canonical and "E" not in canonical:
        with contextlib.suppress(ValueError):
            as_int = int(canonical)
            if _INT64_MIN <= as_int <= _INT64_MAX and str(as_int) == canonical:
                return as_int
    with contextlib.suppress(ValueError, OverflowError):
        as_float = float(canonical)
        if as_float.is_integer() and _INT64_MIN <= int(as_float) <= _INT64_MAX:
            as_int = int(as_float)
            if str(as_int) == canonical:
                return as_int
        if _float_to_plain_str(as_float) == canonical:
            return as_float
    return canonical


def encode_candle_num_optional(value: object) -> int | float | str | None:
    if value is None:
        return None
    return encode_candle_num(value)


def decode_candle_num(value: object) -> str:
    """将库内紧凑数值还原为规范无尾零十进制字符串（绝不输出科学计数法）。"""
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return _float_to_plain_str(value)
    return _strip_decimal_text(str(value))


def decode_candle_num_optional(value: object) -> str | None:
    if value is None:
        return None
    return decode_candle_num(value)


def migrate_candles_to_v4_if_needed(connection: sqlite3.Connection) -> bool:
    """若 `candles` 仍为带 `rowid` 的旧表，原子重建为 v4 `WITHOUT ROWID` 紧凑表并返回是否发生重建。"""
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'candles'"
    ).fetchone()
    if row is None or row[0] is None:
        return False
    ddl = str(row[0])
    if "WITHOUT ROWID" in ddl.upper() and "updated_at" not in ddl:
        return False

    has_rows = int(connection.execute("SELECT EXISTS(SELECT 1 FROM candles LIMIT 1)").fetchone()[0])
    connection.create_function(
        "_prophex_compact_num", 1, encode_candle_num_optional, deterministic=True
    )
    connection.execute("DROP TABLE IF EXISTS candles_v4_tmp")
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            CANDLES_V4_DDL.replace(
                "CREATE TABLE IF NOT EXISTS candles", "CREATE TABLE candles_v4_tmp"
            )
        )
        connection.execute(
            """
            INSERT INTO candles_v4_tmp (
                timeframe, ts, open, high, low, close, volume,
                quote_volume, trade_count, taker_buy_base_volume, taker_buy_quote_volume
            )
            SELECT
                timeframe,
                ts,
                _prophex_compact_num(open),
                _prophex_compact_num(high),
                _prophex_compact_num(low),
                _prophex_compact_num(close),
                _prophex_compact_num(volume),
                _prophex_compact_num(quote_volume),
                trade_count,
                _prophex_compact_num(taker_buy_base_volume),
                _prophex_compact_num(taker_buy_quote_volume)
            FROM candles
            """
        )
        connection.execute("DROP TABLE candles")
        connection.execute("ALTER TABLE candles_v4_tmp RENAME TO candles")
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    return bool(has_rows)
