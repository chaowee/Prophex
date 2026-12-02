import sqlite3
import threading
from pathlib import Path
from typing import Final, cast

import pytest

from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_schema import (
    GATEWAY_MIGRATIONS,
    rotate_pre_migration_backup,
)
from prophex_gateway.services.infra.storage_schema_history import _run_script

LATEST_VERSION: Final = GATEWAY_MIGRATIONS[-1].version
"""**终版号从注册表取**，不在测试里抄字面量：抄的那份在下次加迁移后仍然"绿"，却已经在断言一个
新库走不到的版本——那正是"测试自己变旧"而不是"生产变旧"。"""


def test_migration_versions_are_strictly_increasing_and_unique() -> None:
    """迁移版本必须严格递增且无重复——与 `run_migrations` 的运行时守卫同一判据。

    生产路径（`run_migrations`）只在**那一次跑迁移**时才断言递增；这一条把它当成注入无关的
    静态事实来钉：注册表 `GATEWAY_MIGRATIONS` 本身就是错的时，即使某次初始化碰巧没触发
    （例如已是终态、循环里的递增守卫一个都没执行），版本乱序/重复也会被这里抓住。

    这里刻意**不要求连续**（跳号是允许的），所以"终版号"只能取最后一条的 `version`，不能取
    条数——下面 `test_a_registry_with_a_skipped_version...` 就是在钉这个区别。
    """
    versions = [migration.version for migration in GATEWAY_MIGRATIONS]
    assert versions == sorted(versions), f"迁移版本必须升序，got {versions}"
    assert len(set(versions)) == len(versions), f"迁移版本不得重复，got {versions}"
    assert versions[0] == 1, f"迁移应自 v1 起，got {versions}"


def test_schema_migrations_are_current_and_initialization_is_reentrant(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")

    storage.initialize()
    first = storage.get_migration_state()
    storage.initialize()
    second = storage.get_migration_state()

    assert storage.is_connected(), "storage should be connected after initialize"
    assert (first.schema_name, first.version, first.status) == (
        "gateway",
        LATEST_VERSION,
        "applied",
    ), f"first migration state mismatch: {first}"
    assert (second.schema_name, second.version, second.status) == (
        "gateway",
        LATEST_VERSION,
        "applied",
    ), f"second migration state mismatch: {second}"

    storage.close()


def test_pre_migration_backups_rotate_and_keep_three(tmp_path: Path) -> None:
    db_path = tmp_path / "prophex.db"
    storage = SQLiteStorage(db_path)
    storage.initialize()
    storage.close()

    # 备份是"迁移前"产物——首次建库（空库→终版迁移）产一份；
    # 库已最新健康态后重复启动**不再**新增（VACUUM INTO 整库是纯开销，不再是每启行为）。
    for _ in range(3):
        storage.initialize()
        storage.close()
    assert len(list(tmp_path.glob("prophex.db.bak-v*"))) == 1, (
        "最新 schema 的库重复启动不得再产新备份"
    )

    # rotate 本身（迁移前路径）仍保留 3 份轮转语义：
    backup_conn = sqlite3.connect(db_path)
    try:
        for _ in range(4):
            rotate_pre_migration_backup(backup_conn, db_path, None)
    finally:
        backup_conn.close()

    backups = sorted(
        (p for p in tmp_path.glob("prophex.db.bak-v*") if p.is_file()),
        key=lambda p: int(str(p).rsplit(".bak-v", 1)[1]),
    )
    assert [p.name for p in backups] == [
        "prophex.db.bak-v1",
        "prophex.db.bak-v2",
        "prophex.db.bak-v3",
    ], "pre-migration backups should rotate to v1/v2/v3"
    # 备份必须是可打开的 SQLite 库（VACUUM INTO 产物）
    for backup in backups:
        with sqlite3.connect(backup) as conn:
            assert conn.execute("SELECT version FROM migration_state").fetchone()[0] == (
                LATEST_VERSION
            ), f"backup {backup.name} should contain migration_state v{LATEST_VERSION}"

    before_bytes = {p.name: p.read_bytes() for p in backups}

    class _FailingVacuumConn:
        def execute(self, _sql: str) -> object:
            raise sqlite3.OperationalError("simulated disk full during VACUUM INTO")

    with pytest.raises(sqlite3.OperationalError):
        rotate_pre_migration_backup(cast(sqlite3.Connection, _FailingVacuumConn()), db_path, None)

    after_bytes = {p.name: p.read_bytes() for p in tmp_path.glob("prophex.db.bak-v*")}
    assert after_bytes == before_bytes
    assert not (tmp_path / "prophex.db.bak-tmp").exists()


def test_initialize_rejects_corrupt_database_with_recovery_hint(tmp_path: Path) -> None:
    db_path = tmp_path / "prophex.db"
    db_path.write_bytes(b"\x00" * 4096 + b"not a sqlite database" * 100)

    storage = SQLiteStorage(db_path)
    try:
        with pytest.raises((RuntimeError, sqlite3.DatabaseError)) as exc_info:
            storage.initialize()
        assert (
            "quick_check" in str(exc_info.value) or "not a database" in str(exc_info.value).lower()
        ), "corrupt database error should mention quick_check or 'not a database'"
    finally:
        storage.close()


def test_a_registry_with_a_skipped_version_still_gets_its_pre_migration_backup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """备份判据问的是"还落后于**终版号**吗"，不是"落后于条数吗"。

    迁移史允许跳号，所以判据一旦取条数就会在下面这个形状上答错：库里已记到 `LATEST_VERSION`、
    注册表**条数没变**而终版号变成了 v20——"没有待应用迁移"于是让那条 v20 迁移在没有迁移前
    备份的情况下跑掉，而那份备份存在的唯一理由就是有些迁移是破坏性的。
    """
    from prophex_gateway.services.infra.storage_schema import MigrationRecord

    db_path = tmp_path / "prophex.db"
    seeded = SQLiteStorage(db_path)
    try:
        seeded.initialize()
    finally:
        seeded.close()
    with sqlite3.connect(db_path) as conn:
        stored = conn.execute("SELECT version FROM migration_state").fetchone()[0]
    assert stored == LATEST_VERSION, f"用例前提：库先升到终版，got v{stored}"

    gapped = SQLiteStorage._MIGRATIONS[:-1] + (
        MigrationRecord(
            version=LATEST_VERSION + 6, name="gap_marker_noop", apply=lambda _conn: None
        ),
    )
    assert len(gapped) == len(SQLiteStorage._MIGRATIONS), (
        "本用例要的正是「条数没变、终版号变了」那个形状，否则测不到判据的错处"
    )

    for stale in tmp_path.glob("prophex.db.bak-v*"):
        stale.unlink()

    monkeypatch.setattr(SQLiteStorage, "_MIGRATIONS", gapped)
    upgraded = SQLiteStorage(db_path)
    try:
        upgraded.initialize()
        assert upgraded.get_migration_state().version == LATEST_VERSION + 6, (
            "跳号注册表里那条待应用迁移仍应被应用"
        )
    finally:
        upgraded.close()

    assert (tmp_path / "prophex.db.bak-v1").exists(), (
        "注册表跳号时迁移前仍须轮转备份：判据取终版号，不取条数。"
    )


def test_initialize_refuses_a_database_written_by_a_newer_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """库比程序新 → 带着恢复指引拒绝，而不是安静地按错的形状往下写。

    可达路径就是本仓的回滚方式：代码退回外部旧副本、数据目录没跟着退。旧程序此时读不懂新
    schema 写出的行，而它坏的方式离原因很远（读侧 `extra="forbid"` 拒收 → 整行被跳过 →
    图层"自己消失了"）。拒绝启动是可逆的，写坏数据不是。
    """
    db_path = tmp_path / "prophex.db"
    seeded = SQLiteStorage(db_path)
    try:
        seeded.initialize()
    finally:
        seeded.close()

    monkeypatch.setattr(SQLiteStorage, "_MIGRATIONS", SQLiteStorage._MIGRATIONS[:-1])

    older_build = SQLiteStorage(db_path)
    try:
        with pytest.raises(RuntimeError, match="newer than this build understands") as exc_info:
            older_build.initialize()
        assert f"v{LATEST_VERSION}" in str(exc_info.value), "错误应报出数据库自己的版本"
    finally:
        older_build.close()

    with sqlite3.connect(db_path) as conn:
        stored = conn.execute("SELECT version FROM migration_state").fetchone()[0]
    assert stored == LATEST_VERSION, (
        f"拒绝要发生在动手之前：库的版本不该被旧程序改写，got v{stored}"
    )


def test_failed_migration_rolls_back_and_is_recoverable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from prophex_gateway.services.infra.storage_schema import MigrationRecord

    def _failing_migration(conn: sqlite3.Connection) -> None:
        conn.execute("CREATE TABLE partial_migration (id INTEGER PRIMARY KEY)")
        raise sqlite3.OperationalError("injected failure")

    normal_migrations = SQLiteStorage._MIGRATIONS
    monkeypatch.setattr(
        SQLiteStorage,
        "_MIGRATIONS",
        normal_migrations
        + (MigrationRecord(version=99, name="injected_failure", apply=_failing_migration),),
    )

    db_path = tmp_path / "prophex.db"
    storage = SQLiteStorage(db_path)
    try:
        with pytest.raises(sqlite3.OperationalError, match="injected failure"):
            storage.initialize()
        # 失败迁移已回滚：partial_migration 表不应残留
        with sqlite3.connect(db_path) as conn:
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='partial_migration'"
            ).fetchone()
            assert row is None, "failed migration table should not persist (rolled back)"
            version = conn.execute("SELECT version FROM migration_state").fetchone()[0]
            assert version == LATEST_VERSION, (
                f"migration version should stay at {LATEST_VERSION} after rollback, got {version}"
            )
    finally:
        storage.close()

    # 移除注入迁移后重新初始化可恢复
    monkeypatch.setattr(SQLiteStorage, "_MIGRATIONS", normal_migrations)
    recovered = SQLiteStorage(db_path)
    try:
        recovered.initialize()
        assert recovered.get_migration_state().version == LATEST_VERSION, (
            "database should recover to the latest version after removing injected failure"
        )
    finally:
        recovered.close()


def test_a_failure_inside_a_multi_statement_migration_rolls_back_the_whole_script() -> None:
    """`_run_script` 的每一条 DDL 都必须留在调用方那个事务里。

    这是对 `executescript` 的真实回归：它会先提交挂起事务，于是"第一条 DDL 成功、
    第二条失败"会留下半套 schema，而外层 `rollback` 无能为力。
    """
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError):
            _run_script(
                connection,
                """
                CREATE TABLE first_half (id INTEGER PRIMARY KEY);
                CREATE TABLE first_half (id INTEGER PRIMARY KEY);
                """,
            )
        connection.rollback()
        row = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'first_half'"
        ).fetchone()
        assert row is None, "脚本中途失败时，前半段的 DDL 不能留在库里"
    finally:
        connection.close()


def test_concurrent_upserts_and_reads_do_not_lock_or_lose_data(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    errors: list[Exception] = []

    def worker(index: int) -> None:
        try:
            for offset in range(20):
                storage.upsert_settings_payload(
                    f"concurrent-key-{index}",
                    f'{{"value": {index * 1000 + offset}}}',
                )
                storage.get_settings_payload(f"concurrent-key-{index}")
        except Exception as exc:  # pragma: no cover - 失败才会走到
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    for index in range(8):
        payload = storage.get_settings_payload(f"concurrent-key-{index}")
        assert payload is not None
        assert f"{index * 1000 + 19}" in payload
    storage.close()


def test_close_really_closes_a_connection_another_thread_opened(tmp_path: Path) -> None:
    """退出时的 `close` 要在**当前**线程关掉别的线程建的连接——`check_same_thread=False` 是被这件事依赖的。

    判据取"关掉之后还能不能用"，不取"`close` 没抛"：去掉那个参数后跨线程 close 抛
    `ProgrammingError`，而它是 `sqlite3.Error` 的子类，正被 `close` 的 except 分支吞掉——
    连接照旧开着、WAL 照旧没落盘，调用方看不到任何异常（只多一条 warning 日志）。

    工作线程要**停在事件上等主线程关完再退**：线程一死，`threading.local` 就放掉包装器的强引用，
    那条连接会提前离开 `WeakSet`，`close` 根本不会去关它——第一版就是这么写错的（DID NOT RAISE）。
    """
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    opened: list[sqlite3.Connection] = []
    release = threading.Event()
    ready = threading.Event()

    def worker() -> None:
        with storage.read_connection() as connection:
            connection.execute("SELECT 1").fetchall()
            opened.append(connection)
            ready.set()
            release.wait(5)

    thread = threading.Thread(target=worker)
    thread.start()
    assert ready.wait(5), "前提：工作线程已拿到并持有它自己那条连接"

    storage.close()
    release.set()
    thread.join()

    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        opened[0].execute("SELECT 1")
