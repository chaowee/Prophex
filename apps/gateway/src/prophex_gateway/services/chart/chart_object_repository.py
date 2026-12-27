from __future__ import annotations

import sqlite3
from typing import cast

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.protocols import StorageConnections

_ASSET_COLUMNS = (
    "asset_id, symbol, payload_json, visibility_start_at, visibility_end_at, "
    "created_at, updated_at, deleted_at, version"
)


class ChartAssetRepository:
    """SQLite queries for persisted chart assets, isolated from general storage."""

    def __init__(self, storage: StorageConnections, *, clock: Clock = SYSTEM_CLOCK) -> None:
        self._storage = storage
        self._clock = clock

    def list_rows(self, symbol: str, *, include_deleted: bool = False) -> list[sqlite3.Row]:
        deleted_clause = "" if include_deleted else "AND deleted_at IS NULL "
        with self._storage.read_connection() as connection:
            return connection.execute(
                f"SELECT {_ASSET_COLUMNS} FROM chart_assets WHERE symbol = ? {deleted_clause}"
                "ORDER BY created_at ASC",
                (symbol,),
            ).fetchall()

    def get_row(self, asset_id: str, *, include_deleted: bool = False) -> sqlite3.Row | None:
        deleted_clause = "" if include_deleted else "AND deleted_at IS NULL"
        with self._storage.read_connection() as connection:
            return cast(
                sqlite3.Row | None,
                connection.execute(
                    f"SELECT {_ASSET_COLUMNS} FROM chart_assets WHERE asset_id = ? {deleted_clause}",
                    (asset_id,),
                ).fetchone(),
            )

    def create(
        self,
        *,
        asset_id: str,
        symbol: str,
        payload_json: str,
        visibility_start_at: str | None,
        visibility_end_at: str | None,
    ) -> None:
        now = self._clock.now_iso()
        with self._storage.write_connection() as connection:
            connection.execute(
                """
                INSERT INTO chart_assets(asset_id, symbol, payload_json, visibility_start_at, visibility_end_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (asset_id, symbol, payload_json, visibility_start_at, visibility_end_at, now, now),
            )
            connection.commit()

    def update(
        self,
        *,
        asset_id: str,
        payload_json: str,
        visibility_start_at: str | None,
        visibility_end_at: str | None,
        expected_version: int | None = None,
    ) -> bool:
        with self._storage.write_connection() as connection:
            if expected_version is None:
                result = connection.execute(
                    """
                    UPDATE chart_assets
                    SET payload_json = ?, visibility_start_at = ?, visibility_end_at = ?, updated_at = ?, version = version + 1
                    WHERE asset_id = ? AND deleted_at IS NULL
                    """,
                    (
                        payload_json,
                        visibility_start_at,
                        visibility_end_at,
                        self._clock.now_iso(),
                        asset_id,
                    ),
                )
            else:
                result = connection.execute(
                    """
                    UPDATE chart_assets
                    SET payload_json = ?, visibility_start_at = ?, visibility_end_at = ?, updated_at = ?, version = version + 1
                    WHERE asset_id = ? AND version = ? AND deleted_at IS NULL
                    """,
                    (
                        payload_json,
                        visibility_start_at,
                        visibility_end_at,
                        self._clock.now_iso(),
                        asset_id,
                        expected_version,
                    ),
                )
            connection.commit()
            return result.rowcount > 0

    def soft_delete(self, asset_id: str) -> bool:
        with self._storage.write_connection() as connection:
            result = connection.execute(
                "UPDATE chart_assets SET deleted_at = ?, updated_at = ?, version = version + 1 "
                "WHERE asset_id = ? AND deleted_at IS NULL",
                (self._clock.now_iso(), self._clock.now_iso(), asset_id),
            )
            connection.commit()
            return result.rowcount > 0

    def restore(self, asset_id: str) -> bool:
        with self._storage.write_connection() as connection:
            result = connection.execute(
                "UPDATE chart_assets SET deleted_at = NULL, updated_at = ?, version = version + 1 "
                "WHERE asset_id = ? AND deleted_at IS NOT NULL",
                (self._clock.now_iso(), asset_id),
            )
            connection.commit()
            return result.rowcount > 0

    def list_preferences(self) -> list[sqlite3.Row]:
        with self._storage.read_connection() as connection:
            return connection.execute(
                "SELECT tool, style_json, updated_at FROM chart_tool_preferences ORDER BY tool ASC"
            ).fetchall()

    def upsert_preference(self, tool: str, style_json: str) -> None:
        with self._storage.write_connection() as connection:
            connection.execute(
                """INSERT INTO chart_tool_preferences(tool, style_json, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(tool) DO UPDATE SET style_json = excluded.style_json, updated_at = excluded.updated_at""",
                (tool, style_json, self._clock.now_iso()),
            )
            connection.commit()
