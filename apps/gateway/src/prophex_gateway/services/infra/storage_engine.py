"""SQLite 连接池、生命周期与运行库 schema 迁移执行。

每线程一条连接（`threading.local`），WAL 模式下读并发；写路径由可重入锁串行化。
连接用弱引用包装追踪，线程退出后自动释放，`close` 在当前线程统一关闭残留连接。
"""

from __future__ import annotations

import sqlite3
import weakref
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from threading import Lock, RLock, local

from prophex_gateway.models.system import MigrationState
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.storage_schema import (
    GATEWAY_MIGRATIONS,
    MigrationRecord,
    bootstrap_migration_table,
    current_version,
    record_migration,
    rotate_pre_migration_backup,
    run_migrations,
    verify_integrity,
)

__all__ = ["StorageEngine"]

_TEMPLATE_LOCK = Lock()
_TEMPLATE_CONN: sqlite3.Connection | None = None
_VACUUM_FREELIST_THRESHOLD = 128


def _clone_fresh_gateway_schema(dest: sqlite3.Connection, schema_name: str) -> None:
    """用进程内只构建一次的内存模板克隆全新空库，避免每次建新库重复落盘执行全部历史 DDL 事务。"""
    global _TEMPLATE_CONN
    with _TEMPLATE_LOCK:
        if _TEMPLATE_CONN is None:
            mem = sqlite3.connect(":memory:", check_same_thread=False)
            mem.row_factory = sqlite3.Row
            mem.execute("PRAGMA foreign_keys = ON")
            bootstrap_migration_table(mem)
            run_migrations(mem, GATEWAY_MIGRATIONS, "gateway", Path(":memory:"), None)
            _TEMPLATE_CONN = mem
        _TEMPLATE_CONN.backup(dest)
    dest.execute("PRAGMA journal_mode = WAL")
    dest.execute("PRAGMA foreign_keys = ON")
    with dest:
        record_migration(dest, schema_name, GATEWAY_MIGRATIONS[-1].version, "applied")


class _TrackedConnection:
    """sqlite3.Connection 的弱引用包装器。

    sqlite3.Connection（C 级类型）不支持 weakref，无法直接放入 WeakSet。
    用本包装器持有连接的强引用；包装器自身可被弱引用。
    `_local.connection` 持有包装器的强引用（线程存活时），`_all_connections` 持有弱引用。
    线程死亡时 threading.local 释放包装器强引用 → 包装器被 GC → 连接被 GC（sqlite3 自动 close）。
    """

    __slots__ = ("conn", "__weakref__")

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn


class StorageEngine:
    """业务库连接与 schema 生命周期；schema 迁移注册表由调用方在初始化时传入。"""

    def __init__(
        self,
        database_file: Path | str,
        *,
        schema_name: str,
        log_service: LogService | None = None,
    ) -> None:
        self._database_file = Path(database_file)
        self._schema_name = schema_name
        self._log_service = log_service
        self._local = local()
        # Some service-level invariants need a read/check/write sequence while
        # repository methods acquire the same guard. A reentrant lock preserves
        # the single-writer contract without opening a check-to-write gap.
        self._write_lock = RLock()
        self._connections_lock = Lock()
        self._all_connections: weakref.WeakSet[_TrackedConnection] = weakref.WeakSet()
        self._initialized = False

    @property
    def database_file(self) -> Path:
        return self._database_file

    def _create_connection(self, *, configure_wal: bool = False) -> sqlite3.Connection:
        # `check_same_thread=False` 不是单连接遗留：退出时 `close` 会遍历别的线程建的连接并在
        # 当前线程里关它们，而 sqlite3 对跨线程使用抛 `ProgrammingError`——那是 `sqlite3.Error`
        # 的子类，会落进 close 的 except 分支：连接不关、WAL 不落盘且现场无日志。`_get_connection`
        # 仍按线程取连接。
        connection = sqlite3.connect(self._database_file, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA foreign_keys = ON")
        if configure_wal:
            connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        connection.execute("PRAGMA temp_store = MEMORY")
        connection.execute("PRAGMA cache_size = -32000")
        return connection

    def _get_connection(self) -> sqlite3.Connection:
        tracked = getattr(self._local, "connection", None)
        if tracked is None:
            if not self._initialized:
                raise RuntimeError("storage connection is not initialized")
            tracked = _TrackedConnection(self._create_connection())
            self._local.connection = tracked
            with self._connections_lock:
                self._all_connections.add(tracked)
        return tracked.conn

    @contextmanager
    def read_connection(self) -> Iterator[sqlite3.Connection]:
        """读操作不加锁，WAL 模式下读并发安全。"""
        yield self._get_connection()

    @contextmanager
    def write_connection(self) -> Iterator[sqlite3.Connection]:
        """写操作加 _write_lock 串行化，避免 SQLite database is locked。

        失败必须回滚：语句抛错后隐式事务还开着，这条连接继续持有 WAL 写锁，
        其他线程的写会被 busy_timeout 卡满 5 秒再报 database is locked——
        而线程是复用的，毒化会随机落到后续任何请求上。"""
        with self._write_lock:
            conn = self._get_connection()
            try:
                yield conn
            except BaseException:
                conn.rollback()
                raise

    def initialize(self, migrations: tuple[MigrationRecord, ...]) -> None:
        self._database_file.parent.mkdir(parents=True, exist_ok=True)
        tracked = _TrackedConnection(self._create_connection(configure_wal=True))
        self._local.connection = tracked
        with self._connections_lock:
            self._all_connections.add(tracked)
        self._initialized = True
        with self._write_lock:
            conn = self._get_connection()
            verify_integrity(conn, self._database_file)
            bootstrap_migration_table(conn)
            # 只在确有待应用迁移时才做大表备份轮转——已是最新 schema 的库每次启动 VACUUM INTO
            # 整库是纯开销。检查移到 bootstrap 之后，否则空库/独立市场库无 migration_state 表。
            # 判据取终版号而不是条数：迁移史允许跳号，且测试会替换注册表。
            cur_ver = current_version(conn, self._schema_name)
            latest_ver = migrations[-1].version
            if cur_ver < latest_ver:
                rotate_pre_migration_backup(conn, self._database_file, self._log_service)
            existing_tables = {
                str(r[0])
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            if (
                cur_ver == 0
                and migrations is GATEWAY_MIGRATIONS
                and existing_tables <= {"migration_state"}
            ):
                _clone_fresh_gateway_schema(conn, self._schema_name)
            else:
                run_migrations(
                    conn,
                    migrations,
                    self._schema_name,
                    self._database_file,
                    self._log_service,
                )
                freelist = int(conn.execute("PRAGMA freelist_count").fetchone()[0])
                if freelist >= _VACUUM_FREELIST_THRESHOLD:
                    conn.commit()
                    conn.execute("VACUUM")
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if self._log_service:
            migration_state = self.get_migration_state()
            self._log_service.info(
                "gateway.storage",
                f"SQLite initialized at {self._database_file} with schema v{migration_state.version}",
            )

    def close(self) -> None:
        with self._write_lock, self._connections_lock:
            for tracked in self._all_connections:
                try:
                    tracked.conn.close()
                except sqlite3.Error as exc:
                    # 退出路径上每个连接都要试完，但关不掉的连接是一个没落的 WAL 与一个
                    # 还开着的句柄，必须留下日志。
                    if self._log_service:
                        self._log_service.warning(
                            "gateway.storage",
                            f"Failed to close a pooled SQLite connection: {type(exc).__name__}: {exc}",
                        )
            self._all_connections.clear()
            self._local = local()
            self._initialized = False

    def is_connected(self) -> bool:
        return self._initialized

    def get_migration_state(self) -> MigrationState:
        with self.read_connection() as conn:
            row = conn.execute(
                """
                SELECT schema_name, version, applied_at, status
                FROM migration_state
                WHERE schema_name = ?
                """,
                (self._schema_name,),
            ).fetchone()
            if row is None:
                raise RuntimeError("migration state not initialized")
            return MigrationState(
                schema_name=str(row["schema_name"]),
                version=int(row["version"]),
                applied_at=datetime.fromisoformat(str(row["applied_at"])),
                status=str(row["status"]),
            )
