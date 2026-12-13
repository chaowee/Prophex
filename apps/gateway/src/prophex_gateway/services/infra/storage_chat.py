"""SQLite Chat 会话与只追加事件日志的纯连接级 CRUD 辅助。

从 `storage.py` 拆出，与 `storage_reports.py` 保持同等边界：只接收当前事务连接，
连接池与读写锁仍由 `SQLiteStorage` 统一持有。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence


def upsert_chat_session_in_conn(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    title: str,
    model: str | None,
    web_enabled: bool,
    created_at: str,
    updated_at: str,
) -> None:
    conn.execute(
        """
        INSERT INTO chat_sessions
            (session_id, title, model, web_enabled, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(session_id) DO UPDATE SET
          title = excluded.title,
          model = excluded.model,
          web_enabled = excluded.web_enabled,
          updated_at = excluded.updated_at
        """,
        (session_id, title, model, int(web_enabled), created_at, updated_at),
    )


def get_chat_session_in_conn(conn: sqlite3.Connection, session_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        """
        SELECT session_id, title, model, web_enabled, created_at, updated_at
        FROM chat_sessions WHERE session_id = ?
        """,
        (session_id,),
    ).fetchone()
    return row


def list_chat_sessions_in_conn(
    conn: sqlite3.Connection, *, limit: int, offset: int
) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT session_id, title, model, web_enabled, created_at, updated_at
        FROM chat_sessions
        ORDER BY updated_at DESC, session_id DESC
        LIMIT ? OFFSET ?
        """,
        (limit, offset),
    ).fetchall()


def count_chat_sessions_in_conn(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COUNT(*) AS total FROM chat_sessions").fetchone()
    return int(row["total"])


def delete_chat_session_in_conn(conn: sqlite3.Connection, session_id: str) -> None:
    conn.execute("DELETE FROM chat_events WHERE session_id = ?", (session_id,))
    conn.execute("DELETE FROM chat_sessions WHERE session_id = ?", (session_id,))


def append_chat_event_in_conn(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    seq: int,
    event_id: str,
    event_type: str,
    payload_json: str,
    created_at: str,
    format_version: int = 1,
    ignorable: int = 0,
) -> None:
    conn.execute(
        "UPDATE chat_sessions SET updated_at = ? WHERE session_id = ?",
        (created_at, session_id),
    )
    conn.execute(
        """
        INSERT INTO chat_events
            (session_id, seq, event_id, type, payload_json, created_at, format_version, ignorable)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_id,
            seq,
            event_id,
            event_type,
            payload_json,
            created_at,
            format_version,
            ignorable,
        ),
    )


def list_chat_events_in_conn(
    conn: sqlite3.Connection, session_id: str, after_seq: int = 0
) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT seq, event_id, type, payload_json, created_at, format_version, ignorable
        FROM chat_events
        WHERE session_id = ? AND seq > ?
        ORDER BY seq ASC
        """,
        (session_id, after_seq),
    ).fetchall()


def max_chat_event_seq_in_conn(conn: sqlite3.Connection, session_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM chat_events WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    return int(row["max_seq"])


def list_chat_event_types_in_conn(conn: sqlite3.Connection, session_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT seq, type, format_version, ignorable
        FROM chat_events WHERE session_id = ? ORDER BY seq ASC
        """,
        (session_id,),
    ).fetchall()


def get_chat_event_in_conn(
    conn: sqlite3.Connection, session_id: str, seq: int
) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        """
        SELECT seq, event_id, type, payload_json, created_at, format_version
        FROM chat_events WHERE session_id = ? AND seq = ?
        """,
        (session_id, seq),
    ).fetchone()
    return row


def max_chat_event_format_version_in_conn(
    conn: sqlite3.Connection, session_id: str | None = None
) -> int:
    if session_id is None:
        row = conn.execute(
            "SELECT COALESCE(MAX(format_version), 0) AS version FROM chat_events"
        ).fetchone()
    else:
        row = conn.execute(
            """
            SELECT COALESCE(MAX(format_version), 0) AS version
            FROM chat_events WHERE session_id = ?
            """,
            (session_id,),
        ).fetchone()
    return int(row["version"])


def list_open_turn_session_ids_in_conn(conn: sqlite3.Connection) -> list[str]:
    """单条 SQL 筛选存在未闭合 turn（最后一条 `turn/start` 晚于最后一条 `turn/end`）的会话 ID。"""
    rows = conn.execute(
        """
        SELECT s.session_id
        FROM chat_sessions s
        WHERE EXISTS (
            SELECT 1 FROM chat_events e
            WHERE e.session_id = s.session_id
              AND e.type = 'turn/start'
              AND e.seq > COALESCE(
                  (
                      SELECT MAX(e2.seq) FROM chat_events e2
                      WHERE e2.session_id = s.session_id AND e2.type = 'turn/end'
                  ),
                  0
              )
        )
        """
    ).fetchall()
    return [str(row["session_id"]) for row in rows]


def find_unknown_chat_event_in_conn(
    conn: sqlite3.Connection,
    known_types: Sequence[str],
) -> tuple[str, int, str] | None:
    """单条 SQL 检索任意未标记 `ignorable=1` 的未知事件类型，支撑冷启动快速格式门。"""
    unique = tuple(dict.fromkeys(known_types))
    if not unique:
        return None
    placeholders = ", ".join("?" for _ in unique)
    row = conn.execute(
        f"""
        SELECT session_id, seq, type
        FROM chat_events
        WHERE COALESCE(ignorable, 0) = 0
          AND type NOT IN ({placeholders})
        ORDER BY session_id ASC, seq ASC
        LIMIT 1
        """,
        unique,
    ).fetchone()
    if row is None:
        return None
    return (str(row["session_id"]), int(row["seq"]), str(row["type"]))
