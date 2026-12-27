"""运行期任务与任务事件日志的 SQLite 仓储。"""

from __future__ import annotations

import sqlite3

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.protocols import StorageConnections
from prophex_gateway.services.infra.storage_reports import (
    has_expired_runtime_tasks_in_conn,
    list_recent_runtime_tasks_in_conn,
    prune_expired_runtime_tasks_in_transaction,
)
from prophex_gateway.services.infra.storage_tasks import (
    append_runtime_task_event_in_conn,
    delete_runtime_task_in_conn,
    list_runtime_task_events_in_conn,
    list_runtime_tasks_in_conn,
    max_runtime_task_event_seq_in_conn,
    upsert_runtime_task_in_conn,
)

__all__ = ["RuntimeTaskRepository", "TaskEventRepository"]


class RuntimeTaskRepository:
    """运行期任务快照的持久化、恢复读取与过期清理。"""

    def __init__(self, storage: StorageConnections, *, clock: Clock = SYSTEM_CLOCK) -> None:
        self._storage = storage
        self._clock = clock

    def upsert_runtime_task(
        self,
        *,
        task_id: str,
        request_json: str,
        task_json: str,
        session_json: str,
        queue_order: int,
    ) -> None:
        with self._storage.write_connection() as conn:
            upsert_runtime_task_in_conn(
                conn,
                task_id=task_id,
                request_json=request_json,
                task_json=task_json,
                session_json=session_json,
                queue_order=queue_order,
                clock=self._clock,
            )
            conn.commit()

    def list_runtime_tasks(self) -> list[sqlite3.Row]:
        with self._storage.read_connection() as conn:
            return list_runtime_tasks_in_conn(conn)

    def list_recent_runtime_tasks(self, *, limit: int) -> list[sqlite3.Row]:
        with self._storage.read_connection() as conn:
            return list_recent_runtime_tasks_in_conn(conn, limit=limit)

    def prune_expired_runtime_tasks(
        self, cutoff_iso: str, *, terminal_queue_order: int = 9999
    ) -> int:
        with self._storage.read_connection() as conn:
            if not has_expired_runtime_tasks_in_conn(
                conn, cutoff_iso=cutoff_iso, terminal_queue_order=terminal_queue_order
            ):
                return 0
        with self._storage.write_connection() as conn:
            deleted = prune_expired_runtime_tasks_in_transaction(
                conn, cutoff_iso=cutoff_iso, terminal_queue_order=terminal_queue_order
            )
            conn.commit()
            return deleted

    def delete_runtime_task(self, task_id: str) -> None:
        with self._storage.write_connection() as conn:
            delete_runtime_task_in_conn(conn, task_id)
            conn.commit()


class TaskEventRepository:
    """运行期任务事件日志的追加与按序号读取。"""

    def __init__(self, storage: StorageConnections) -> None:
        self._storage = storage

    def append_runtime_task_event(
        self, task_id: str, seq: int, payload_json: str, created_at: str
    ) -> None:
        with self._storage.write_connection() as conn:
            append_runtime_task_event_in_conn(conn, task_id, seq, payload_json, created_at)
            conn.commit()

    def list_runtime_task_events(self, task_id: str, after_seq: int = 0) -> list[str]:
        with self._storage.read_connection() as conn:
            return list_runtime_task_events_in_conn(conn, task_id, after_seq)

    def max_runtime_task_event_seq(self, task_id: str) -> int:
        with self._storage.read_connection() as conn:
            return max_runtime_task_event_seq_in_conn(conn, task_id)
