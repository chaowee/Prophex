"""本机触价提醒（`price_alerts`）的 SQLite 持久化仓库。"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from prophex_gateway.contracts.generated import (
    PriceAlertStatus,
)
from prophex_gateway.models.alerts import (
    MAX_ALERTS_TOTAL,
    PriceAlertCreateRequest,
    PriceAlertResponse,
)
from prophex_gateway.services.alerts.crossing import row_to_alert_model
from prophex_gateway.services.infra.protocols import StorageConnections


class AlertRepository:
    """隔离 `price_alerts` 表的读写、软删与按画布图层恢复 SQL，保持服务层专注监控语义。"""

    def __init__(self, storage: StorageConnections) -> None:
        self._storage = storage

    def list_rows(
        self, *, symbol: str | None = None, status: PriceAlertStatus | None = None
    ) -> list[PriceAlertResponse]:
        clauses = ["deleted_at IS NULL"]
        params: list[object] = []
        if symbol:
            clauses.append("symbol = ?")
            params.append(symbol.upper())
        if status:
            clauses.append("status = ?")
            params.append(status)
        where_sql = " AND ".join(clauses)
        with self._storage.read_connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM price_alerts WHERE {where_sql} ORDER BY created_at DESC, alert_id DESC",
                params,
            ).fetchall()
        return [row_to_alert_model(row) for row in rows]

    def list_armed_rows(self) -> list[PriceAlertResponse]:
        with self._storage.read_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM price_alerts WHERE status = 'armed' AND deleted_at IS NULL"
            ).fetchall()
        return [row_to_alert_model(row) for row in rows]

    def create_or_upsert(
        self,
        *,
        alert_id: str,
        payload: PriceAlertCreateRequest,
        initial_price: str | None,
        now: str,
    ) -> PriceAlertResponse:
        with self._storage.write_connection() as conn:
            existing: sqlite3.Row | None = None
            if payload.source_kind == "canvas_asset" and payload.asset_id:
                existing = conn.execute(
                    """
                    SELECT * FROM price_alerts
                    WHERE source_kind = 'canvas_asset' AND asset_id = ? AND trigger_mode = ?
                      AND deleted_at IS NULL
                    LIMIT 1
                    """,
                    (payload.asset_id, payload.trigger_mode),
                ).fetchone()
            elif payload.source_kind == "report_plan" and payload.report_id and payload.target_role:
                existing = conn.execute(
                    """
                    SELECT * FROM price_alerts
                    WHERE source_kind = 'report_plan' AND report_id = ?
                      AND ((plan_id IS NULL AND ? IS NULL) OR plan_id = ?)
                      AND target_role = ? AND trigger_mode = ? AND deleted_at IS NULL
                    LIMIT 1
                    """,
                    (
                        payload.report_id,
                        payload.plan_id,
                        payload.plan_id,
                        payload.target_role,
                        payload.trigger_mode,
                    ),
                ).fetchone()
            if existing is not None:
                existing_id = str(existing["alert_id"])
                conn.execute(
                    """
                    UPDATE price_alerts
                    SET timeframe = ?, plan_id = ?, label = ?, condition = ?, price_low = ?, price_high = ?,
                        status = 'armed', acknowledged = 0, last_seen_price = ?,
                        triggered_price = NULL, triggered_at = NULL, deleted_at = NULL, updated_at = ?
                    WHERE alert_id = ?
                    """,
                    (
                        payload.timeframe,
                        payload.plan_id,
                        payload.label,
                        payload.condition,
                        payload.price_low,
                        payload.price_high or payload.price_low,
                        initial_price,
                        now,
                        existing_id,
                    ),
                )
                conn.commit()
                updated_row = conn.execute(
                    "SELECT * FROM price_alerts WHERE alert_id = ?", (existing_id,)
                ).fetchone()
                assert updated_row is not None
                return row_to_alert_model(updated_row)

            total = int(
                conn.execute(
                    "SELECT COUNT(*) FROM price_alerts WHERE deleted_at IS NULL"
                ).fetchone()[0]
            )
            if total >= MAX_ALERTS_TOTAL:
                raise ValueError("alert_limit_exceeded")

            conn.execute(
                """
                INSERT INTO price_alerts (
                    alert_id, symbol, timeframe, source_kind, asset_id, report_id, plan_id,
                    target_role, label, trigger_mode, condition, price_low, price_high,
                    status, acknowledged, last_seen_price, triggered_price, triggered_at,
                    created_at, updated_at, deleted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'armed', 0, ?, NULL, NULL, ?, ?, NULL)
                """,
                (
                    alert_id,
                    payload.symbol,
                    payload.timeframe,
                    payload.source_kind,
                    payload.asset_id,
                    payload.report_id,
                    payload.plan_id,
                    payload.target_role,
                    payload.label,
                    payload.trigger_mode,
                    payload.condition,
                    payload.price_low,
                    payload.price_high or payload.price_low,
                    initial_price,
                    now,
                    now,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM price_alerts WHERE alert_id = ?", (alert_id,)
            ).fetchone()
            assert row is not None
            return row_to_alert_model(row)

    def get_symbol(self, alert_id: str) -> str | None:
        with self._storage.read_connection() as conn:
            row = conn.execute(
                "SELECT symbol FROM price_alerts WHERE alert_id = ? AND deleted_at IS NULL",
                (alert_id,),
            ).fetchone()
        return None if row is None else str(row["symbol"])

    def rearm(self, alert_id: str, *, initial_price: str | None, now: str) -> PriceAlertResponse:
        with self._storage.write_connection() as conn:
            row = conn.execute(
                "SELECT alert_id FROM price_alerts WHERE alert_id = ? AND deleted_at IS NULL",
                (alert_id,),
            ).fetchone()
            if row is None:
                raise KeyError(alert_id)
            conn.execute(
                """
                UPDATE price_alerts
                SET status = 'armed', acknowledged = 0, last_seen_price = ?,
                    triggered_price = NULL, triggered_at = NULL, updated_at = ?
                WHERE alert_id = ? AND deleted_at IS NULL
                """,
                (initial_price, now, alert_id),
            )
            conn.commit()
            refreshed = conn.execute(
                "SELECT * FROM price_alerts WHERE alert_id = ?", (alert_id,)
            ).fetchone()
            assert refreshed is not None
            return row_to_alert_model(refreshed)

    def acknowledge(self, alert_id: str, *, now: str) -> PriceAlertResponse:
        with self._storage.write_connection() as conn:
            row = conn.execute(
                "SELECT alert_id FROM price_alerts WHERE alert_id = ? AND deleted_at IS NULL",
                (alert_id,),
            ).fetchone()
            if row is None:
                raise KeyError(alert_id)
            conn.execute(
                """
                UPDATE price_alerts SET acknowledged = 1, updated_at = ?
                WHERE alert_id = ? AND deleted_at IS NULL
                """,
                (now, alert_id),
            )
            conn.commit()
            refreshed = conn.execute(
                "SELECT * FROM price_alerts WHERE alert_id = ?", (alert_id,)
            ).fetchone()
            assert refreshed is not None
            return row_to_alert_model(refreshed)

    def acknowledge_all(self, *, symbol: str | None, now: str) -> int:
        with self._storage.write_connection() as conn:
            if symbol:
                cur = conn.execute(
                    """
                    UPDATE price_alerts
                    SET acknowledged = 1, updated_at = ?
                    WHERE symbol = ? AND deleted_at IS NULL
                      AND status IN ('triggered', 'triggered_offline') AND acknowledged = 0
                    """,
                    (now, symbol.upper()),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE price_alerts
                    SET acknowledged = 1, updated_at = ?
                    WHERE deleted_at IS NULL
                      AND status IN ('triggered', 'triggered_offline') AND acknowledged = 0
                    """,
                    (now,),
                )
            conn.commit()
            return int(cur.rowcount)

    def delete(self, alert_id: str) -> bool:
        with self._storage.write_connection() as conn:
            cur = conn.execute("DELETE FROM price_alerts WHERE alert_id = ?", (alert_id,))
            conn.commit()
            return cur.rowcount > 0

    def soft_delete_by_asset(self, asset_id: str, *, now: str) -> list[str]:
        """画布对象软删时连带软删其绑定提醒，保留历史以便撤销恢复。"""
        with self._storage.write_connection() as conn:
            rows = conn.execute(
                "SELECT alert_id FROM price_alerts WHERE asset_id = ? AND deleted_at IS NULL",
                (asset_id,),
            ).fetchall()
            if not rows:
                return []
            conn.execute(
                """
                UPDATE price_alerts
                SET deleted_at = ?, updated_at = ?
                WHERE asset_id = ? AND deleted_at IS NULL
                """,
                (now, now, asset_id),
            )
            conn.commit()
        return [str(r["alert_id"]) for r in rows]

    def restore_by_asset_paused(self, asset_id: str, *, now: str) -> int:
        """撤销画布删除时恢复关联软删提醒；原 `armed` 提醒转为 `paused` 防止陈旧画线误触发。"""
        with self._storage.write_connection() as conn:
            rows = conn.execute(
                """
                SELECT alert_id, status FROM price_alerts
                WHERE asset_id = ? AND deleted_at IS NOT NULL
                """,
                (asset_id,),
            ).fetchall()
            if not rows:
                return 0
            paused_count = sum(1 for row in rows if str(row["status"]) in ("armed", "paused"))
            conn.execute(
                """
                UPDATE price_alerts
                SET deleted_at = NULL,
                    status = CASE WHEN status = 'armed' THEN 'paused' ELSE status END,
                    updated_at = ?
                WHERE asset_id = ? AND deleted_at IS NOT NULL
                """,
                (now, asset_id),
            )
            conn.commit()
        return paused_count

    def list_asset_vwap_alerts(self, asset_id: str) -> list[tuple[str, str]]:
        with self._storage.read_connection() as conn:
            rows = conn.execute(
                """
                SELECT alert_id, timeframe FROM price_alerts
                WHERE source_kind = 'canvas_asset' AND asset_id = ?
                  AND status IN ('armed', 'paused') AND deleted_at IS NULL
                """,
                (asset_id,),
            ).fetchall()
        return [(str(row["alert_id"]), str(row["timeframe"])) for row in rows]

    def update_vwap_bounds(
        self, updates: Sequence[tuple[str, str, str, str | None, str, str]]
    ) -> None:
        with self._storage.write_connection() as conn:
            conn.executemany(
                """
                UPDATE price_alerts
                SET timeframe = ?, price_low = ?, price_high = ?,
                    last_seen_price = COALESCE(?, last_seen_price),
                    updated_at = ?
                WHERE alert_id = ? AND status IN ('armed', 'paused') AND deleted_at IS NULL
                """,
                updates,
            )
            conn.commit()

    def update_asset_bounds(
        self,
        *,
        asset_id: str,
        low_str: str,
        high_str: str,
        initial_price: str | None,
        now: str,
    ) -> list[str]:
        with self._storage.write_connection() as conn:
            affected = conn.execute(
                """
                SELECT alert_id FROM price_alerts
                WHERE source_kind = 'canvas_asset' AND asset_id = ?
                  AND status IN ('armed', 'paused') AND deleted_at IS NULL
                """,
                (asset_id,),
            ).fetchall()
            if not affected:
                return []
            conn.execute(
                """
                UPDATE price_alerts
                SET price_low = ?, price_high = ?, last_seen_price = COALESCE(?, last_seen_price),
                    updated_at = ?
                WHERE source_kind = 'canvas_asset' AND asset_id = ?
                  AND status IN ('armed', 'paused') AND deleted_at IS NULL
                """,
                (low_str, high_str, initial_price, now, asset_id),
            )
            conn.commit()
        return [str(r["alert_id"]) for r in affected]

    def update_single_price(self, alert_id: str, price_str: str, *, now: str) -> None:
        with self._storage.write_connection() as conn:
            conn.execute(
                """
                UPDATE price_alerts SET price_low = ?, price_high = ?, updated_at = ?
                WHERE alert_id = ? AND deleted_at IS NULL
                """,
                (price_str, price_str, now, alert_id),
            )
            conn.commit()

    def mark_triggered(
        self,
        alert_id: str,
        *,
        status: PriceAlertStatus,
        triggered_price: str,
        now: str,
    ) -> PriceAlertResponse | None:
        with self._storage.write_connection() as conn:
            cur = conn.execute(
                """
                UPDATE price_alerts
                SET status = ?, acknowledged = 0, triggered_price = ?, last_seen_price = ?,
                    triggered_at = ?, updated_at = ?
                WHERE alert_id = ? AND status = 'armed' AND deleted_at IS NULL
                """,
                (status, triggered_price, triggered_price, now, now, alert_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM price_alerts WHERE alert_id = ?", (alert_id,)
            ).fetchone()
            return row_to_alert_model(row) if row is not None else None

    def flush_seen_prices(self, pending: Sequence[tuple[str, str]], *, now: str) -> None:
        with self._storage.write_connection() as conn:
            conn.executemany(
                """
                UPDATE price_alerts SET last_seen_price = ?, updated_at = ?
                WHERE alert_id = ? AND status = 'armed' AND deleted_at IS NULL
                """,
                [(price_str, now, alert_id) for alert_id, price_str in pending],
            )
            conn.commit()
