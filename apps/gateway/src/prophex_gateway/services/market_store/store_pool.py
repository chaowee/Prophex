"""按标的连接池的支撑类型与维护策略：重入锁追踪、LRU 淘汰与周期 checkpoint。"""

from __future__ import annotations

import contextlib
import sqlite3
import threading
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock

__all__ = [
    "ConnectionPoolMaintenance",
    "PooledSymbolConnection",
    "TrackedSymbolLock",
]


class TrackedSymbolLock:
    """按标的细粒度可重入锁：跟踪当前线程持锁深度，仅在完全释放最外层锁后触发 LRU 淘汰。"""

    def __init__(
        self,
        raw_lock: threading.RLock,
        local_state: threading.local,
        on_outer_release: Callable[[], None],
    ) -> None:
        self._raw = raw_lock
        self._local = local_state
        self._on_outer_release = on_outer_release

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        acquired = (
            self._raw.acquire(blocking, timeout) if blocking else self._raw.acquire(blocking=False)
        )
        if acquired:
            self._local.depth = int(getattr(self._local, "depth", 0)) + 1
        return acquired

    def release(self) -> None:
        depth = max(0, int(getattr(self._local, "depth", 0)) - 1)
        self._local.depth = depth
        self._raw.release()
        if depth == 0:
            self._on_outer_release()

    def __enter__(self) -> bool:
        return self.acquire()

    def __exit__(self, *args: object) -> None:
        del args
        self.release()


@dataclass
class PooledSymbolConnection:
    conn: sqlite3.Connection
    lock: threading.RLock = field(default_factory=threading.RLock)
    active_users: int = 0
    evicted: bool = False
    writes_since_checkpoint: int = 0
    last_checkpoint_monotonic: float = field(default_factory=SYSTEM_CLOCK.monotonic)


class ConnectionPoolMaintenance:
    """连接池的周期 checkpoint 与 LRU 淘汰；共享数据库持有的池与锁实例。"""

    def __init__(
        self,
        *,
        pool: OrderedDict[str, PooledSymbolConnection],
        pool_lock: threading.Lock,
        max_pooled_symbols: int,
        checkpoint_write_interval: int,
        checkpoint_interval_seconds: float,
        raw_symbol_lock: Callable[[str], threading.RLock],
        thread_lock_state: threading.local,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._pool = pool
        self._pool_lock = pool_lock
        self._max_pooled_symbols = max_pooled_symbols
        self._checkpoint_write_interval = checkpoint_write_interval
        self._checkpoint_interval_seconds = checkpoint_interval_seconds
        self._raw_symbol_lock = raw_symbol_lock
        self._thread_lock_state = thread_lock_state
        self._clock = clock

    @staticmethod
    def checkpoint_and_close(conn: sqlite3.Connection) -> None:
        with contextlib.suppress(sqlite3.Error):
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()

    def maybe_periodic_checkpoint(self, entry: PooledSymbolConnection) -> None:
        """在持有标的锁时对常驻连接做非阻塞 PASSIVE checkpoint，避免高频流写入下 WAL 无限膨胀。"""
        entry.writes_since_checkpoint += 1
        now_mono = self._clock.monotonic()
        elapsed = now_mono - entry.last_checkpoint_monotonic
        if (
            entry.writes_since_checkpoint < self._checkpoint_write_interval
            and elapsed < self._checkpoint_interval_seconds
        ):
            return
        with contextlib.suppress(sqlite3.Error):
            entry.conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
        entry.writes_since_checkpoint = 0
        entry.last_checkpoint_monotonic = now_mono

    def evict_overflow_if_needed(self) -> None:
        with self._pool_lock:
            if len(self._pool) <= self._max_pooled_symbols:
                return
        self._evict_lru_overflow()

    def _evict_lru_overflow(self) -> None:
        """在未持有任何标的锁时淘汰超出上限的空闲连接；遇到正忙标的跳过而非直接放弃。"""
        if int(getattr(self._thread_lock_state, "depth", 0)) > 0:
            return
        skipped: set[str] = set()
        while True:
            victim_symbol: str | None = None
            with self._pool_lock:
                if len(self._pool) <= self._max_pooled_symbols:
                    return
                for candidate_symbol, candidate_entry in self._pool.items():
                    if (
                        candidate_symbol not in skipped
                        and candidate_entry.active_users == 0
                        and not candidate_entry.evicted
                    ):
                        victim_symbol = candidate_symbol
                        break
                if victim_symbol is None:
                    return
            victim_lock = self._raw_symbol_lock(victim_symbol)
            if not victim_lock.acquire(blocking=False):
                skipped.add(victim_symbol)
                continue
            try:
                close_conn: sqlite3.Connection | None = None
                with self._pool_lock:
                    if len(self._pool) <= self._max_pooled_symbols:
                        return
                    current = self._pool.get(victim_symbol)
                    if current is not None and current.active_users == 0 and not current.evicted:
                        self._pool.pop(victim_symbol, None)
                        current.evicted = True
                        close_conn = current.conn
                if close_conn is not None:
                    self.checkpoint_and_close(close_conn)
            finally:
                victim_lock.release()
