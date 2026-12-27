"""报告、输入快照与事后核验缓存的 SQLite 仓储。"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import StorageConnections
from prophex_gateway.services.infra.storage_reports import (
    delete_report_in_transaction,
    get_report_with_neighbors_in_conn,
    latest_report_conclusions_in_conn,
    latest_report_payload_in_conn,
    list_report_page_in_conn,
    report_is_referenced_in_conn,
    upsert_report_in_transaction,
)

__all__ = ["ReportRepository"]


class ReportRepository:
    """报告原文、相邻关系、分页投影与闭盘方案核验缓存的持久化。"""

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

    def upsert_report_payload(
        self,
        *,
        report_id: str,
        task_id: str,
        symbol: str,
        status: str,
        payload_json: str,
        inputs_json: str | None = None,
        summary_json: str | None = None,
        reference_report_id: str | None = None,
    ) -> None:
        with self._storage.write_connection() as conn:
            upsert_report_in_transaction(
                conn,
                report_id=report_id,
                task_id=task_id,
                symbol=symbol,
                status=status,
                payload_json=payload_json,
                inputs_json=inputs_json,
                summary_json=summary_json,
                reference_report_id=reference_report_id,
                clock=self._clock,
            )
            conn.commit()
        if self._log_service:
            self._log_service.info(
                "gateway.storage", f"Report persisted for report_id={report_id} status={status}"
            )

    def get_report_payload(self, report_id: str) -> str | None:
        with self._storage.read_connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM reports WHERE report_id = ?",
                (report_id,),
            ).fetchone()
            return None if row is None else str(row["payload_json"])

    def get_report_with_neighbors(
        self, report_id: str
    ) -> tuple[str, str | None, str | None] | None:
        with self._storage.read_connection() as conn:
            return get_report_with_neighbors_in_conn(conn, report_id)

    def get_report_input(self, report_id: str) -> str | None:
        with self._storage.read_connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM report_inputs WHERE report_id = ?",
                (report_id,),
            ).fetchone()
            return None if row is None else str(row["payload_json"])

    def list_report_page(
        self,
        *,
        limit: int,
        offset: int,
        symbol: str | None = None,
    ) -> tuple[list[tuple[str, str]], int]:
        """按轻量 `summary_json` 列执行单趟 SQL 分页与同口径总数统计。"""
        with self._storage.read_connection() as conn:
            return list_report_page_in_conn(conn, limit=limit, offset=offset, symbol=symbol)

    def latest_report_payload(self, *, symbol: str, statuses: set[str] | None = None) -> str | None:
        """按索引列与 `json_valid` 安全读取该交易对最新一份合格报告原文。"""
        with self._storage.read_connection() as conn:
            return latest_report_payload_in_conn(conn, symbol=symbol, statuses=statuses)

    def latest_report_conclusions(
        self, *, symbols: Sequence[str], statuses: set[str] | None = None
    ) -> dict[str, tuple[str | None, datetime]]:
        """批量读取多个交易对的最新完成报告方向与更新时间（零全量报告解码）。"""
        with self._storage.read_connection() as conn:
            return latest_report_conclusions_in_conn(conn, symbols=list(symbols), statuses=statuses)

    def get_report_plan_outcomes(
        self, report_ids: Sequence[str]
    ) -> dict[tuple[str, str, str], str]:
        """批量读取已持久化的闭盘终态方案核验 JSON。"""
        unique = list(dict.fromkeys(report_ids))
        if not unique:
            return {}
        placeholders = ", ".join("?" for _ in unique)
        with self._storage.read_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT report_id, plan_id, timeframe, payload_json
                FROM report_plan_outcomes
                WHERE report_id IN ({placeholders})
                """,
                unique,
            ).fetchall()
        return {
            (str(row["report_id"]), str(row["plan_id"]), str(row["timeframe"])): str(
                row["payload_json"]
            )
            for row in rows
        }

    def upsert_report_plan_outcomes(self, entries: Sequence[tuple[str, str, str, str]]) -> None:
        """批量写入已终态闭盘方案核验结果（仅当对应报告仍存在时写入，避免并发删除触发外键异常）。"""
        if not entries:
            return
        now = self._clock.now_iso()
        with self._storage.write_connection() as conn:
            conn.executemany(
                """
                INSERT INTO report_plan_outcomes (report_id, plan_id, timeframe, payload_json, created_at)
                SELECT ?, ?, ?, ?, ?
                WHERE EXISTS (SELECT 1 FROM reports WHERE report_id = ?)
                ON CONFLICT(report_id, plan_id, timeframe) DO UPDATE SET
                  payload_json = excluded.payload_json
                """,
                [(rid, pid, tf, payload, now, rid) for rid, pid, tf, payload in entries],
            )
            conn.commit()

    def delete_report_plan_outcomes_for_symbol(self, symbol: str) -> int:
        """清理指定交易对全部报告的事后核验持久化缓存（清空或修复行情库时调用）。"""
        normalized = symbol.strip().upper()
        if not normalized:
            return 0
        with self._storage.write_connection() as conn:
            cursor = conn.execute(
                """
                DELETE FROM report_plan_outcomes
                WHERE report_id IN (SELECT report_id FROM reports WHERE symbol = ?)
                """,
                (normalized,),
            )
            conn.commit()
            return int(cursor.rowcount or 0)

    def delete_report_and_history(self, report_id: str, *, strict: bool = False) -> bool:
        with self._storage.write_connection() as conn:
            deleted = delete_report_in_transaction(conn, report_id, strict=strict)
            if deleted:
                conn.commit()
        if deleted and self._log_service:
            self._log_service.info(
                "gateway.storage", f"Report and history deleted for report_id={report_id}"
            )
        return deleted

    def is_report_referenced(self, report_id: str) -> bool:
        """Whether a later report still references the report."""
        with self._storage.read_connection() as conn:
            return report_is_referenced_in_conn(conn, report_id)
