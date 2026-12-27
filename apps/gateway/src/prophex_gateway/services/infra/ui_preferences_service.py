from __future__ import annotations

import json

from prophex_gateway.models.ui_preferences import UiPreferenceRecord
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import StorageConnections


class UiPreferenceService:
    """界面偏好的持久化。

    payload 是不透明的 JSON：图表指标与聊天页签的形状由前端校验器持有，网关不复制
    第二份 schema。损坏行在读侧跳过并留日志，不拿默认值覆盖用户那一行——
    与 settings 的“带不回来就不回写”同一条原则。
    """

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

    def list(self) -> list[UiPreferenceRecord]:
        with self._storage.read_connection() as connection:
            rows = connection.execute(
                "SELECT preference_key, payload_json, updated_at "
                "FROM ui_preferences ORDER BY preference_key ASC"
            ).fetchall()
        records: list[UiPreferenceRecord] = []
        for row in rows:
            key = str(row["preference_key"])
            try:
                payload = json.loads(str(row["payload_json"]))
            except json.JSONDecodeError as exc:
                if self._log_service is not None:
                    self._log_service.warning(
                        "gateway.ui_preferences",
                        f"Skipping unreadable ui preference key={key}: {exc}",
                    )
                continue
            records.append(
                UiPreferenceRecord(
                    key=key,
                    payload=payload,
                    updated_at=str(row["updated_at"]),
                )
            )
        return records

    def get(self, key: str) -> object | None:
        with self._storage.read_connection() as connection:
            row = connection.execute(
                "SELECT payload_json FROM ui_preferences WHERE preference_key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        try:
            parsed: object = json.loads(str(row["payload_json"]))
            return parsed
        except json.JSONDecodeError as exc:
            if self._log_service is not None:
                self._log_service.warning(
                    "gateway.ui_preferences",
                    f"Skipping unreadable ui preference key={key}: {exc}",
                )
            return None

    def save(self, key: str, payload: object) -> UiPreferenceRecord:
        now = self._clock.now_iso()
        encoded = json.dumps(payload, ensure_ascii=False)
        with self._storage.write_connection() as connection:
            connection.execute(
                """
                INSERT INTO ui_preferences(preference_key, payload_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(preference_key) DO UPDATE SET
                  payload_json = excluded.payload_json,
                  updated_at = excluded.updated_at
                """,
                (key, encoded, now),
            )
            connection.commit()
        if self._log_service is not None:
            self._log_service.info("gateway.ui_preferences", f"UI preference saved key={key}")
        return UiPreferenceRecord(key=key, payload=payload, updated_at=now)
