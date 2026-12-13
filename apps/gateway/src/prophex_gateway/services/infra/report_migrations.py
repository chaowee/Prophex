"""报告域 SQLite 迁移（输入快照表、列表摘要投影列、索引与 `payload_json` 同步触发器）。"""

from __future__ import annotations

import json
import sqlite3

from prophex_gateway.services.infra.document_serial import (
    allocate_document_no,
    ensure_document_serial_schema,
)
from prophex_gateway.services.infra.storage_reports import (
    project_report_row_columns,
    reports_table_has_document_no,
)
from prophex_gateway.services.infra.storage_schema_history import _run_script


def _apply_report_inputs_schema(connection: sqlite3.Connection) -> None:
    """v21：报告输入快照，一份报告一行；随报告删除，不自动保留。"""
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS report_inputs (
            report_id TEXT PRIMARY KEY,
            symbol TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (report_id) REFERENCES reports(report_id)
        );
        CREATE INDEX IF NOT EXISTS idx_report_inputs_symbol
            ON report_inputs(symbol, updated_at DESC);
        """,
    )


def _apply_report_summary_projection_and_indexes(connection: sqlite3.Connection) -> None:
    """v33：报告列表摘要投影列、接力引用索引与运行期任务更新时间索引。"""
    existing_columns = {
        str(row[1]) for row in connection.execute("PRAGMA table_info(reports)").fetchall()
    }
    if "summary_json" not in existing_columns:
        connection.execute("ALTER TABLE reports ADD COLUMN summary_json TEXT")
    if "reference_report_id" not in existing_columns:
        connection.execute("ALTER TABLE reports ADD COLUMN reference_report_id TEXT")

    rows = connection.execute("SELECT report_id, payload_json FROM reports").fetchall()
    if rows:
        updates = [
            (*project_report_row_columns(str(row["payload_json"])), str(row["report_id"]))
            for row in rows
        ]
        connection.executemany(
            "UPDATE reports SET summary_json = ?, reference_report_id = ? WHERE report_id = ?",
            updates,
        )

    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_reports_updated_at ON reports(updated_at DESC, report_id DESC)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_reports_symbol_updated_at ON reports(symbol, updated_at DESC, report_id DESC)"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_reports_reference_id ON reports(reference_report_id) WHERE reference_report_id IS NOT NULL"
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_runtime_tasks_updated_at ON runtime_tasks(updated_at DESC)"
    )
    _install_reports_payload_sync_trigger(connection)


def _install_reports_payload_sync_trigger(connection: sqlite3.Connection) -> None:
    """确保直接修改 `reports.payload_json` 时同步重算 `reference_report_id` 与 `summary_json`。"""
    doc_no_expr = (
        "COALESCE(json_extract(doc, '$.document_no'), NEW.document_no)"
        if reports_table_has_document_no(connection)
        else "json_extract(doc, '$.document_no')"
    )
    connection.execute("DROP TRIGGER IF EXISTS trg_reports_payload_sync")
    connection.execute(
        f"""
        CREATE TRIGGER trg_reports_payload_sync
        AFTER UPDATE OF payload_json ON reports
        WHEN NEW.summary_json IS OLD.summary_json
        BEGIN
            UPDATE reports
            SET reference_report_id = CASE
                    WHEN json_valid(NEW.payload_json) THEN COALESCE(
                        json_extract(NEW.payload_json, '$.report.reference.report_id'),
                        json_extract(NEW.payload_json, '$.reference.report_id')
                    )
                    ELSE NULL
                END,
                summary_json = (
                    SELECT CASE
                        WHEN doc IS NOT NULL
                         AND json_type(doc) = 'object'
                         AND json_extract(doc, '$.report_id') IS NOT NULL
                         AND json_extract(doc, '$.task_id') IS NOT NULL
                         AND json_extract(doc, '$.symbol') IS NOT NULL
                         AND json_extract(doc, '$.status') IN ('completed', 'partial', 'cancelled')
                        THEN json_object(
                            'report_id', json_extract(doc, '$.report_id'),
                            'task_id', json_extract(doc, '$.task_id'),
                            'symbol', json_extract(doc, '$.symbol'),
                            'document_no', {doc_no_expr},
                            'output_language', CASE
                                WHEN json_extract(doc, '$.output_language') IN ('zh-CN', 'en-US')
                                THEN json_extract(doc, '$.output_language')
                                ELSE 'zh-CN'
                            END,
                            'status', json_extract(doc, '$.status'),
                            'created_at', COALESCE(json_extract(doc, '$.created_at'), NEW.created_at),
                            'updated_at', COALESCE(json_extract(doc, '$.updated_at'), NEW.updated_at),
                            'summary', CASE
                                WHEN json_type(doc, '$.summary') = 'object'
                                THEN json(json_extract(doc, '$.summary'))
                                ELSE NULL
                            END,
                            'data_quality', CASE
                                WHEN json_type(doc, '$.data_quality') = 'object'
                                THEN json(json_extract(doc, '$.data_quality'))
                                ELSE NULL
                            END,
                            'reference_report_id', json_extract(doc, '$.reference.report_id'),
                            'ruling_state', CASE
                                WHEN json_extract(doc, '$.execution_plans.ruling_state') IN ('actionable_selected', 'resting_watch', 'standby')
                                THEN json_extract(doc, '$.execution_plans.ruling_state')
                                ELSE 'standby'
                            END
                        )
                        ELSE NULL
                    END
                    FROM (
                        SELECT CASE
                            WHEN NOT json_valid(NEW.payload_json) THEN NULL
                            WHEN json_type(NEW.payload_json, '$.report') = 'object'
                            THEN json_extract(NEW.payload_json, '$.report')
                            ELSE NEW.payload_json
                        END AS doc
                    )
                )
            WHERE report_id = NEW.report_id;
        END
        """
    )


def _apply_refresh_reports_payload_sync_trigger(connection: sqlite3.Connection) -> None:
    """v34：刷新 `trg_reports_payload_sync`，使直接更新 `payload_json` 时重算 `summary_json`。"""
    rows = connection.execute("SELECT report_id, payload_json FROM reports").fetchall()
    if rows:
        updates = [
            (*project_report_row_columns(str(row["payload_json"])), str(row["report_id"]))
            for row in rows
        ]
        connection.executemany(
            "UPDATE reports SET summary_json = ?, reference_report_id = ? WHERE report_id = ?",
            updates,
        )
    _install_reports_payload_sync_trigger(connection)


def _inject_json_document_no(payload_json: str, document_no: str) -> str:
    try:
        parsed = json.loads(payload_json)
    except (json.JSONDecodeError, TypeError):
        return payload_json
    if not isinstance(parsed, dict):
        return payload_json
    target = parsed["report"] if isinstance(parsed.get("report"), dict) else parsed
    target["document_no"] = document_no
    return json.dumps(parsed, ensure_ascii=True)


def _apply_document_serial_numbers(connection: sqlite3.Connection) -> None:
    """v41：建立报告自动顺序编号计数器表，为战术报告与战略研报加列、建唯一索引并按创建时间顺序回填历史记录。"""
    ensure_document_serial_schema(connection)

    report_cols = {
        str(row[1]) for row in connection.execute("PRAGMA table_info(reports)").fetchall()
    }
    if "document_no" not in report_cols:
        connection.execute("ALTER TABLE reports ADD COLUMN document_no TEXT")
    connection.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_reports_document_no "
        "ON reports(document_no) WHERE document_no IS NOT NULL"
    )

    research_cols = {
        str(row[1])
        for row in connection.execute("PRAGMA table_info(research_documents)").fetchall()
    }
    if research_cols and "document_no" not in research_cols:
        connection.execute("ALTER TABLE research_documents ADD COLUMN document_no TEXT")
    if research_cols:
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_research_documents_document_no "
            "ON research_documents(document_no) WHERE document_no IS NOT NULL"
        )

    _install_reports_payload_sync_trigger(connection)

    report_rows = connection.execute(
        """
        SELECT report_id, payload_json, created_at
        FROM reports
        WHERE document_no IS NULL
        ORDER BY created_at ASC, report_id ASC
        """
    ).fetchall()
    for row in report_rows:
        report_id = str(row["report_id"])
        created_at = str(row["created_at"])
        doc_no = allocate_document_no(connection, doc_kind="TA", created_at_iso=created_at)
        next_payload = _inject_json_document_no(str(row["payload_json"]), doc_no)
        next_summary, next_ref = project_report_row_columns(next_payload)
        connection.execute(
            """
            UPDATE reports
            SET document_no = ?, payload_json = ?, summary_json = ?, reference_report_id = ?
            WHERE report_id = ?
            """,
            (doc_no, next_payload, next_summary, next_ref, report_id),
        )

    if research_cols:
        research_rows = connection.execute(
            """
            SELECT research_id, payload_json, created_at
            FROM research_documents
            WHERE document_no IS NULL
            ORDER BY created_at ASC, research_id ASC
            """
        ).fetchall()
        for row in research_rows:
            research_id = str(row["research_id"])
            created_at = str(row["created_at"])
            doc_no = allocate_document_no(connection, doc_kind="SR", created_at_iso=created_at)
            next_payload = _inject_json_document_no(str(row["payload_json"]), doc_no)
            connection.execute(
                """
                UPDATE research_documents
                SET document_no = ?, payload_json = ?
                WHERE research_id = ?
                """,
                (doc_no, next_payload, research_id),
            )


def _apply_performance_indexes_and_outcome_cache(connection: sqlite3.Connection) -> None:
    """v42：重建带 `report_id DESC` 的报告符号索引、补齐会话/提醒/任务热路径索引、删冗余索引并建终态核验缓存表。"""
    _run_script(
        connection,
        """
        DROP INDEX IF EXISTS idx_reports_symbol_updated_at;
        CREATE INDEX IF NOT EXISTS idx_reports_symbol_updated_at
            ON reports(symbol, updated_at DESC, report_id DESC);

        CREATE INDEX IF NOT EXISTS idx_chat_sessions_updated_at
            ON chat_sessions(updated_at DESC, session_id DESC);

        DROP INDEX IF EXISTS idx_price_alerts_asset_id;
        CREATE INDEX IF NOT EXISTS idx_price_alerts_report_id
            ON price_alerts(report_id)
            WHERE report_id IS NOT NULL;

        CREATE TABLE IF NOT EXISTS report_plan_outcomes (
            report_id TEXT NOT NULL,
            plan_id TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (report_id, plan_id, timeframe),
            FOREIGN KEY (report_id) REFERENCES reports(report_id) ON DELETE CASCADE
        );
        """,
    )
