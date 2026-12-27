"""宏观日线序列、上游健康台账与 Deribit 期权快照的独立 SQLite 缓存库（`macro-data.db`）。"""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock

from prophex_gateway.contracts.generated import (
    ResearchSourceHealth,
    ResearchUpstreamSource,
)
from prophex_gateway.models.research import (
    DeribitOptionWallSnapshot,
    MacroSourceStatusItem,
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
        self._closed = False
        self._series_cache: dict[tuple[str, str, int], list[tuple[str, float]]] = {}
        self._status_cache: dict[str, MacroSourceStatusItem] = {}
        self._option_wall_cache: dict[str, DeribitOptionWallSnapshot | None] = {}

    def _clear_read_caches(self) -> None:
        self._series_cache.clear()
        self._status_cache.clear()
        self._option_wall_cache.clear()

    def initialize(self) -> None:
        with self._lock:
            self._closed = False
            if self._conn is not None:
                return
            self._database_file.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self._database_file, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("PRAGMA temp_store = MEMORY")
            conn.execute("PRAGMA cache_size = -16000")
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
                DROP INDEX IF EXISTS idx_macro_series_lookup;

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
            self._closed = True
            self._clear_read_caches()
            if self._conn is None:
                return
            with contextlib.suppress(sqlite3.Error):
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            self._conn.close()
            self._conn = None

    def _require_conn(self) -> sqlite3.Connection:
        if self._closed:
            raise RuntimeError("macro_store_closed")
        if self._conn is None:
            self.initialize()
        if self._conn is None:
            raise RuntimeError("macro_store_not_initialized")
        return self._conn

    def read_series(
        self,
        *,
        source: ResearchUpstreamSource,
        series_id: str,
        limit: int = 400,
    ) -> list[tuple[str, float]]:
        cache_key = (source, series_id, limit)
        with self._lock:
            cached = self._series_cache.get(cache_key)
            if cached is not None:
                return list(cached)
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
            result = [(str(row["trade_date"]), float(row["value"])) for row in rows]
            self._series_cache[cache_key] = result
            return list(result)

    def _upsert_source_status_in_conn(
        self,
        conn: sqlite3.Connection,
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
                cooldown_until.astimezone(UTC).isoformat() if cooldown_until is not None else None,
                iso_now,
            ),
        )

    def commit_source_sync(
        self,
        *,
        source: ResearchUpstreamSource,
        series_points: Mapping[str, Sequence[tuple[str, float]]],
        health: ResearchSourceHealth,
        updated_at: datetime,
        last_success_at: datetime | None = None,
        latest_data_date: str | None = None,
        last_error_code: str | None = None,
        last_error_detail: str | None = None,
        egress_fingerprint: str | None = None,
        cooldown_until: datetime | None = None,
    ) -> int:
        """单事务原子提交一个上游源的全部序列点与源健康台账，避免读到半写入窗口。"""
        iso_now = updated_at.astimezone(UTC).isoformat()
        written = 0
        with self._lock:
            conn = self._require_conn()
            try:
                for series_id, points in series_points.items():
                    if not points:
                        continue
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
                    written += len(points)
                self._upsert_source_status_in_conn(
                    conn,
                    source=source,
                    health=health,
                    updated_at=updated_at,
                    last_success_at=last_success_at,
                    latest_data_date=latest_data_date,
                    last_error_code=last_error_code,
                    last_error_detail=last_error_detail,
                    egress_fingerprint=egress_fingerprint,
                    cooldown_until=cooldown_until,
                )
                conn.commit()
                self._clear_read_caches()
            except Exception:
                conn.rollback()
                raise
        return written

    def commit_option_wall_sync(
        self,
        *,
        snapshot: DeribitOptionWallSnapshot,
        updated_at: datetime,
        egress_fingerprint: str | None = None,
    ) -> None:
        """单事务原子写入 Deribit 期权快照与源健康台账。"""
        captured = snapshot.captured_at or updated_at
        with self._lock:
            conn = self._require_conn()
            try:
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
                self._upsert_source_status_in_conn(
                    conn,
                    source="deribit",
                    health="ok",
                    updated_at=updated_at,
                    last_success_at=updated_at,
                    latest_data_date=updated_at.astimezone(UTC).strftime("%Y-%m-%d"),
                    egress_fingerprint=egress_fingerprint,
                )
                conn.commit()
                self._clear_read_caches()
            except Exception:
                conn.rollback()
                raise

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
        with self._lock:
            conn = self._require_conn()
            self._upsert_source_status_in_conn(
                conn,
                source=source,
                health=health,
                updated_at=updated_at,
                last_success_at=last_success_at,
                latest_data_date=latest_data_date,
                last_error_code=last_error_code,
                last_error_detail=last_error_detail,
                egress_fingerprint=egress_fingerprint,
                cooldown_until=cooldown_until,
            )
            conn.commit()
            self._status_cache.pop(source, None)

    def get_source_status(self, source: ResearchUpstreamSource) -> MacroSourceStatusItem:
        with self._lock:
            cached = self._status_cache.get(source)
            if cached is not None:
                return cached
            conn = self._require_conn()
            row = conn.execute(
                "SELECT * FROM macro_source_status WHERE source = ?",
                (source,),
            ).fetchone()
            if row is None:
                item = MacroSourceStatusItem(source=source, health="never_synced")
            else:
                health_val: ResearchSourceHealth = row["health"]
                item = MacroSourceStatusItem(
                    source=source,
                    health=health_val,
                    last_success_at=_parse_iso_opt(row["last_success_at"]),
                    latest_data_date=(
                        str(row["latest_data_date"]) if row["latest_data_date"] else None
                    ),
                    last_error_code=str(row["last_error_code"]) if row["last_error_code"] else None,
                    last_error_detail=(
                        str(row["last_error_detail"]) if row["last_error_detail"] else None
                    ),
                    cooldown_until=_parse_iso_opt(row["cooldown_until"]),
                )
            self._status_cache[source] = item
            return item

    def get_source_egress(self, source: ResearchUpstreamSource) -> str | None:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                "SELECT egress_fingerprint FROM macro_source_status WHERE source = ?",
                (source,),
            ).fetchone()
        return str(row["egress_fingerprint"]) if row and row["egress_fingerprint"] else None

    def get_option_wall(self, currency: str) -> DeribitOptionWallSnapshot | None:
        ccy = currency.upper()
        with self._lock:
            if ccy in self._option_wall_cache:
                return self._option_wall_cache[ccy]
            conn = self._require_conn()
            row = conn.execute(
                "SELECT payload_json FROM option_wall_snapshots WHERE currency = ?",
                (ccy,),
            ).fetchone()
            snap = (
                None
                if row is None
                else DeribitOptionWallSnapshot.model_validate_json(str(row["payload_json"]))
            )
            self._option_wall_cache[ccy] = snap
            return snap
