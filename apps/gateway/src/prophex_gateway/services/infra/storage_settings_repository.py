"""设置载荷的 SQLite 仓储。"""

from __future__ import annotations

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import StorageConnections

__all__ = ["SettingsRepository"]


class SettingsRepository:
    """读写 `settings` 表的单条 JSON 载荷。"""

    def __init__(
        self,
        storage: StorageConnections,
        log_service: LogService | None = None,
        *,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._storage = storage
        self._clock = clock
        self._log_service = log_service

    def get_settings_payload(self, settings_key: str) -> str | None:
        with self._storage.read_connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM settings WHERE settings_key = ?",
                (settings_key,),
            ).fetchone()
            return None if row is None else str(row["payload_json"])

    def upsert_settings_payload(self, settings_key: str, payload_json: str) -> None:
        with self._storage.write_connection() as conn:
            conn.execute(
                """
                INSERT INTO settings (settings_key, payload_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(settings_key) DO UPDATE SET
                  payload_json = excluded.payload_json,
                  updated_at = excluded.updated_at
                """,
                (settings_key, payload_json, self._clock.now_iso()),
            )
            conn.commit()
        if self._log_service:
            self._log_service.info("gateway.storage", f"Settings persisted for key={settings_key}")
