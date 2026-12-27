"""SQLite 运行期任务、任务事件与自选表的纯连接级 CRUD 辅助。

从 `storage.py` 拆出，与 `storage_reports.py` / `storage_chat.py` 保持同等边界：
只操作调用方传入的事务连接，锁与连接生命周期仍由 `SQLiteStorage` 统一管理。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock


def upsert_runtime_task_in_conn(
    conn: sqlite3.Connection,
    *,
    task_id: str,
    request_json: str,
    task_json: str,
    session_json: str,
    queue_order: int,
    clock: Clock = SYSTEM_CLOCK,
) -> None:
    conn.execute(
        """
        INSERT INTO runtime_tasks(task_id, request_json, task_json, session_json, queue_order, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(task_id) DO UPDATE SET
            request_json=excluded.request_json, task_json=excluded.task_json,
            session_json=excluded.session_json, queue_order=excluded.queue_order,
            updated_at=excluded.updated_at
        """,
        (task_id, request_json, task_json, session_json, queue_order, clock.now_iso()),
    )


def list_runtime_tasks_in_conn(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM runtime_tasks ORDER BY queue_order ASC, updated_at ASC"
    ).fetchall()


def append_runtime_task_event_in_conn(
    conn: sqlite3.Connection, task_id: str, seq: int, payload_json: str, created_at: str
) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO runtime_task_events(task_id, seq, payload_json, created_at) VALUES (?, ?, ?, ?)",
        (task_id, seq, payload_json, created_at),
    )


def list_runtime_task_events_in_conn(
    conn: sqlite3.Connection, task_id: str, after_seq: int = 0
) -> list[str]:
    rows = conn.execute(
        "SELECT payload_json FROM runtime_task_events WHERE task_id = ? AND seq > ? ORDER BY seq ASC",
        (task_id, after_seq),
    ).fetchall()
    return [str(row["payload_json"]) for row in rows]


def max_runtime_task_event_seq_in_conn(conn: sqlite3.Connection, task_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM runtime_task_events WHERE task_id = ?",
        (task_id,),
    ).fetchone()
    return int(row["max_seq"])


def delete_runtime_task_in_conn(conn: sqlite3.Connection, task_id: str) -> None:
    conn.execute("DELETE FROM runtime_task_events WHERE task_id = ?", (task_id,))
    conn.execute("DELETE FROM runtime_tasks WHERE task_id = ?", (task_id,))


def list_watchlist_rows_in_conn(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT symbol, sort_order, created_at, updated_at
        FROM watchlist_symbols
        ORDER BY sort_order ASC, created_at ASC, symbol ASC
        """
    ).fetchall()


def seed_watchlist_defaults_in_conn(
    conn: sqlite3.Connection,
    symbols: Sequence[str],
    *,
    marker_key: str,
    marker_payload: str,
    clock: Clock = SYSTEM_CLOCK,
) -> bool:
    """返回本次是否实际播种了默认自选行；无论表是否已有行，均写入初始化 marker。"""
    now = clock.now_iso()
    count = int(conn.execute("SELECT COUNT(*) FROM watchlist_symbols").fetchone()[0])
    if count == 0:
        conn.executemany(
            """
            INSERT OR IGNORE INTO watchlist_symbols
              (symbol, sort_order, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            [(symbol, index, now, now) for index, symbol in enumerate(symbols, start=1)],
        )
    conn.execute(
        """
        INSERT INTO settings (settings_key, payload_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(settings_key) DO UPDATE SET
          payload_json = excluded.payload_json,
          updated_at = excluded.updated_at
        """,
        (marker_key, marker_payload, now),
    )
    return count == 0


def upsert_watchlist_symbol_in_conn(
    conn: sqlite3.Connection,
    symbol: str,
    *,
    max_entries: int | None = None,
    clock: Clock = SYSTEM_CLOCK,
) -> bool:
    now = clock.now_iso()
    row = conn.execute(
        "SELECT symbol FROM watchlist_symbols WHERE symbol = ?",
        (symbol,),
    ).fetchone()
    if row is None:
        if max_entries is not None:
            count = int(conn.execute("SELECT COUNT(*) FROM watchlist_symbols").fetchone()[0])
            if count >= max_entries:
                return False
        max_sort_order_row = conn.execute(
            "SELECT MAX(sort_order) AS max_sort_order FROM watchlist_symbols"
        ).fetchone()
        next_sort_order = int(max_sort_order_row["max_sort_order"] or 0) + 1
        conn.execute(
            """
            INSERT INTO watchlist_symbols (symbol, sort_order, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (symbol, next_sort_order, now, now),
        )
    else:
        conn.execute(
            """
            UPDATE watchlist_symbols
            SET updated_at = ?
            WHERE symbol = ?
            """,
            (now, symbol),
        )
    return True


def delete_watchlist_symbol_in_conn(conn: sqlite3.Connection, symbol: str) -> None:
    conn.execute("DELETE FROM watchlist_symbols WHERE symbol = ?", (symbol,))


def reorder_watchlist_symbols_in_conn(
    conn: sqlite3.Connection,
    symbols: Sequence[str],
    *,
    clock: Clock = SYSTEM_CLOCK,
) -> bool:
    """按给定顺序重写 `sort_order`；顺序与当前列表不是同一组交易对时返回 False。"""
    now = clock.now_iso()
    current = {
        str(row["symbol"])
        for row in conn.execute("SELECT symbol FROM watchlist_symbols").fetchall()
    }
    if len(symbols) != len(set(symbols)) or set(symbols) != current:
        return False
    conn.executemany(
        "UPDATE watchlist_symbols SET sort_order = ? WHERE symbol = ?",
        [(-index, symbol) for index, symbol in enumerate(symbols, start=1)],
    )
    conn.executemany(
        "UPDATE watchlist_symbols SET sort_order = ?, updated_at = ? WHERE symbol = ?",
        [(index, now, symbol) for index, symbol in enumerate(symbols, start=1)],
    )
    return True
