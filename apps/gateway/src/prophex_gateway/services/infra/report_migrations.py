"""报告域 SQLite 迁移（输入快照表、列表摘要投影列、索引与 `payload_json` 同步触发器）。"""

from __future__ import annotations

import sqlite3

from prophex_gateway.services.infra.storage_reports import project_report_row_columns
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
    connection.execute("DROP TRIGGER IF EXISTS trg_reports_payload_sync")
    connection.execute(
        """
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
