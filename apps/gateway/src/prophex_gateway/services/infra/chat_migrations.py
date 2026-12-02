"""Chat 域 SQLite 迁移（会话表、事件日志格式版本、可跳过标记、图片附件与空标题归一）。"""

from __future__ import annotations

import sqlite3

from prophex_gateway.services.infra.storage_schema_history import _run_script


def _apply_chat_sessions_schema(connection: sqlite3.Connection) -> None:
    """v22：Chat 会话与追加事件日志。"""
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS chat_sessions (
            session_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            model TEXT,
            web_enabled INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chat_events (
            session_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            event_id TEXT NOT NULL,
            type TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (session_id, seq),
            FOREIGN KEY (session_id) REFERENCES chat_sessions(session_id)
        );
        """,
    )


def _apply_chat_event_format_version(connection: sqlite3.Connection) -> None:
    """v23：事件日志格式版本。门在读侧：高于当前支持版本的行让投影失败关闭。"""
    columns = {str(row["name"]) for row in connection.execute("PRAGMA table_info(chat_events)")}
    if "format_version" not in columns:
        connection.execute(
            "ALTER TABLE chat_events ADD COLUMN format_version INTEGER NOT NULL DEFAULT 1"
        )


def _apply_chat_events_ignorable(connection: sqlite3.Connection) -> None:
    """v25：未知事件类型的可跳过标记（默认 0 为必读失败关闭，显式标 1 允许旧读侧跳过）。"""
    columns = {str(row["name"]) for row in connection.execute("PRAGMA table_info(chat_events)")}
    if "ignorable" not in columns:
        connection.execute(
            "ALTER TABLE chat_events ADD COLUMN ignorable INTEGER NOT NULL DEFAULT 0"
        )


def _apply_chat_attachments_schema(connection: sqlite3.Connection) -> None:
    """v26：Chat 图片附件元数据表（文件按 sha256 存磁盘）。"""
    _run_script(
        connection,
        """
        CREATE TABLE IF NOT EXISTS chat_attachments (
            attachment_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            mime TEXT NOT NULL,
            width INTEGER NOT NULL,
            height INTEGER NOT NULL,
            bytes INTEGER NOT NULL,
            name TEXT NOT NULL,
            message_id TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (session_id, sha256),
            FOREIGN KEY (session_id) REFERENCES chat_sessions(session_id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_chat_attachments_session
            ON chat_attachments(session_id);
        CREATE INDEX IF NOT EXISTS idx_chat_attachments_sha
            ON chat_attachments(sha256);
        """,
    )


def _apply_chat_untitled_titles(connection: sqlite3.Connection) -> None:
    """v32：未命名会话标题归一为空串哨兵。"""
    connection.execute("UPDATE chat_sessions SET title = '' WHERE title IN ('新会话', '图片')")
