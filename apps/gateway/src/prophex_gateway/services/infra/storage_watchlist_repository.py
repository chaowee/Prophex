"""自选交易对列表与初始化标记的 SQLite 仓储。"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import StorageConnections
from prophex_gateway.services.infra.storage_tasks import (
    delete_watchlist_symbol_in_conn,
    list_watchlist_rows_in_conn,
    reorder_watchlist_symbols_in_conn,
    seed_watchlist_defaults_in_conn,
    upsert_watchlist_symbol_in_conn,
)

__all__ = ["WatchlistRepository"]


class WatchlistRepository:
    """自选列表读取、默认种子初始化、增删与重排。"""

    def __init__(
        self,
        storage: StorageConnections,
        log_service: LogService | None = None,
        *,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._storage = storage
        self._clock = clock
        self._log_service = log_service

    def list_watchlist_rows(self) -> list[sqlite3.Row]:
        with self._storage.read_connection() as conn:
            return list_watchlist_rows_in_conn(conn)

    def seed_watchlist_defaults(
        self,
        symbols: Sequence[str],
        *,
        marker_key: str,
        marker_payload: str,
    ) -> None:
        with self._storage.write_connection() as conn:
            seeded = seed_watchlist_defaults_in_conn(
                conn,
                symbols,
                marker_key=marker_key,
                marker_payload=marker_payload,
                clock=self._clock,
            )
            conn.commit()
        if self._log_service:
            self._log_service.info(
                "gateway.storage",
                f"Watchlist defaults initialized seeded={seeded} marker={marker_key}",
            )

    def upsert_watchlist_symbol(self, symbol: str, *, max_entries: int | None = None) -> bool:
        with self._storage.write_connection() as conn:
            persisted = upsert_watchlist_symbol_in_conn(
                conn, symbol, max_entries=max_entries, clock=self._clock
            )
            if not persisted:
                return False
            conn.commit()
        if self._log_service:
            self._log_service.info("gateway.storage", f"Watchlist symbol persisted symbol={symbol}")
        return True

    def delete_watchlist_symbol(self, symbol: str) -> None:
        with self._storage.write_connection() as conn:
            delete_watchlist_symbol_in_conn(conn, symbol)
            conn.commit()
        if self._log_service:
            self._log_service.info("gateway.storage", f"Watchlist symbol deleted symbol={symbol}")

    def reorder_watchlist_symbols(self, symbols: Sequence[str]) -> bool:
        with self._storage.write_connection() as conn:
            if not reorder_watchlist_symbols_in_conn(conn, symbols, clock=self._clock):
                return False
            conn.commit()
        if self._log_service:
            self._log_service.info(
                "gateway.storage", f"Watchlist order persisted symbols={len(symbols)}"
            )
        return True
