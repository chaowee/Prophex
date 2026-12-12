"""研究文档、战略基线与报告用户决定便签的 SQLite schema 迁移（v40）。"""

from __future__ import annotations

import sqlite3

from prophex_gateway.services.infra.storage_schema_history import _run_script


def _apply_research_and_decision_schema(connection: sqlite3.Connection) -> None:
    """v40：新增 report_decisions、research_documents 与 strategic_anchors 三张独立表。"""
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS report_decisions (
            report_id TEXT PRIMARY KEY,
            status TEXT NOT NULL CHECK (status IN ('adopted', 'adjusted', 'skipped')),
            note TEXT,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (report_id) REFERENCES reports(report_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_report_decisions_updated_at
            ON report_decisions(updated_at DESC);

        CREATE TABLE IF NOT EXISTS research_documents (
            research_id TEXT PRIMARY KEY,
            lens TEXT NOT NULL,
            symbol TEXT,
            title TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('draft', 'finalized')),
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_research_documents_updated_at
            ON research_documents(updated_at DESC);
        CREATE INDEX IF NOT EXISTS idx_research_documents_symbol_updated_at
            ON research_documents(symbol, updated_at DESC);

        CREATE TABLE IF NOT EXISTS strategic_anchors (
            anchor_id TEXT PRIMARY KEY,
            research_id TEXT NOT NULL,
            symbol TEXT,
            is_active INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1)),
            guardrail_status TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (research_id) REFERENCES research_documents(research_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_strategic_anchors_active_symbol
            ON strategic_anchors(is_active, symbol, updated_at DESC);
        CREATE INDEX IF NOT EXISTS idx_strategic_anchors_research_id
            ON strategic_anchors(research_id);
        """,
    )
