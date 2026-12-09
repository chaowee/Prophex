"""本机触价提醒（便携版无注册表依赖）的业务库 schema 迁移。"""

from __future__ import annotations

import sqlite3

from prophex_gateway.services.infra.storage_schema_history import _run_script


def _apply_price_alerts_schema(connection: sqlite3.Connection) -> None:
    """v36：新增 `price_alerts` 表，持久化画布图层与报告执行方案的本机触价提醒。"""
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS price_alerts (
            alert_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            source_kind TEXT NOT NULL,
            asset_id TEXT,
            report_id TEXT,
            plan_id TEXT,
            target_role TEXT,
            label TEXT NOT NULL,
            trigger_mode TEXT NOT NULL,
            condition TEXT NOT NULL,
            price_low TEXT NOT NULL,
            price_high TEXT NOT NULL,
            status TEXT NOT NULL,
            acknowledged INTEGER NOT NULL DEFAULT 0,
            last_seen_price TEXT,
            triggered_price TEXT,
            triggered_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_price_alerts_status_symbol
            ON price_alerts(status, symbol);
        CREATE INDEX IF NOT EXISTS idx_price_alerts_asset_id
            ON price_alerts(asset_id)
            WHERE asset_id IS NOT NULL;
        """,
    )


def _apply_price_alerts_soft_delete(connection: sqlite3.Connection) -> None:
    """v39：为 `price_alerts` 追加 `deleted_at` 软删列与按图层恢复索引，支撑撤销画布对象联动恢复为暂停态。"""
    columns = {str(row[1]) for row in connection.execute("PRAGMA table_info(price_alerts)")}
    if "deleted_at" not in columns:
        connection.execute("ALTER TABLE price_alerts ADD COLUMN deleted_at TEXT")
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_price_alerts_asset_deleted
            ON price_alerts(asset_id, deleted_at)
            WHERE asset_id IS NOT NULL
        """
    )
