"""每个交易对 `.db` 文件中的衍生品时间序列与最新采集快照表（schema v3）。

与 `candles` / `coverage` 同驻一个 `<symbol>.db`，分为两层事实：
1. `derivative_points`：已收盘/已结算的不可变网格点（多空比近 20 天 1h 分布、主动买卖比、多周期持仓量、
   资金费率结算历史、已收盘溢价指数 K 线）。主键 `(series, period, ts)` 保证增量补尾幂等覆盖。
2. `derivative_snapshots`：最近一次有效采集的完整 `DerivativeMarketContext` 载荷及其真实采集时刻
   `collected_at`，供会话只读工具在内存短缓存过期、网关重启或代理断连后按只读路径直接读取。

本模块与 `storage_tables` 保持同一条边界：不看墙钟（`updated_at` 由调用方传入）、不主动建连接，
纯接收外层交进来的 `sqlite3.Connection`。
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from prophex_gateway.json_types import JSONObject, is_json_object

DERIVATIVE_POINTS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS derivative_points (
    symbol TEXT NOT NULL,
    series TEXT NOT NULL,
    period TEXT NOT NULL,
    ts INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (series, period, ts)
);
"""

DERIVATIVE_SNAPSHOTS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS derivative_snapshots (
    symbol TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    collected_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

DERIVATIVE_TABLES_SQL = DERIVATIVE_POINTS_TABLE_SQL + DERIVATIVE_SNAPSHOTS_TABLE_SQL

_DERIVATIVE_POINTS_RETENTION_MS = 90 * 86_400_000

_UPSERT_DERIVATIVE_POINTS_SQL = """
INSERT INTO derivative_points (symbol, series, period, ts, payload_json, updated_at)
VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT(series, period, ts) DO UPDATE SET
  payload_json = excluded.payload_json,
  updated_at = excluded.updated_at
"""

_UPSERT_DERIVATIVE_SNAPSHOT_SQL = """
INSERT INTO derivative_snapshots (symbol, payload_json, collected_at, updated_at)
VALUES (?, ?, ?, ?)
ON CONFLICT(symbol) DO UPDATE SET
  payload_json = excluded.payload_json,
  collected_at = excluded.collected_at,
  updated_at = excluded.updated_at
"""


@dataclass(frozen=True)
class StoredDerivativeSnapshot:
    symbol: str
    payload: JSONObject
    collected_at: str
    updated_at: str


def upsert_derivative_points(
    connection: sqlite3.Connection,
    symbol: str,
    series: str,
    period: str,
    points: Sequence[tuple[int, JSONObject]],
    updated_at: str,
) -> None:
    """幂等写入一批衍生品网格点（同 `(series, period, ts)` 覆盖）。"""
    if not points:
        return
    values = [
        (
            symbol,
            series,
            period,
            int(ts),
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            updated_at,
        )
        for ts, payload in points
    ]
    connection.executemany(_UPSERT_DERIVATIVE_POINTS_SQL, values)
    max_ts = max(item[3] for item in values)
    cutoff_ts = max_ts - _DERIVATIVE_POINTS_RETENTION_MS
    if cutoff_ts > 0:
        connection.execute(
            "DELETE FROM derivative_points WHERE series = ? AND period = ? AND ts < ?",
            (series, period, cutoff_ts),
        )
    connection.commit()


def read_derivative_tail(
    connection: sqlite3.Connection,
    series: str,
    period: str,
    limit: int,
) -> list[tuple[int, JSONObject]]:
    """读取 `(series, period)` 最新 `limit` 个网格点，按 `ts` 升序返回。"""
    if limit <= 0:
        return []
    rows = connection.execute(
        """
        SELECT ts, payload_json
        FROM derivative_points
        WHERE series = ? AND period = ?
        ORDER BY ts DESC
        LIMIT ?
        """,
        (series, period, limit),
    ).fetchall()
    parsed: list[tuple[int, JSONObject]] = []
    for row in reversed(rows):
        try:
            decoded: object = json.loads(str(row["payload_json"]))
        except json.JSONDecodeError:
            continue
        if is_json_object(decoded):
            parsed.append((int(row["ts"]), decoded))
    return parsed


def upsert_derivative_snapshot(
    connection: sqlite3.Connection,
    symbol: str,
    payload: JSONObject,
    collected_at: str,
    updated_at: str,
) -> None:
    """幂等保存交易对最近一次有效衍生品上下文快照。"""
    connection.execute(
        _UPSERT_DERIVATIVE_SNAPSHOT_SQL,
        (
            symbol,
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            collected_at,
            updated_at,
        ),
    )
    connection.commit()


def read_derivative_snapshot(
    connection: sqlite3.Connection,
    symbol: str,
) -> StoredDerivativeSnapshot | None:
    """读取交易对持久化的衍生品上下文快照；无记录或载荷损坏时返回 `None`。"""
    row = connection.execute(
        """
        SELECT symbol, payload_json, collected_at, updated_at
        FROM derivative_snapshots
        WHERE symbol = ?
        """,
        (symbol,),
    ).fetchone()
    if row is None:
        return None
    try:
        decoded: object = json.loads(str(row["payload_json"]))
    except json.JSONDecodeError:
        return None
    if not is_json_object(decoded):
        return None
    return StoredDerivativeSnapshot(
        symbol=str(row["symbol"]),
        payload=decoded,
        collected_at=str(row["collected_at"]),
        updated_at=str(row["updated_at"]),
    )
