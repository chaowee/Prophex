"""存量载荷迁移测试的共用夹具：三张最小表 + 插入函数。

迁移只关心这几列；用最小表比拉起完整 `SQLiteStorage` 更能钉住"迁移本身改了什么"。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any, cast


def legacy_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        CREATE TABLE runtime_tasks (
            task_id TEXT PRIMARY KEY,
            request_json TEXT NOT NULL,
            task_json TEXT NOT NULL
        );
        CREATE TABLE reports (
            report_id TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL
        );
        CREATE TABLE report_inputs (
            report_id TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL
        );
        CREATE TABLE ui_preferences (
            preference_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    return connection


def insert_task(
    connection: sqlite3.Connection,
    task_id: str,
    request: Any,
    task: Any,
) -> None:
    connection.execute(
        "INSERT INTO runtime_tasks VALUES (?, ?, ?)",
        (task_id, json.dumps(request), json.dumps(task)),
    )


def insert_report(connection: sqlite3.Connection, report_id: str, payload: Any) -> None:
    connection.execute("INSERT INTO reports VALUES (?, ?)", (report_id, json.dumps(payload)))


def insert_preference(connection: sqlite3.Connection, key: str, payload: Any) -> None:
    connection.execute(
        "INSERT INTO ui_preferences VALUES (?, ?, ?)",
        (key, json.dumps(payload), "2026-01-01T00:00:00+00:00"),
    )


def task_row(connection: sqlite3.Connection, task_id: str) -> sqlite3.Row:
    row = connection.execute(
        "SELECT task_id, request_json, task_json FROM runtime_tasks WHERE task_id = ?",
        (task_id,),
    ).fetchone()
    assert row is not None
    return cast(sqlite3.Row, row)
