"""SQLite 报告列表投影、原子保存/删除与运行期任务清扫辅助。

从 `storage.py` 拆出，使存储层保持在行数预算之内，同时让迁移回填、写路径投影与
分页读路径共用唯一一份报告摘要提取规则。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from prophex_gateway.contracts.generated import (
    ExecutionPlanGrade,
    PlanSetup,
)
from prophex_gateway.models.reports import (
    AnalysisReport,
    ExecutionPlan,
    ReportListItem,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.document_serial import allocate_document_no


def decode_report_payload(payload: str, *, clock: Clock = SYSTEM_CLOCK) -> AnalysisReport:
    """按严格身份规则解码报告原文；缺身份或结构损坏一律抛异常。"""
    raw = json.loads(payload)
    if not isinstance(raw, dict):
        raise ValueError("report payload must be an object")
    if isinstance(raw.get("report"), dict):
        raw = raw["report"]
    now = clock.now()
    for field in ("report_id", "task_id", "symbol", "status"):
        if field not in raw:
            raise ValueError(f"report payload is missing {field}")
    raw.setdefault("output_language", "zh-CN")
    raw.setdefault("created_at", raw.get("updated_at") or now)
    raw.setdefault("updated_at", raw.get("created_at") or now)
    return AnalysisReport.model_validate(raw)


def _selected_plan_summary(
    report: AnalysisReport,
) -> tuple[PlanSetup | None, ExecutionPlanGrade | None]:
    plans = report.execution_plans
    if plans is None:
        return None, None
    chosen: ExecutionPlan | None = None
    if plans.selected_plan:
        pool = [
            *plans.candidates,
            *(p for p in (plans.long_plan, plans.short_plan) if p is not None),
        ]
        chosen = next((item for item in pool if item.plan_id == plans.selected_plan), None)
    if chosen is None:
        if plans.selected_direction == "long":
            chosen = plans.long_plan
        elif plans.selected_direction == "short":
            chosen = plans.short_plan
    if chosen is None:
        return None, None
    return chosen.setup, chosen.grade


def build_report_list_item(report: AnalysisReport) -> ReportListItem:
    setup, grade = _selected_plan_summary(report)
    ruling_state = (
        report.execution_plans.ruling_state if report.execution_plans is not None else None
    )
    return ReportListItem(
        report_id=report.report_id,
        task_id=report.task_id,
        symbol=report.symbol,
        document_no=report.document_no,
        output_language=report.output_language,
        status=report.status,
        created_at=report.created_at,
        updated_at=report.updated_at,
        summary=report.summary,
        data_quality=report.data_quality,
        reference_report_id=(report.reference.report_id if report.reference is not None else None),
        selected_plan_setup=setup,
        selected_plan_grade=grade,
        ruling_state=ruling_state,
    )


def serialize_report_list_item(report: AnalysisReport) -> str:
    return json.dumps(build_report_list_item(report).model_dump(mode="json"), ensure_ascii=True)


def project_report_row_columns(
    payload_json: str, *, clock: Clock = SYSTEM_CLOCK
) -> tuple[str | None, str | None]:
    """从 `payload_json` 提取 `(summary_json, reference_report_id)`；坏载荷返回 `(None, None)`。"""
    try:
        report = decode_report_payload(payload_json, clock=clock)
    except (json.JSONDecodeError, TypeError, ValueError, ValidationError):
        return None, None
    ref_id = report.reference.report_id if report.reference is not None else None
    return serialize_report_list_item(report), ref_id


def reports_table_has_document_no(conn: sqlite3.Connection) -> bool:
    return any(
        str(row[1]) == "document_no"
        for row in conn.execute("PRAGMA table_info(reports)").fetchall()
    )


def read_report_identity(
    conn: sqlite3.Connection, report_id: str
) -> tuple[datetime | None, str | None]:
    """同事务读取已有报告的首建时间与归档编号（不存在时双 None）。"""
    has_doc_no = reports_table_has_document_no(conn)
    sql = (
        "SELECT created_at, document_no FROM reports WHERE report_id = ?"
        if has_doc_no
        else "SELECT created_at FROM reports WHERE report_id = ?"
    )
    row = conn.execute(sql, (report_id,)).fetchone()
    if row is None:
        return None, None
    created_at: datetime | None = None
    try:
        parsed = datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00"))
        created_at = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        created_at = None
    doc_no = str(row["document_no"]) if has_doc_no and row["document_no"] is not None else None
    return created_at, doc_no


def _inject_document_no_into_payload(payload_json: str, document_no: str) -> str:
    try:
        parsed = json.loads(payload_json)
    except (json.JSONDecodeError, TypeError):
        return payload_json
    if not isinstance(parsed, dict):
        return payload_json
    target = parsed["report"] if isinstance(parsed.get("report"), dict) else parsed
    if target.get("document_no") == document_no:
        return payload_json
    target["document_no"] = document_no
    return json.dumps(parsed, ensure_ascii=True)


def upsert_report_in_transaction(
    conn: sqlite3.Connection,
    *,
    report_id: str,
    task_id: str,
    symbol: str,
    status: str,
    payload_json: str,
    inputs_json: str | None = None,
    summary_json: str | None = None,
    reference_report_id: str | None = None,
    document_no: str | None = None,
    created_at_iso: str | None = None,
    updated_at_iso: str | None = None,
    clock: Clock = SYSTEM_CLOCK,
) -> None:
    now = clock.now_iso()
    created_iso = created_at_iso or now
    updated_iso = updated_at_iso or now
    has_doc_no = reports_table_has_document_no(conn)
    resolved_doc_no: str | None = None
    if has_doc_no:
        _, existing_doc_no = read_report_identity(conn, report_id)
        if existing_doc_no is not None:
            resolved_doc_no = existing_doc_no
        elif document_no:
            resolved_doc_no = document_no
        else:
            resolved_doc_no = allocate_document_no(
                conn, doc_kind="TA", created_at_iso=created_iso, clock=clock
            )
        payload_json = _inject_document_no_into_payload(payload_json, resolved_doc_no)
        if summary_json is not None:
            summary_json = _inject_document_no_into_payload(summary_json, resolved_doc_no)
    if summary_json is None or reference_report_id is None:
        projected_summary, projected_ref = project_report_row_columns(payload_json, clock=clock)
        if summary_json is None:
            summary_json = projected_summary
        if reference_report_id is None:
            reference_report_id = projected_ref
    if has_doc_no:
        conn.execute(
            """
            INSERT INTO reports (
                report_id, task_id, symbol, status, payload_json,
                summary_json, reference_report_id, document_no, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(report_id) DO UPDATE SET
              task_id = excluded.task_id,
              symbol = excluded.symbol,
              status = excluded.status,
              payload_json = excluded.payload_json,
              summary_json = excluded.summary_json,
              reference_report_id = excluded.reference_report_id,
              document_no = COALESCE(reports.document_no, excluded.document_no),
              updated_at = excluded.updated_at
            """,
            (
                report_id,
                task_id,
                symbol,
                status,
                payload_json,
                summary_json,
                reference_report_id,
                resolved_doc_no,
                created_iso,
                updated_iso,
            ),
        )
    else:
        conn.execute(
            """
            INSERT INTO reports (
                report_id, task_id, symbol, status, payload_json,
                summary_json, reference_report_id, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(report_id) DO UPDATE SET
              task_id = excluded.task_id,
              symbol = excluded.symbol,
              status = excluded.status,
              payload_json = excluded.payload_json,
              summary_json = excluded.summary_json,
              reference_report_id = excluded.reference_report_id,
              updated_at = excluded.updated_at
            """,
            (
                report_id,
                task_id,
                symbol,
                status,
                payload_json,
                summary_json,
                reference_report_id,
                created_iso,
                updated_iso,
            ),
        )
    if inputs_json is None:
        conn.execute("DELETE FROM report_inputs WHERE report_id = ?", (report_id,))
    else:
        conn.execute(
            """
            INSERT INTO report_inputs
              (report_id, symbol, payload_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(report_id) DO UPDATE SET
              symbol = excluded.symbol,
              payload_json = excluded.payload_json,
              updated_at = excluded.updated_at
            """,
            (report_id, symbol, inputs_json, created_iso, updated_iso),
        )
    has_outcomes = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'report_plan_outcomes'"
        ).fetchone()
        is not None
    )
    if has_outcomes:
        conn.execute("DELETE FROM report_plan_outcomes WHERE report_id = ?", (report_id,))


def get_report_with_neighbors_in_conn(
    conn: sqlite3.Connection,
    report_id: str,
) -> tuple[str, str | None, str | None] | None:
    """读取报告原文及同交易对按 `(updated_at DESC, report_id DESC)` 相邻的可读报告 id。"""
    row = conn.execute(
        "SELECT symbol, updated_at, payload_json FROM reports WHERE report_id = ?",
        (report_id,),
    ).fetchone()
    if row is None:
        return None
    symbol = str(row["symbol"])
    updated_at = str(row["updated_at"])
    payload_json = str(row["payload_json"])
    older_row = conn.execute(
        """
        SELECT report_id FROM reports
        WHERE symbol = ?
          AND summary_json IS NOT NULL
          AND (updated_at < ? OR (updated_at = ? AND report_id < ?))
        ORDER BY updated_at DESC, report_id DESC
        LIMIT 1
        """,
        (symbol, updated_at, updated_at, report_id),
    ).fetchone()
    newer_row = conn.execute(
        """
        SELECT report_id FROM reports
        WHERE symbol = ?
          AND summary_json IS NOT NULL
          AND (updated_at > ? OR (updated_at = ? AND report_id > ?))
        ORDER BY updated_at ASC, report_id ASC
        LIMIT 1
        """,
        (symbol, updated_at, updated_at, report_id),
    ).fetchone()
    return (
        payload_json,
        None if older_row is None else str(older_row["report_id"]),
        None if newer_row is None else str(newer_row["report_id"]),
    )


def list_report_page_in_conn(
    conn: sqlite3.Connection,
    *,
    limit: int,
    offset: int,
    symbol: str | None = None,
) -> tuple[list[tuple[str, str]], int]:
    """基于 `summary_json IS NOT NULL` 单趟分页并返回 `(report_id, summary_json)` 与同口径总数。"""
    where_sql = "WHERE summary_json IS NOT NULL"
    base_params: tuple[Any, ...] = ()
    if symbol:
        where_sql += " AND symbol = ?"
        base_params = (symbol,)
    rows = conn.execute(
        f"""
        SELECT report_id, summary_json, COUNT(*) OVER() AS total_count
        FROM reports
        {where_sql}
        ORDER BY updated_at DESC, report_id DESC
        LIMIT ? OFFSET ?
        """,
        (*base_params, limit, offset),
    ).fetchall()
    if rows:
        return (
            [(str(row["report_id"]), str(row["summary_json"])) for row in rows],
            int(rows[0]["total_count"]),
        )
    if offset <= 0:
        return [], 0
    count_row = conn.execute(
        f"SELECT COUNT(*) AS total_count FROM reports {where_sql}",
        base_params,
    ).fetchone()
    return [], (0 if count_row is None else int(count_row["total_count"]))


def latest_report_conclusions_in_conn(
    conn: sqlite3.Connection,
    *,
    symbols: list[str] | tuple[str, ...],
    statuses: set[str] | None = None,
) -> dict[str, tuple[str | None, datetime]]:
    """单条 SQL 窗口查询按轻量 `summary_json` 提取多个标的的最新完成报告方向与更新时间。"""
    unique = list(dict.fromkeys(sym.strip().upper() for sym in symbols if sym and sym.strip()))
    if not unique:
        return {}
    if statuses is not None and not statuses:
        return {}
    sym_placeholders = ", ".join("?" for _ in unique)
    params: list[object] = list(unique)
    status_clause = ""
    if statuses is not None:
        status_placeholders = ", ".join("?" for _ in statuses)
        status_clause = f"AND status IN ({status_placeholders})"
        params.extend(sorted(statuses))
    rows = conn.execute(
        f"""
        SELECT symbol, updated_at, summary_json
        FROM (
            SELECT
                symbol,
                updated_at,
                summary_json,
                ROW_NUMBER() OVER (
                    PARTITION BY symbol
                    ORDER BY updated_at DESC, report_id DESC
                ) AS rn
            FROM reports
            WHERE symbol IN ({sym_placeholders})
              {status_clause}
              AND summary_json IS NOT NULL
              AND json_valid(summary_json)
        )
        WHERE rn = 1
        """,
        params,
    ).fetchall()
    result: dict[str, tuple[str | None, datetime]] = {}
    for row in rows:
        sym = str(row["symbol"])
        raw_summary = str(row["summary_json"])
        direction: str | None = None
        updated_str = str(row["updated_at"])
        try:
            parsed = json.loads(raw_summary)
        except json.JSONDecodeError:
            continue
        if not isinstance(parsed, dict):
            continue
        summary_obj = parsed.get("summary")
        if isinstance(summary_obj, dict):
            raw_dir = str(summary_obj.get("direction") or "").strip().lower()
            direction = {
                "long": "long",
                "short": "short",
                "偏多": "long",
                "偏空": "short",
            }.get(raw_dir)
        if isinstance(parsed.get("updated_at"), str) and parsed["updated_at"]:
            updated_str = parsed["updated_at"]
        try:
            parsed_dt = datetime.fromisoformat(updated_str.replace("Z", "+00:00"))
            updated_dt = (
                parsed_dt
                if parsed_dt.tzinfo is not None
                else parsed_dt.replace(tzinfo=timezone.utc)
            )
        except ValueError:
            continue
        result[sym] = (direction, updated_dt)
    return result


def latest_report_payload_in_conn(
    conn: sqlite3.Connection,
    *,
    symbol: str,
    statuses: set[str] | None = None,
) -> str | None:
    if statuses is not None:
        if not statuses:
            return None
        placeholders = ", ".join("?" for _ in statuses)
        row = conn.execute(
            f"""
            SELECT payload_json FROM reports
            WHERE symbol = ?
              AND status IN ({placeholders})
              AND summary_json IS NOT NULL
              AND json_valid(payload_json)
            ORDER BY updated_at DESC, report_id DESC
            LIMIT 1
            """,
            (symbol, *statuses),
        ).fetchone()
        return None if row is None else str(row["payload_json"])
    row = conn.execute(
        """
        SELECT payload_json FROM reports
        WHERE symbol = ?
          AND summary_json IS NOT NULL
          AND json_valid(payload_json)
        ORDER BY updated_at DESC, report_id DESC
        LIMIT 1
        """,
        (symbol,),
    ).fetchone()
    return None if row is None else str(row["payload_json"])


def report_is_referenced_in_conn(conn: sqlite3.Connection, report_id: str) -> bool:
    row = conn.execute(
        """
        SELECT 1 FROM reports
        WHERE report_id != ? AND reference_report_id = ?
        LIMIT 1
        """,
        (report_id, report_id),
    ).fetchone()
    return row is not None


def delete_report_in_transaction(
    conn: sqlite3.Connection,
    report_id: str,
    *,
    strict: bool = False,
) -> bool:
    if strict:
        exists = conn.execute(
            "SELECT 1 FROM reports WHERE report_id = ? LIMIT 1",
            (report_id,),
        ).fetchone()
        if exists is None:
            raise KeyError(report_id)
    if report_is_referenced_in_conn(conn, report_id):
        if strict:
            raise ValueError("report_referenced")
        return False
    conn.execute("DELETE FROM report_plan_outcomes WHERE report_id = ?", (report_id,))
    conn.execute("DELETE FROM price_alerts WHERE report_id = ?", (report_id,))
    conn.execute("DELETE FROM report_inputs WHERE report_id = ?", (report_id,))
    conn.execute("DELETE FROM reports WHERE report_id = ?", (report_id,))
    return True


def has_expired_runtime_tasks_in_conn(
    conn: sqlite3.Connection,
    *,
    cutoff_iso: str,
    terminal_queue_order: int = 9999,
) -> bool:
    """只读预检是否存在待清理终态任务或孤儿事件；无事可做时避免空写事务刷新 DB mtime。"""
    expired = conn.execute(
        """
        SELECT 1 FROM runtime_tasks
        WHERE queue_order = ?
          AND julianday(updated_at) < julianday(?)
        LIMIT 1
        """,
        (terminal_queue_order, cutoff_iso),
    ).fetchone()
    if expired is not None:
        return True
    orphan = conn.execute(
        """
        SELECT 1 FROM runtime_task_events
        WHERE julianday(created_at) < julianday(?)
          AND task_id NOT IN (SELECT task_id FROM runtime_tasks)
        LIMIT 1
        """,
        (cutoff_iso,),
    ).fetchone()
    return orphan is not None


def prune_expired_runtime_tasks_in_transaction(
    conn: sqlite3.Connection,
    *,
    cutoff_iso: str,
    terminal_queue_order: int = 9999,
) -> int:
    """清理过期的终态持久化任务与孤儿任务事件。"""
    expired_rows = conn.execute(
        """
        SELECT task_id FROM runtime_tasks
        WHERE queue_order = ?
          AND julianday(updated_at) < julianday(?)
        """,
        (terminal_queue_order, cutoff_iso),
    ).fetchall()
    expired_ids = [str(row["task_id"]) for row in expired_rows]
    if expired_ids:
        placeholders = ", ".join("?" for _ in expired_ids)
        conn.execute(
            f"DELETE FROM runtime_task_events WHERE task_id IN ({placeholders})",
            expired_ids,
        )
        conn.execute(
            f"DELETE FROM runtime_tasks WHERE task_id IN ({placeholders})",
            expired_ids,
        )
    conn.execute(
        """
        DELETE FROM runtime_task_events
        WHERE julianday(created_at) < julianday(?)
          AND task_id NOT IN (SELECT task_id FROM runtime_tasks)
        """,
        (cutoff_iso,),
    )
    return len(expired_ids)


def list_recent_runtime_tasks_in_conn(
    conn: sqlite3.Connection,
    *,
    limit: int,
) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM runtime_tasks ORDER BY updated_at DESC LIMIT ?",
        (max(1, limit),),
    ).fetchall()
