"""按交易对分文件的行情库底层连接池、schema 与行读写。

每个 `<symbol>.db` 自带 `PRAGMA user_version` schema（K 线、覆盖台账、衍生品），
经最多 16 路的 LRU 连接池与按标的锁管理；读路径用只读连接且绝不建空文件，写路径
通过 `write_candles_and_coverage` 在单次事务内原子落盘 K 线、覆盖台账与空段裁剪。
"""

from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
import threading
import time
import weakref
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

from prophex_gateway.services.market_store.candle_codec import (
    CANDLES_V4_DDL,
    decode_candle_num,
    decode_candle_num_optional,
    encode_candle_num,
    encode_candle_num_optional,
    migrate_candles_to_v4_if_needed,
)
from prophex_gateway.services.market_store.coverage import (
    TIMEFRAME_MS,
    merge_covered_span,
)
from prophex_gateway.services.market_store.coverage_facts import UPSERT_COVERAGE_SQL
from prophex_gateway.services.market_store.derivative_tables import DERIVATIVE_TABLES_SQL
from prophex_gateway.services.market_store.store_support import (
    SAFE_SYMBOL_PATTERN,
    CorruptStoreError,
    StoreFileBusyError,
    UnknownStoreError,
)
from prophex_gateway.services.market_store.time_utils import epoch_ms_to_iso, iso_to_epoch_ms

#: 一个交易对在磁盘上的全部文件。长后缀在前只是阅读顺序：`.db-wal` 并不以 `.db` 结尾，
#: 三种后缀互不包含，剥哪一个都不会把旁文件的后缀留在符号里。
_STORE_FILE_SUFFIXES = (".db-wal", ".db-shm", ".db")

#: 本库的 schema 版本，写入每个文件的 `PRAGMA user_version`。
#:
#: - v1：`candles` + `coverage`（跨度、空洞）。
#: - v2：`coverage` 加一列 `earliest_known_epoch`——这个周期**在上游**最早能取到哪一根。
#: 加它是为了让"上游就这么多"成为**可考的事实**：在此之前，"取到的最旧一根"与"上游没有更旧的"
#: 在库里长得一模一样（取数的三种中断都不落任何标记），于是 1w（上游总共约 365 根周线）永远被
#: 判成"数据缺失"，分析被永久拒绝。老文件由 `apply_schema` 里显式的 `ALTER TABLE` 补齐。
#: - v3：`derivative_points` + `derivative_snapshots`（衍生品历史网格序列与最近一次有效采集快照）。
#: - v4：`candles` 升级为 `WITHOUT ROWID` 聚簇表，移除逐行冗余的 `symbol`/`updated_at` 并采用无损紧凑数值编码。
#: - v5：`coverage_upstream_empty`（上游已核实为空的区间）与覆盖台账分表存放——本地缺失与
#:   上游无数据是两个事实，不能互相销账。
MARKET_STORE_SCHEMA_VERSION = 5

_CANDLES_TABLE_SQL = CANDLES_V4_DDL

# 按交易对分文件后 symbol 已经冗余，但仍然写进去：文件被单独搬走或排查时，
# 它自己就能说明装的是哪个交易对。主键因此只用 (timeframe, ts)。
#
# `earliest_known_epoch` 是**上游的边界**，不是库里的边界：它是"这个周期在上游最早能取到哪一根"
# （一次探测学到的事实），与 `covered_from` 分列存放。库里最旧一根只说明"我们取到过这里"，
# 上游还有没有更旧的要另说——两个问题合并成一个数，1w 就会被永远判成"数据缺失"。
# `NULL` 的含义是**还没探测过**，不是"上游没有"（有测试钉住这个区分）。
_COVERAGE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS coverage (
    timeframe TEXT NOT NULL PRIMARY KEY,
    covered_from INTEGER,
    covered_to INTEGER,
    holes TEXT NOT NULL DEFAULT '[]',
    earliest_known_epoch INTEGER,
    updated_at TEXT NOT NULL
);
"""

# 上游已核实为空的区间。与 `coverage.holes` 分开：holes 是"本地没有"，这里是"上游也没有"。
# 本地洞不会因为这里记了一条就消失；声明按这两份事实分别给理由。
_UPSTREAM_EMPTY_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS coverage_upstream_empty (
    timeframe TEXT NOT NULL,
    start_epoch INTEGER NOT NULL,
    end_epoch INTEGER NOT NULL,
    PRIMARY KEY (timeframe, start_epoch, end_epoch)
) WITHOUT ROWID;
"""

_INSERT_CANDLES_SQL = """
INSERT INTO candles
(timeframe, ts, open, high, low, close, volume, quote_volume,
 trade_count, taker_buy_base_volume, taker_buy_quote_volume)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(timeframe, ts) DO UPDATE SET
  open = excluded.open,
  high = excluded.high,
  low = excluded.low,
  close = excluded.close,
  volume = excluded.volume,
  quote_volume = COALESCE(excluded.quote_volume, candles.quote_volume),
  trade_count = COALESCE(excluded.trade_count, candles.trade_count),
  taker_buy_base_volume = COALESCE(
    excluded.taker_buy_base_volume, candles.taker_buy_base_volume
  ),
  taker_buy_quote_volume = COALESCE(
    excluded.taker_buy_quote_volume, candles.taker_buy_quote_volume
  )
"""


def apply_schema(connection: sqlite3.Connection) -> None:
    """幂等地把本库的 schema 建到位（本库自己的迁移集，版本在 `PRAGMA user_version`）。"""
    current = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if current >= MARKET_STORE_SCHEMA_VERSION:
        return
    connection.executescript(
        _CANDLES_TABLE_SQL + _COVERAGE_TABLE_SQL + _UPSTREAM_EMPTY_TABLE_SQL + DERIVATIVE_TABLES_SQL
    )
    _add_missing_columns(connection)
    rebuilt_with_rows = migrate_candles_to_v4_if_needed(connection)
    connection.execute(f"PRAGMA user_version = {MARKET_STORE_SCHEMA_VERSION}")
    connection.commit()
    if rebuilt_with_rows:
        connection.execute("VACUUM")
        with contextlib.suppress(sqlite3.Error):
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def _add_missing_columns(connection: sqlite3.Connection) -> None:
    """把落后版本的老文件补成当前 schema（**新库走到这里是空操作**）。

    `CREATE TABLE IF NOT EXISTS` 对**已经存在**的表一个字都不改，所以给老文件加列只能靠显式
    `ALTER TABLE`：少了这一步，v1 文件升到 v2 之后 `user_version` 说 2、表里却没有那一列，
    此后每条读覆盖的语句都会 `no such column`——而那是**用户真实的行情数据文件**，不能靠重建解决。

    `PRAGMA table_info` 的存在性检查让本函数幂等（列已在就跳过），因此"新库刚建好表"与
    "老库已经升过级"两条路都自然收敛到同一状态，不需要按版本号分支。
    """
    if not _column_exists(connection, "coverage", "earliest_known_epoch"):
        connection.execute("ALTER TABLE coverage ADD COLUMN earliest_known_epoch INTEGER")


def _column_exists(connection: sqlite3.Connection, table: str, column: str) -> bool:
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    return any(str(row[1]) == column for row in rows)


_MAX_POOLED_SYMBOLS = 16
_PERIODIC_CHECKPOINT_WRITES = 200
_PERIODIC_CHECKPOINT_SECONDS = 300.0


class _TrackedSymbolLock:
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
class _PooledSymbolConnection:
    conn: sqlite3.Connection
    lock: threading.RLock = field(default_factory=threading.RLock)
    active_users: int = 0
    evicted: bool = False
    writes_since_checkpoint: int = 0
    last_checkpoint_monotonic: float = field(default_factory=time.monotonic)


class MarketStoreDatabase:
    """`<database_dir>/<symbol>.db` 的连接池、只读安全访问与行读写。

    只管"这个文件里怎么存"，不管"该取哪段"（那是 `fetch` 与 `store` 的事）。写连接按交易对做有界 LRU
    复用并配独立可重入锁；未缓存文件的读路径走 SQLite URI `mode=ro`，从内核层面杜绝读路径误建空库。
    """

    def __init__(
        self,
        database_dir: Path,
        *,
        max_pooled_symbols: int = _MAX_POOLED_SYMBOLS,
        checkpoint_write_interval: int = _PERIODIC_CHECKPOINT_WRITES,
        checkpoint_interval_seconds: float = _PERIODIC_CHECKPOINT_SECONDS,
    ) -> None:
        self._database_dir = Path(database_dir)
        self._max_pooled_symbols = max(1, max_pooled_symbols)
        self._checkpoint_write_interval = max(1, checkpoint_write_interval)
        self._checkpoint_interval_seconds = max(0.0, checkpoint_interval_seconds)
        self._pool_lock = threading.Lock()
        self._pool: OrderedDict[str, _PooledSymbolConnection] = OrderedDict()
        self._symbol_locks: weakref.WeakValueDictionary[str, threading.RLock] = (
            weakref.WeakValueDictionary()
        )
        self._thread_lock_state = threading.local()

    def _raw_symbol_lock(self, symbol: str) -> threading.RLock:
        with self._pool_lock:
            lock = self._symbol_locks.get(symbol)
            if lock is None:
                lock = threading.RLock()
                self._symbol_locks[symbol] = lock
            return lock

    def symbol_lock(self, symbol: str) -> _TrackedSymbolLock:
        raw = self._raw_symbol_lock(symbol)
        return _TrackedSymbolLock(raw, self._thread_lock_state, self._evict_lru_overflow_if_needed)

    def file_for(self, symbol: str) -> Path:
        return self._database_dir / f"{symbol}.db"

    def connect(self, symbol: str) -> sqlite3.Connection:
        """新建一条独立写连接（文件不存在时创建并初始化 schema）。"""
        self._database_dir.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.file_for(symbol), check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = NORMAL")
        connection.execute("PRAGMA temp_store = MEMORY")
        connection.execute("PRAGMA cache_size = -16000")
        apply_schema(connection)
        return connection

    def connect_if_exists(self, symbol: str) -> sqlite3.Connection | None:
        """读路径专用：使用 URI `mode=ro` 打开已有文件，文件不存在返回 `None`（绝不创建空文件）。

        若崩溃遗留未恢复的 `.db-wal` 导致只读模式报 `OperationalError`（如 `SQLITE_READONLY_RECOVERY`），
        在标的锁内使用同样不创建新文件的 `mode=rw` 完成 WAL 恢复与归并，再交付只读连接；
        若文件确实损坏（`mode=rw` 仍抛 `DatabaseError`），记录告警并抛 `CorruptStoreError`。
        """
        path = self.file_for(symbol)
        if not path.is_file():
            return None
        connection, ro_error = self._open_readonly_with_version(path)
        if connection is not None:
            conn, version = connection
            if version >= MARKET_STORE_SCHEMA_VERSION:
                return conn
            conn.close()
            with self.symbol_lock(symbol):
                if not path.is_file():
                    return None
                upgraded = self.connect(symbol)
                self._checkpoint_and_close(upgraded)
                reopened, reopen_err = self._open_readonly_with_version(path)
                if reopened is not None:
                    return reopened[0]
                if not path.is_file():
                    return None
                raise CorruptStoreError(symbol, str(reopen_err or "schema_upgrade_reopen_failed"))
        with self.symbol_lock(symbol):
            if not path.is_file():
                return None
            self._recover_existing_store_locked(symbol, path, ro_error)
            recovered, final_err = self._open_readonly_with_version(path)
            if recovered is not None:
                return recovered[0]
            if not path.is_file():
                return None
            raise CorruptStoreError(symbol, str(final_err or "readonly_reopen_failed"))

    @staticmethod
    def _open_readonly_with_version(
        path: Path,
    ) -> tuple[tuple[sqlite3.Connection, int] | None, sqlite3.DatabaseError | None]:
        try:
            encoded = quote(path.resolve().as_posix(), safe="/:")
            connection = sqlite3.connect(
                f"file:{encoded}?mode=ro",
                uri=True,
                check_same_thread=False,
            )
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA temp_store = MEMORY")
            connection.execute("PRAGMA cache_size = -16000")
            connection.execute("PRAGMA busy_timeout = 5000")
            version = int(connection.execute("PRAGMA user_version").fetchone()[0])
            return (connection, version), None
        except sqlite3.DatabaseError as exc:
            if "connection" in locals():
                connection.close()
            return None, exc

    def _recover_existing_store_locked(
        self, symbol: str, path: Path, prior_error: sqlite3.DatabaseError | None
    ) -> None:
        """在持有 `symbol_lock` 前提下用 `mode=rw`（不建新文件）恢复崩溃残留 WAL 并对齐 schema。"""
        rw_conn: sqlite3.Connection | None = None
        try:
            encoded = quote(path.resolve().as_posix(), safe="/:")
            rw_conn = sqlite3.connect(
                f"file:{encoded}?mode=rw",
                uri=True,
                check_same_thread=False,
            )
            rw_conn.row_factory = sqlite3.Row
            rw_conn.execute("PRAGMA busy_timeout = 5000")
            version = int(rw_conn.execute("PRAGMA user_version").fetchone()[0])
            if version < MARKET_STORE_SCHEMA_VERSION:
                apply_schema(rw_conn)
            self._checkpoint_and_close(rw_conn)
            rw_conn = None
        except sqlite3.DatabaseError as exc:
            if rw_conn is not None:
                rw_conn.close()
            if not path.is_file():
                return
            logging.getLogger(__name__).warning(
                "Market store %s failed recovery (ro_error=%s): %s", path, prior_error, exc
            )
            raise CorruptStoreError(symbol, str(exc)) from exc

    @contextmanager
    def write_session(self, symbol: str) -> Iterator[sqlite3.Connection]:
        raw_lock = self._raw_symbol_lock(symbol)
        sym_lock = self.symbol_lock(symbol)
        with sym_lock:
            to_close: list[sqlite3.Connection] = []
            with self._pool_lock:
                entry = self._pool.get(symbol)
                if entry is not None and not entry.evicted:
                    self._pool.move_to_end(symbol)
                    entry.active_users += 1
                else:
                    entry = None
            if entry is None:
                created = _PooledSymbolConnection(
                    conn=self.connect(symbol), lock=raw_lock, active_users=1
                )
                with self._pool_lock:
                    existing = self._pool.get(symbol)
                    if existing is not None and not existing.evicted:
                        to_close.append(created.conn)
                        self._pool.move_to_end(symbol)
                        existing.active_users += 1
                        entry = existing
                    else:
                        self._pool[symbol] = created
                        entry = created
            for stale_conn in to_close:
                self._checkpoint_and_close(stale_conn)
            succeeded = False
            try:
                yield entry.conn
                succeeded = True
            except BaseException:
                entry.conn.rollback()
                raise
            finally:
                if succeeded and not entry.evicted:
                    self._maybe_periodic_checkpoint_locked(entry)
                close_after: sqlite3.Connection | None = None
                with self._pool_lock:
                    entry.active_users -= 1
                    if entry.evicted and entry.active_users == 0:
                        close_after = entry.conn
                if close_after is not None:
                    self._checkpoint_and_close(close_after)

    def _maybe_periodic_checkpoint_locked(self, entry: _PooledSymbolConnection) -> None:
        """在持有标的锁时对常驻连接做非阻塞 PASSIVE checkpoint，避免高频流写入下 WAL 无限膨胀。"""
        entry.writes_since_checkpoint += 1
        now_mono = time.monotonic()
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

    def _evict_lru_overflow_if_needed(self) -> None:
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
                    self._checkpoint_and_close(close_conn)
            finally:
                victim_lock.release()

    @contextmanager
    def read_session(self, symbol: str) -> Iterator[sqlite3.Connection | None]:
        sym_lock = self.symbol_lock(symbol)
        with sym_lock:
            with self._pool_lock:
                pooled = self._pool.get(symbol)
                if pooled is not None and not pooled.evicted:
                    self._pool.move_to_end(symbol)
                    pooled.active_users += 1
                else:
                    pooled = None
            if pooled is not None:
                try:
                    yield pooled.conn
                finally:
                    close_after: sqlite3.Connection | None = None
                    with self._pool_lock:
                        pooled.active_users -= 1
                        if pooled.evicted and pooled.active_users == 0:
                            close_after = pooled.conn
                    if close_after is not None:
                        self._checkpoint_and_close(close_after)
                return
            connection = self.connect_if_exists(symbol)
            if connection is None:
                yield None
                return
            with closing(connection) as opened:
                yield opened

    @staticmethod
    def _checkpoint_and_close(conn: sqlite3.Connection) -> None:
        with contextlib.suppress(sqlite3.Error):
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()

    def close_symbol(self, symbol: str) -> None:
        close_now: sqlite3.Connection | None = None
        with self._pool_lock:
            entry = self._pool.pop(symbol, None)
            if entry is not None:
                entry.evicted = True
                if entry.active_users == 0:
                    close_now = entry.conn
        if close_now is not None:
            self._checkpoint_and_close(close_now)

    def close_all(self) -> None:
        symbols: list[str]
        with self._pool_lock:
            symbols = list(self._pool.keys())
        for symbol in symbols:
            with self.symbol_lock(symbol):
                self.close_symbol(symbol)

    def read_candles(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[dict[str, object]]:
        """读 [start, end] 的 K 线（闭区间，升序），形状与取数提供者返回的一致。"""
        with self.read_session(symbol) as opened:
            if opened is None:
                return []
            rows = opened.execute(
                """
                SELECT ts, open, high, low, close, volume,
                       quote_volume, trade_count, taker_buy_base_volume, taker_buy_quote_volume
                FROM candles
                WHERE timeframe = ? AND ts BETWEEN ? AND ?
                ORDER BY ts ASC
                """,
                (timeframe, start_epoch, end_epoch),
            ).fetchall()
        return [_row_to_kline(row) for row in rows]

    def read_candles_latest(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int, limit: int
    ) -> list[dict[str, object]]:
        """读 [start, end] 内最新 `limit` 根 K 线（闭区间，按主键倒序限量扫描后升序返回）。"""
        if limit <= 0 or start_epoch > end_epoch:
            return []
        with self.read_session(symbol) as opened:
            if opened is None:
                return []
            rows = opened.execute(
                """
                SELECT ts, open, high, low, close, volume,
                       quote_volume, trade_count, taker_buy_base_volume, taker_buy_quote_volume
                FROM candles
                WHERE timeframe = ? AND ts >= ? AND ts <= ?
                ORDER BY ts DESC
                LIMIT ?
                """,
                (timeframe, start_epoch, end_epoch, limit),
            ).fetchall()
        return [_row_to_kline(row) for row in reversed(rows)]

    def read_candle_timestamps(
        self, symbol: str, timeframe: str, start_epoch: int, end_epoch: int
    ) -> list[int]:
        """仅读 [start, end] 的 K 线开盘时间戳（升序），供缺口判定避免全列编解码。"""
        with self.read_session(symbol) as opened:
            if opened is None:
                return []
            rows = opened.execute(
                "SELECT ts FROM candles WHERE timeframe = ? AND ts BETWEEN ? AND ? ORDER BY ts ASC",
                (timeframe, start_epoch, end_epoch),
            ).fetchall()
        return [int(row[0]) for row in rows]

    def file_bytes(self, symbol: str) -> int | None:
        """主库文件字节数（不含 WAL 旁文件）；文件不存在时返回 `None`。"""
        path = self.file_for(symbol)
        return path.stat().st_size if path.exists() else None

    def _store_paths(self, symbol: str) -> tuple[Path, Path, Path]:
        main = self.file_for(symbol)
        return main, main.with_name(f"{main.name}-wal"), main.with_name(f"{main.name}-shm")

    def store_symbols(self) -> list[str]:
        """扫描目录内主库及残留 WAL/SHM 旁文件对应的全部交易对（绝不创建文件）。"""
        if not self._database_dir.exists():
            return []
        symbols: set[str] = set()
        for path in self._database_dir.iterdir():
            name = path.name
            for suffix in _STORE_FILE_SUFFIXES:
                if name.endswith(suffix):
                    candidate = name[: -len(suffix)]
                    if SAFE_SYMBOL_PATTERN.match(candidate):
                        symbols.add(candidate)
                    break
        return sorted(symbols)

    def store_disk_bytes(self, symbol: str) -> int:
        """交易对实际占盘字节数（主库 + 现有 WAL/SHM 旁文件）。"""
        total = 0
        for path in self._store_paths(symbol):
            try:
                total += path.stat().st_size
            except FileNotFoundError:
                continue
        return total

    def delete_store_files(self, symbol: str) -> int:
        """释放池化连接后严格先删主库再删旁文件；主库占用则抛 `StoreFileBusyError`。"""
        with self.symbol_lock(symbol):
            self.close_symbol(symbol)
            main, wal, shm = self._store_paths(symbol)
            existing = [path for path in (main, wal, shm) if path.exists()]
            if not existing:
                raise UnknownStoreError(symbol)
            reclaimed = 0
            for path in (main, wal, shm):
                try:
                    size = path.stat().st_size
                    path.unlink()
                    reclaimed += size
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    raise StoreFileBusyError(symbol) from exc
            return reclaimed

    @staticmethod
    def _encode_klines(
        timeframe: str, klines: Sequence[Mapping[str, object]]
    ) -> list[tuple[object, ...]]:
        return [
            (
                timeframe,
                iso_to_epoch_ms(str(kline["ts"])),
                encode_candle_num(kline.get("open", "0")),
                encode_candle_num(kline.get("high", "0")),
                encode_candle_num(kline.get("low", "0")),
                encode_candle_num(kline.get("close", "0")),
                encode_candle_num(kline.get("volume", "0")),
                encode_candle_num_optional(kline.get("quote_volume")),
                kline.get("trade_count"),
                encode_candle_num_optional(kline.get("taker_buy_base_volume")),
                encode_candle_num_optional(kline.get("taker_buy_quote_volume")),
            )
            for kline in klines
        ]

    @staticmethod
    def _upsert_coverage_in_conn(
        connection: sqlite3.Connection,
        timeframe: str,
        spans: Sequence[tuple[int, int]],
        updated_at: str,
    ) -> None:
        interval_ms = TIMEFRAME_MS[timeframe]
        row = connection.execute(
            "SELECT covered_from, covered_to, holes FROM coverage WHERE timeframe = ?",
            (timeframe,),
        ).fetchone()
        existing_holes: tuple[tuple[int, int], ...] = ()
        existing_from: int | None = None
        existing_to: int | None = None
        if row is not None:
            existing_from = None if row[0] is None else int(row[0])
            existing_to = None if row[1] is None else int(row[1])
            raw_holes: object = json.loads(str(row[2]))
            if isinstance(raw_holes, list):
                existing_holes = tuple(
                    (int(item[0]), int(item[1]))
                    for item in raw_holes
                    if isinstance(item, (list, tuple)) and len(item) == 2
                )
        covered_from, covered_to, holes = existing_from, existing_to, existing_holes
        for start_epoch, end_epoch in spans:
            covered_from, covered_to, holes = merge_covered_span(
                covered_from, covered_to, holes, start_epoch, end_epoch, interval_ms
            )
        connection.execute(
            UPSERT_COVERAGE_SQL,
            (timeframe, covered_from, covered_to, json.dumps([list(h) for h in holes]), updated_at),
        )

    def insert_candles(
        self,
        symbol: str,
        timeframe: str,
        klines: Sequence[Mapping[str, object]],
        updated_at: str,
    ) -> None:
        """幂等写入一批 K 线（同主键覆盖）。"""
        del updated_at
        values = self._encode_klines(timeframe, klines)
        with self.write_session(symbol) as connection:
            connection.executemany(_INSERT_CANDLES_SQL, values)
            connection.commit()

    def upsert_coverage(
        self,
        symbol: str,
        timeframe: str,
        start_epoch: int,
        end_epoch: int,
        updated_at: str,
    ) -> None:
        """把新写入的区间并进台账（跨度取并集、空洞销账都在 `merge_covered_span` 里）。"""
        with self.write_session(symbol) as connection:
            self._upsert_coverage_in_conn(
                connection, timeframe, [(start_epoch, end_epoch)], updated_at
            )
            connection.commit()

    def write_candles_and_coverage(
        self,
        symbol: str,
        timeframe: str,
        klines: Sequence[Mapping[str, object]],
        spans: Sequence[tuple[int, int]],
        updated_at: str,
        *,
        after_coverage: Callable[[sqlite3.Connection], None] | None = None,
    ) -> None:
        """在单次 SQLite 事务内原子写入 K 线、合并覆盖台账并裁剪上游空段（单次 commit）。"""
        values = self._encode_klines(timeframe, klines)
        with self.write_session(symbol) as connection:
            connection.executemany(_INSERT_CANDLES_SQL, values)
            self._upsert_coverage_in_conn(connection, timeframe, spans, updated_at)
            if after_coverage is not None:
                after_coverage(connection)
            connection.commit()


def _row_to_kline(row: sqlite3.Row) -> dict[str, object]:
    """把库里的紧凑数值行还原成与取数提供者同构的 dict（`ts` 为 ISO 字符串，价格/成交量为规范十进制串）。"""
    return {
        "ts": epoch_ms_to_iso(int(row[0])),
        "open": decode_candle_num(row[1]),
        "high": decode_candle_num(row[2]),
        "low": decode_candle_num(row[3]),
        "close": decode_candle_num(row[4]),
        "volume": decode_candle_num(row[5]),
        "quote_volume": decode_candle_num_optional(row[6]),
        "trade_count": row[7],
        "taker_buy_base_volume": decode_candle_num_optional(row[8]),
        "taker_buy_quote_volume": decode_candle_num_optional(row[9]),
    }
