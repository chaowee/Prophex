from __future__ import annotations

import sqlite3
import weakref
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from threading import Lock, RLock, local

from prophex_gateway._utils import utc_now_iso
from prophex_gateway.models.system import MigrationState
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.storage_reports import (
    delete_report_in_transaction,
    get_report_with_neighbors_in_conn,
    latest_report_payload_in_conn,
    list_recent_runtime_tasks_in_conn,
    list_report_page_in_conn,
    prune_expired_runtime_tasks_in_transaction,
    report_is_referenced_in_conn,
    upsert_report_in_transaction,
)
from prophex_gateway.services.infra.storage_schema import (
    GATEWAY_MIGRATIONS,
    bootstrap_migration_table,
    current_version,
    record_migration,
    rotate_pre_migration_backup,
    run_migrations,
    verify_integrity,
)

__all__ = ["SQLiteStorage"]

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
    _local.connection 持有包装器的强引用（线程存活时），_all_connections 持有弱引用。
    线程死亡时 threading.local 释放包装器强引用 → 包装器被 GC → 连接被 GC（sqlite3 自动 close）。
    """

    __slots__ = ("conn", "__weakref__")

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn


class SQLiteStorage:
    _SCHEMA_NAME = "gateway"
    # 迁移注册表本体在 storage_schema.py（与 _apply_* / runner 同处维护）；
    # 保留类属性以维持 `SQLiteStorage._MIGRATIONS` 的既有访问契约（测试在用）。
    _MIGRATIONS = GATEWAY_MIGRATIONS

    def __init__(self, database_file: Path | str, log_service: LogService | None = None) -> None:
        self._database_file = Path(database_file)
        self._log_service = log_service
        # 原实现用单连接 + 全局 Lock 串行化所有 DB 访问，高并发下吞吐瓶颈。
        # 改为每线程一个连接（threading.local），读操作并发（WAL 模式读不互斥），
        # 写操作用 _write_lock 串行化（避免 database is locked）。
        self._local = local()
        # Some service-level invariants need a read/check/write sequence while
        # repository methods acquire the same guard. A reentrant lock preserves
        # the single-writer contract without opening a check-to-write gap.
        self._write_lock = RLock()
        self._connections_lock = Lock()
        # 原实现为 list，死线程的连接永不释放（仅 close 清理），长期运行 fd 累积。
        # 改用 WeakSet + _TrackedConnection 包装器：_local.connection 持有包装器强引用
        # （线程存活时），线程死亡时 threading.local 自动释放强引用，包装器被 GC，
        # 连接随之被 GC（sqlite3 自动 close），WeakSet 自动移除条目。
        self._all_connections: weakref.WeakSet[_TrackedConnection] = weakref.WeakSet()
        self._initialized = False

    def _create_connection(self) -> sqlite3.Connection:
        # `check_same_thread=False` **不是单连接时代的遗留**，它被 `close` 依赖着：
        # 退出时 `close` 会遍历别的线程建的连接并在**当前**线程里关它们，而 sqlite3 对跨线程使用抛
        # `ProgrammingError`——那是 `sqlite3.Error` 的子类，会正落进 `close` 的 except 分支：
        # 连接不关、WAL 不落盘，而现场什么都看不见。所以这里放行跨线程，`_get_connection` 仍按线程取连接。
        connection = sqlite3.connect(self._database_file, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA busy_timeout = 5000")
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

    def initialize(self) -> None:
        self._database_file.parent.mkdir(parents=True, exist_ok=True)
        tracked = _TrackedConnection(self._create_connection())
        self._local.connection = tracked
        with self._connections_lock:
            self._all_connections.add(tracked)
        self._initialized = True
        with self._write_lock:
            conn = self._get_connection()
            verify_integrity(conn, self._database_file)
            bootstrap_migration_table(conn)
            # 只在确有待应用迁移时才做大表备份轮转——已是最新 schema 的库
            # 每次启动 VACUUM INTO 整库是纯开销。
            # 检查移到 bootstrap 之后，否则空库/独立市场库无 migration_state 表。
            # 判据取 `self._MIGRATIONS[-1].version`（终版号）而不是 `len(...)`（条数），两处错位都在这行：
            # ① 迁移史刻意允许跳号，跳过一次号之后条数就小于终版号——那时"还有迁移要跑"会被答成
            # "没有了"，破坏性迁移将在没有备份的情况下执行（这条判据唯一的用途就是决定要不要备份）；
            # ② 下面真正跑的注册表是 `self._MIGRATIONS`（测试会换掉它），判据不能读另一份。
            cur_ver = current_version(conn, self._SCHEMA_NAME)
            latest_ver = self._MIGRATIONS[-1].version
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
                and self._MIGRATIONS is GATEWAY_MIGRATIONS
                and existing_tables <= {"migration_state"}
            ):
                _clone_fresh_gateway_schema(conn, self._SCHEMA_NAME)
            else:
                run_migrations(
                    conn,
                    self._MIGRATIONS,
                    self._SCHEMA_NAME,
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
        with self._connections_lock:
            for tracked in self._all_connections:
                try:
                    tracked.conn.close()
                except sqlite3.Error as exc:
                    # 仍不抛——退出路径上每个连接都要试完。但"关不掉"不是没事：
                    # 那次跳过的 close 就是一个没落的 WAL 与一个还开着的句柄，现场什么都不留。
                    if self._log_service:
                        self._log_service.warning(
                            "gateway.storage",
                            f"Failed to close a pooled SQLite connection: {type(exc).__name__}: {exc}",
                        )
            self._all_connections.clear()
            self._local = local()
            self._initialized = False

    def is_connected(self) -> bool:
        """暴露公有方法，替代 health.py 直接访问 _connection 私有属性。"""
        return self._initialized

    def get_settings_payload(self, settings_key: str) -> str | None:
        with self.read_connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM settings WHERE settings_key = ?",
                (settings_key,),
            ).fetchone()
            return None if row is None else str(row["payload_json"])

    def upsert_settings_payload(self, settings_key: str, payload_json: str) -> None:
        with self.write_connection() as conn:
            conn.execute(
                """
                INSERT INTO settings (settings_key, payload_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(settings_key) DO UPDATE SET
                  payload_json = excluded.payload_json,
                  updated_at = excluded.updated_at
                """,
                (settings_key, payload_json, utc_now_iso()),
            )
            conn.commit()
        if self._log_service:
            self._log_service.info("gateway.storage", f"Settings persisted for key={settings_key}")

    def get_migration_state(self) -> MigrationState:
        with self.read_connection() as conn:
            row = conn.execute(
                """
                SELECT schema_name, version, applied_at, status
                FROM migration_state
                WHERE schema_name = ?
                """,
                (self._SCHEMA_NAME,),
            ).fetchone()
            if row is None:
                raise RuntimeError("migration state not initialized")
            return MigrationState(
                schema_name=str(row["schema_name"]),
                version=int(row["version"]),
                applied_at=datetime.fromisoformat(str(row["applied_at"])),
                status=str(row["status"]),
            )

    def upsert_report_payload(
        self,
        *,
        report_id: str,
        task_id: str,
        symbol: str,
        status: str,
        payload_json: str,
        inputs_json: str | None = None,
        summary_json: str | None = None,
        reference_report_id: str | None = None,
    ) -> None:
        with self.write_connection() as conn:
            upsert_report_in_transaction(
                conn,
                report_id=report_id,
                task_id=task_id,
                symbol=symbol,
                status=status,
                payload_json=payload_json,
                inputs_json=inputs_json,
                summary_json=summary_json,
                reference_report_id=reference_report_id,
            )
            conn.commit()
        if self._log_service:
            self._log_service.info(
                "gateway.storage", f"Report persisted for report_id={report_id} status={status}"
            )

    def get_report_payload(self, report_id: str) -> str | None:
        with self.read_connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM reports WHERE report_id = ?",
                (report_id,),
            ).fetchone()
            return None if row is None else str(row["payload_json"])

    def get_report_with_neighbors(
        self, report_id: str
    ) -> tuple[str, str | None, str | None] | None:
        with self.read_connection() as conn:
            return get_report_with_neighbors_in_conn(conn, report_id)

    def get_report_input(self, report_id: str) -> str | None:
        with self.read_connection() as conn:
            row = conn.execute(
                "SELECT payload_json FROM report_inputs WHERE report_id = ?",
                (report_id,),
            ).fetchone()
            return None if row is None else str(row["payload_json"])

    def list_report_page(
        self,
        *,
        limit: int,
        offset: int,
        symbol: str | None = None,
    ) -> tuple[list[tuple[str, str]], int]:
        """按轻量 `summary_json` 列执行单趟 SQL 分页与同口径总数统计。"""
        with self.read_connection() as conn:
            return list_report_page_in_conn(conn, limit=limit, offset=offset, symbol=symbol)

    def latest_report_payload(self, *, symbol: str, statuses: set[str] | None = None) -> str | None:
        """按索引列与 `json_valid` 安全读取该交易对最新一份合格报告原文。"""
        with self.read_connection() as conn:
            return latest_report_payload_in_conn(conn, symbol=symbol, statuses=statuses)

    def upsert_runtime_task(
        self,
        *,
        task_id: str,
        request_json: str,
        task_json: str,
        session_json: str,
        queue_order: int,
    ) -> None:
        with self.write_connection() as conn:
            conn.execute(
                """
                INSERT INTO runtime_tasks(task_id, request_json, task_json, session_json, queue_order, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    request_json=excluded.request_json, task_json=excluded.task_json,
                    session_json=excluded.session_json, queue_order=excluded.queue_order,
                    updated_at=excluded.updated_at
                """,
                (task_id, request_json, task_json, session_json, queue_order, utc_now_iso()),
            )
            conn.commit()

    def list_runtime_tasks(self) -> list[sqlite3.Row]:
        with self.read_connection() as conn:
            return conn.execute(
                "SELECT * FROM runtime_tasks ORDER BY queue_order ASC, updated_at ASC"
            ).fetchall()

    def list_recent_runtime_tasks(self, *, limit: int) -> list[sqlite3.Row]:
        with self.read_connection() as conn:
            return list_recent_runtime_tasks_in_conn(conn, limit=limit)

    def prune_expired_runtime_tasks(
        self, cutoff_iso: str, *, terminal_queue_order: int = 9999
    ) -> int:
        with self.write_connection() as conn:
            deleted = prune_expired_runtime_tasks_in_transaction(
                conn, cutoff_iso=cutoff_iso, terminal_queue_order=terminal_queue_order
            )
            conn.commit()
            return deleted

    def append_runtime_task_event(
        self, task_id: str, seq: int, payload_json: str, created_at: str
    ) -> None:
        with self.write_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runtime_task_events(task_id, seq, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (task_id, seq, payload_json, created_at),
            )
            conn.commit()

    def list_runtime_task_events(self, task_id: str, after_seq: int = 0) -> list[str]:
        with self.read_connection() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM runtime_task_events WHERE task_id = ? AND seq > ? ORDER BY seq ASC",
                (task_id, after_seq),
            ).fetchall()
            return [str(row["payload_json"]) for row in rows]

    def max_runtime_task_event_seq(self, task_id: str) -> int:
        with self.read_connection() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM runtime_task_events WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            return int(row["max_seq"])

    def delete_runtime_task(self, task_id: str) -> None:
        with self.write_connection() as conn:
            conn.execute("DELETE FROM runtime_task_events WHERE task_id = ?", (task_id,))
            conn.execute("DELETE FROM runtime_tasks WHERE task_id = ?", (task_id,))
            conn.commit()

    def delete_report_and_history(self, report_id: str, *, strict: bool = False) -> bool:
        with self.write_connection() as conn:
            deleted = delete_report_in_transaction(conn, report_id, strict=strict)
            if deleted:
                conn.commit()
        if deleted and self._log_service:
            self._log_service.info(
                "gateway.storage", f"Report and history deleted for report_id={report_id}"
            )
        return deleted

    def is_report_referenced(self, report_id: str) -> bool:
        """Whether a later report still references the report."""
        with self.read_connection() as conn:
            return report_is_referenced_in_conn(conn, report_id)

    def list_watchlist_rows(self) -> list[sqlite3.Row]:
        with self.read_connection() as conn:
            return conn.execute(
                """
                SELECT symbol, sort_order, created_at, updated_at
                FROM watchlist_symbols
                ORDER BY sort_order ASC, created_at ASC, symbol ASC
                """
            ).fetchall()

    def seed_watchlist_defaults(
        self,
        symbols: Sequence[str],
        *,
        marker_key: str,
        marker_payload: str,
    ) -> None:
        """首次运行播种默认自选，并把 marker 与行放在同一事务里。

        空列表是用户可选的稳定状态，不能靠"表为空"推断首次运行；marker 才是那次
        一次性播种的账。已有行时只补 marker，不追加默认值。
        """
        now = utc_now_iso()
        with self.write_connection() as conn:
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
            conn.commit()
        if self._log_service:
            self._log_service.info(
                "gateway.storage",
                f"Watchlist defaults initialized seeded={count == 0} marker={marker_key}",
            )

    def upsert_watchlist_symbol(self, symbol: str, *, max_entries: int | None = None) -> bool:
        now = utc_now_iso()
        with self.write_connection() as conn:
            row = conn.execute(
                "SELECT symbol FROM watchlist_symbols WHERE symbol = ?",
                (symbol,),
            ).fetchone()
            if row is None:
                if max_entries is not None:
                    count = int(
                        conn.execute("SELECT COUNT(*) FROM watchlist_symbols").fetchone()[0]
                    )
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
            conn.commit()
        if self._log_service:
            self._log_service.info("gateway.storage", f"Watchlist symbol persisted symbol={symbol}")
        return True

    def delete_watchlist_symbol(self, symbol: str) -> None:
        with self.write_connection() as conn:
            conn.execute("DELETE FROM watchlist_symbols WHERE symbol = ?", (symbol,))
            conn.commit()
        if self._log_service:
            self._log_service.info("gateway.storage", f"Watchlist symbol deleted symbol={symbol}")

    def reorder_watchlist_symbols(self, symbols: Sequence[str]) -> bool:
        """按给定顺序重写 `sort_order`；顺序与当前列表不是同一组交易对时返回 False。

        集合校验放在**写锁里**：先读后写若分成两个事务，中间插进来的一次增删会让
        校验与写入看到两张不同的列表。`sort_order` 还有 UNIQUE 约束，直接逐行写成
        目标值会在交换两行时中途撞唯一键；先全部写成互不相同的负数、再写成目标值，
        两步在同一个事务里完成。
        """
        now = utc_now_iso()
        with self.write_connection() as conn:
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
            conn.commit()
        if self._log_service:
            self._log_service.info(
                "gateway.storage", f"Watchlist order persisted symbols={len(symbols)}"
            )
        return True

    @property
    def database_file(self) -> Path:
        return self._database_file

    # --- Chat 会话与事件---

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
        """整行 upsert：改名/换模型/切联网由调用方读改写后整体写入，存储层不做部分更新。"""
        with self.write_connection() as conn:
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
            conn.commit()

    def get_chat_session(self, session_id: str) -> sqlite3.Row | None:
        with self.read_connection() as conn:
            row: sqlite3.Row | None = conn.execute(
                """
                SELECT session_id, title, model, web_enabled, created_at, updated_at
                FROM chat_sessions WHERE session_id = ?
                """,
                (session_id,),
            ).fetchone()
            return row

    def list_chat_sessions(self, *, limit: int, offset: int) -> list[sqlite3.Row]:
        with self.read_connection() as conn:
            return conn.execute(
                """
                SELECT session_id, title, model, web_enabled, created_at, updated_at
                FROM chat_sessions
                ORDER BY updated_at DESC, session_id DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()

    def count_chat_sessions(self) -> int:
        with self.read_connection() as conn:
            row = conn.execute("SELECT COUNT(*) AS total FROM chat_sessions").fetchone()
            return int(row["total"])

    def delete_chat_session(self, session_id: str) -> None:
        """硬删：先删事件再删会话，没有软删除/回收站。"""
        with self.write_connection() as conn:
            conn.execute("DELETE FROM chat_events WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM chat_sessions WHERE session_id = ?", (session_id,))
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
        """追加一条事件。**普通 INSERT**：`(session_id, seq)` 主键冲突当场抛
        `IntegrityError`——事件日志"只追加、seq 单调"由主键守着，不用 OR REPLACE 把它抹平。

        同一事务里把会话行的 `updated_at` 一起盖掉：会话列表按它排序，"来过事件"就该浮上去，
        而这两件事分开写就会有中间态。会话行不存在时 UPDATE 影响 0 行、INSERT 被外键挡下。"""
        with self.write_connection() as conn:
            conn.execute(
                "UPDATE chat_sessions SET updated_at = ? WHERE session_id = ?",
                (created_at, session_id),
            )
            conn.execute(
                """
                INSERT INTO chat_events
                    (session_id, seq, event_id, type, payload_json, created_at, format_version,
                     ignorable)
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
            conn.commit()

    def list_chat_events(self, session_id: str, after_seq: int = 0) -> list[sqlite3.Row]:
        with self.read_connection() as conn:
            return conn.execute(
                """
                SELECT seq, event_id, type, payload_json, created_at, format_version, ignorable
                FROM chat_events
                WHERE session_id = ? AND seq > ?
                ORDER BY seq ASC
                """,
                (session_id, after_seq),
            ).fetchall()

    def max_chat_event_seq(self, session_id: str) -> int:
        with self.read_connection() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS max_seq FROM chat_events WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            return int(row["max_seq"])

    def list_chat_event_types(self, session_id: str) -> list[sqlite3.Row]:
        """只取 `(seq, type, format_version, ignorable)` 的轻量读：启动收口/格式门用。"""
        with self.read_connection() as conn:
            return conn.execute(
                """
                SELECT seq, type, format_version, ignorable
                FROM chat_events WHERE session_id = ? ORDER BY seq ASC
                """,
                (session_id,),
            ).fetchall()

    def get_chat_event(self, session_id: str, seq: int) -> sqlite3.Row | None:
        with self.read_connection() as conn:
            row: sqlite3.Row | None = conn.execute(
                """
                SELECT seq, event_id, type, payload_json, created_at, format_version
                FROM chat_events WHERE session_id = ? AND seq = ?
                """,
                (session_id, seq),
            ).fetchone()
            return row

    def max_chat_event_format_version(self, session_id: str | None = None) -> int:
        with self.read_connection() as conn:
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
