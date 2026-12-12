"""宏观日线序列、上游健康台账与 Deribit 期权快照的独立 SQLite 缓存库（`macro-data.db`）。"""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

from prophex_gateway.models.research import (
    DeribitOptionWallSnapshot,
    MacroSourceStatusItem,
    ResearchSourceHealth,
    ResearchUpstreamSource,
)


def _parse_iso_opt(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


class MacroDataStore:
    """隔离于业务库与行情库的只读宏观缓存：单写锁 + WAL + 优雅关闭。"""

    def __init__(self, database_file: Path | str) -> None:
        self._database_file = Path(database_file)
        self._lock = RLock()
        self._conn: sqlite3.Connection | None = None

    def initialize(self) -> None:
        with self._lock:
            if self._conn is not None:
                return
            self._database_file.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self._database_file, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA busy_timeout = 5000")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS macro_series_points (
                    source TEXT NOT NULL,
                    series_id TEXT NOT NULL,
                    trade_date TEXT NOT NULL,
                    value REAL NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (source, series_id, trade_date)
                );
                CREATE INDEX IF NOT EXISTS idx_macro_series_lookup
                    ON macro_series_points(source, series_id, trade_date ASC);

                CREATE TABLE IF NOT EXISTS macro_source_status (
                    source TEXT PRIMARY KEY,
                    health TEXT NOT NULL,
                    last_success_at TEXT,
                    latest_data_date TEXT,
                    last_error_code TEXT,
                    last_error_detail TEXT,
                    egress_fingerprint TEXT,
                    cooldown_until TEXT,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS option_wall_snapshots (
                    currency TEXT PRIMARY KEY,
                    captured_at TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                """
            )
            conn.commit()
            self._conn = conn

    def close(self) -> None:
        with self._lock:
            if self._conn is None:
                return
            with contextlib.suppress(sqlite3.Error):
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self._conn.close()
            self._conn = None

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self.initialize()
        assert self._conn is not None
        return self._conn

    def upsert_series_points(
        self,
        *,
        source: ResearchUpstreamSource,
        series_id: str,
        points: Sequence[tuple[str, float]],
        updated_at: datetime,
    ) -> int:
        if not points:
            return 0
        iso_now = updated_at.astimezone(UTC).isoformat()
        with self._lock:
            conn = self._require_conn()
            conn.executemany(
                """
                INSERT INTO macro_series_points (source, series_id, trade_date, value, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(source, series_id, trade_date) DO UPDATE SET
                  value = excluded.value,
                  updated_at = excluded.updated_at
                """,
                [(source, series_id, day, float(val), iso_now) for day, val in points],
            )
            conn.commit()
            return len(points)

    def read_series(
        self,
        *,
        source: ResearchUpstreamSource,
        series_id: str,
        limit: int = 400,
    ) -> list[tuple[str, float]]:
        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(
                """
                SELECT trade_date, value
                FROM (
                    SELECT trade_date, value
                    FROM macro_series_points
                    WHERE source = ? AND series_id = ?
                    ORDER BY trade_date DESC
                    LIMIT ?
                )
                ORDER BY trade_date ASC
                """,
                (source, series_id, limit),
            ).fetchall()
        return [(str(row["trade_date"]), float(row["value"])) for row in rows]

    def record_source_status(
        self,
        *,
        source: ResearchUpstreamSource,
        health: ResearchSourceHealth,
        updated_at: datetime,
        last_success_at: datetime | None = None,
        latest_data_date: str | None = None,
        last_error_code: str | None = None,
        last_error_detail: str | None = None,
        egress_fingerprint: str | None = None,
        cooldown_until: datetime | None = None,
    ) -> None:
        iso_now = updated_at.astimezone(UTC).isoformat()
        with self._lock:
            conn = self._require_conn()
            existing = conn.execute(
                "SELECT last_success_at, latest_data_date FROM macro_source_status WHERE source = ?",
                (source,),
            ).fetchone()
            preserved_success = (
                last_success_at.astimezone(UTC).isoformat()
                if last_success_at is not None
                else (
                    str(existing["last_success_at"])
                    if existing and existing["last_success_at"]
                    else None
                )
            )
            preserved_date = (
                latest_data_date
                if latest_data_date is not None
                else (
                    str(existing["latest_data_date"])
                    if existing and existing["latest_data_date"]
                    else None
                )
            )
            conn.execute(
                """
                INSERT INTO macro_source_status (
                    source, health, last_success_at, latest_data_date,
                    last_error_code, last_error_detail, egress_fingerprint, cooldown_until, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source) DO UPDATE SET
                  health = excluded.health,
                  last_success_at = excluded.last_success_at,
                  latest_data_date = excluded.latest_data_date,
                  last_error_code = excluded.last_error_code,
                  last_error_detail = excluded.last_error_detail,
                  egress_fingerprint = excluded.egress_fingerprint,
                  cooldown_until = excluded.cooldown_until,
                  updated_at = excluded.updated_at
                """,
                (
                    source,
                    health,
                    preserved_success,
                    preserved_date,
                    last_error_code,
                    last_error_detail,
                    egress_fingerprint,
                    cooldown_until.astimezone(UTC).isoformat()
                    if cooldown_until is not None
                    else None,
                    iso_now,
                ),
            )
            conn.commit()

    def get_source_status(self, source: ResearchUpstreamSource) -> MacroSourceStatusItem:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                "SELECT * FROM macro_source_status WHERE source = ?",
                (source,),
            ).fetchone()
        if row is None:
            return MacroSourceStatusItem(source=source, health="never_synced")
        health_val: ResearchSourceHealth = row["health"]
        return MacroSourceStatusItem(
            source=source,
            health=health_val,
            last_success_at=_parse_iso_opt(row["last_success_at"]),
            latest_data_date=str(row["latest_data_date"]) if row["latest_data_date"] else None,
            last_error_code=str(row["last_error_code"]) if row["last_error_code"] else None,
            last_error_detail=str(row["last_error_detail"]) if row["last_error_detail"] else None,
            cooldown_until=_parse_iso_opt(row["cooldown_until"]),
        )

    def get_source_egress(self, source: ResearchUpstreamSource) -> str | None:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                "SELECT egress_fingerprint FROM macro_source_status WHERE source = ?",
                (source,),
            ).fetchone()
        return str(row["egress_fingerprint"]) if row and row["egress_fingerprint"] else None

    def save_option_wall(self, snapshot: DeribitOptionWallSnapshot) -> None:
        captured = snapshot.captured_at or datetime.now(UTC)
        with self._lock:
            conn = self._require_conn()
            conn.execute(
                """
                INSERT INTO option_wall_snapshots (currency, captured_at, payload_json)
                VALUES (?, ?, ?)
                ON CONFLICT(currency) DO UPDATE SET
                  captured_at = excluded.captured_at,
                  payload_json = excluded.payload_json
                """,
                (
                    snapshot.currency.upper(),
                    captured.astimezone(UTC).isoformat(),
                    snapshot.model_dump_json(),
                ),
            )
            conn.commit()

    def get_option_wall(self, currency: str) -> DeribitOptionWallSnapshot | None:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                "SELECT payload_json FROM option_wall_snapshots WHERE currency = ?",
                (currency.upper(),),
            ).fetchone()
        if row is None:
            return None
        return DeribitOptionWallSnapshot.model_validate_json(str(row["payload_json"]))
