"""Chat 会话与只追加事件日志的 SQLite 仓储。"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import StorageConnections
from prophex_gateway.services.infra.storage_chat import (
    append_chat_event_in_conn,
    count_chat_sessions_in_conn,
    delete_chat_session_in_conn,
    find_unknown_chat_event_in_conn,
    get_chat_event_in_conn,
    get_chat_session_in_conn,
    list_chat_event_types_in_conn,
    list_chat_events_in_conn,
    list_chat_sessions_in_conn,
    list_open_turn_session_ids_in_conn,
    max_chat_event_format_version_in_conn,
    max_chat_event_seq_in_conn,
    upsert_chat_session_in_conn,
)

__all__ = ["ChatRepository"]


class ChatRepository:
    """Chat 会话元数据与事件日志的持久化。"""

    def __init__(self, storage: StorageConnections, log_service: LogService | None = None) -> None:
        self._storage = storage
        self._log_service = log_service

    def upsert_chat_session(
        self,
        *,
        session_id: str,
        title: str,
        model: str | None,
        web_enabled: bool,
        created_at: str,
        updated_at: str,
    ) -> None:
        with self._storage.write_connection() as conn:
            upsert_chat_session_in_conn(
                conn,
                session_id=session_id,
                title=title,
                model=model,
                web_enabled=web_enabled,
                created_at=created_at,
                updated_at=updated_at,
            )
            conn.commit()

    def get_chat_session(self, session_id: str) -> sqlite3.Row | None:
        with self._storage.read_connection() as conn:
            return get_chat_session_in_conn(conn, session_id)

    def list_chat_sessions(self, *, limit: int, offset: int) -> list[sqlite3.Row]:
        with self._storage.read_connection() as conn:
            return list_chat_sessions_in_conn(conn, limit=limit, offset=offset)

    def count_chat_sessions(self) -> int:
        with self._storage.read_connection() as conn:
            return count_chat_sessions_in_conn(conn)

    def delete_chat_session(self, session_id: str) -> None:
        with self._storage.write_connection() as conn:
            delete_chat_session_in_conn(conn, session_id)
            conn.commit()
        if self._log_service:
            self._log_service.info(
                "gateway.storage", f"Chat session deleted session_id={session_id}"
            )

    def append_chat_event(
        self,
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
        with self._storage.write_connection() as conn:
            append_chat_event_in_conn(
                conn,
                session_id=session_id,
                seq=seq,
                event_id=event_id,
                event_type=event_type,
                payload_json=payload_json,
                created_at=created_at,
                format_version=format_version,
                ignorable=ignorable,
            )
            conn.commit()

    def list_chat_events(self, session_id: str, after_seq: int = 0) -> list[sqlite3.Row]:
        with self._storage.read_connection() as conn:
            return list_chat_events_in_conn(conn, session_id, after_seq)

    def max_chat_event_seq(self, session_id: str) -> int:
        with self._storage.read_connection() as conn:
            return max_chat_event_seq_in_conn(conn, session_id)

    def list_chat_event_types(self, session_id: str) -> list[sqlite3.Row]:
        with self._storage.read_connection() as conn:
            return list_chat_event_types_in_conn(conn, session_id)

    def get_chat_event(self, session_id: str, seq: int) -> sqlite3.Row | None:
        with self._storage.read_connection() as conn:
            return get_chat_event_in_conn(conn, session_id, seq)

    def max_chat_event_format_version(self, session_id: str | None = None) -> int:
        with self._storage.read_connection() as conn:
            return max_chat_event_format_version_in_conn(conn, session_id)

    def list_open_turn_session_ids(self) -> list[str]:
        with self._storage.read_connection() as conn:
            return list_open_turn_session_ids_in_conn(conn)

    def find_unknown_chat_event(self, known_types: Sequence[str]) -> tuple[str, int, str] | None:
        with self._storage.read_connection() as conn:
            return find_unknown_chat_event_in_conn(conn, known_types)
