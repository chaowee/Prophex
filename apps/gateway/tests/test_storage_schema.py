import json
import sqlite3
import threading
from pathlib import Path
from typing import Final, cast

import pytest

from prophex_gateway.services.infra.retire_migrations import (
    _apply_retire_judgment_profile_fields,
    _apply_retire_trading_profile_fields,
)
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_schema import (
    GATEWAY_MIGRATIONS,
    rotate_pre_migration_backup,
)
from prophex_gateway.services.infra.storage_schema_history import (
    _apply_chart_object_origin_report_index,
    _apply_chart_workspace_schema,
    _apply_drop_market_candles_schema,
    _apply_market_candles_schema,
    _apply_remove_chart_object_groups_schema,
    _apply_restore_v3_backups,
    _run_script,
)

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


def test_restore_v3_backups_migrates_completed_reports_and_history() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    # 构造 v3 滞留现场：reports_bak_v3 / history_entries_bak_v3 + 空 reports/history_entries
    connection.executescript(
        """
        CREATE TABLE reports (
            report_id TEXT PRIMARY KEY,
            task_id TEXT,
            symbol TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('completed', 'partial', 'cancelled')),
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE history_entries (
            entry_id TEXT PRIMARY KEY,
            report_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            direction TEXT,
            summary TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (report_id) REFERENCES reports(report_id)
        );
        CREATE TABLE reports_bak_v3 (
            report_id TEXT PRIMARY KEY, task_id TEXT, symbol TEXT NOT NULL,
            status TEXT NOT NULL, payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE history_entries_bak_v3 (
            entry_id TEXT PRIMARY KEY, report_id TEXT NOT NULL, symbol TEXT NOT NULL,
            direction TEXT, summary TEXT NOT NULL, created_at TEXT NOT NULL
        );
        INSERT INTO reports_bak_v3 VALUES
            ('rpt_completed', 't1', 'BTCUSDT', 'completed', '{}', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00'),
            ('rpt_partial', 't2', 'ETHUSDT', 'partial', '{}', '2026-01-02T00:00:00+00:00', '2026-01-02T00:00:00+00:00'),
            ('rpt_cancelled', 't3', 'SOLUSDT', 'cancelled', '{}', '2026-01-03T00:00:00+00:00', '2026-01-03T00:00:00+00:00'),
            ('rpt_existing', 't4', 'ADAUSDT', 'completed', '{}', '2026-01-04T00:00:00+00:00', '2026-01-04T00:00:00+00:00');
        INSERT INTO reports VALUES
            ('rpt_existing', 't4', 'ADAUSDT', 'completed', '{}', '2026-01-04T00:00:00+00:00', '2026-01-04T00:00:00+00:00');
        INSERT INTO history_entries_bak_v3 VALUES
            ('h1', 'rpt_completed', 'BTCUSDT', 'long', 'sum', '2026-01-01T00:00:00+00:00'),
            ('h2', 'rpt_cancelled', 'SOLUSDT', 'short', 'sum', '2026-01-03T00:00:00+00:00'),
            ('h3', 'rpt_missing', 'DOGEUSDT', 'long', 'sum', '2026-01-05T00:00:00+00:00');
        """
    )

    _apply_restore_v3_backups(connection)

    # 回迁后 completed/partial 已进入 reports，cancelled 被保守跳过
    report_ids = {
        str(row["report_id"]) for row in connection.execute("SELECT report_id FROM reports")
    }
    assert {"rpt_completed", "rpt_partial", "rpt_existing"} <= report_ids, (
        f"回迁后 reports 缺少 expected IDs, got: {report_ids}"
    )
    assert "rpt_cancelled" not in report_ids, "cancelled 行不应被回迁"
    # 冲突行未覆盖（rpt_existing 仍存在且仅一份）
    assert (
        connection.execute(
            "SELECT COUNT(*) FROM reports WHERE report_id = 'rpt_existing'"
        ).fetchone()[0]
        == 1
    ), "rpt_existing 应仅有一份（冲突行未覆盖）"
    # bak 表已归档，避免重复回迁
    tables = {
        str(row["name"])
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert "reports_bak_v3" not in tables, "reports_bak_v3 应已改名归档"
    assert "reports_v3_archived" in tables, "reports_v3_archived 归档表应存在"
    # 历史条目仅回迁 FK 可匹配的（h1 回迁；h2/h3 无对应 reports 不回迁）
    history_ids = {
        str(row["entry_id"]) for row in connection.execute("SELECT entry_id FROM history_entries")
    }
    assert "h1" in history_ids
    assert "h2" not in history_ids
    assert "h3" not in history_ids


def test_chart_workspace_migration_recovers_from_partial_column_addition() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute(
        """CREATE TABLE chart_objects (
            object_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL, group_id TEXT
        )"""
    )

    _apply_chart_workspace_schema(connection)

    columns = {str(row["name"]) for row in connection.execute("PRAGMA table_info(chart_objects)")}
    assert {"group_id", "visibility_start_at", "visibility_end_at"} <= columns
    assert (
        connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'chart_object_groups'"
        ).fetchone()
        is not None
    )


def test_remove_chart_object_groups_migration_drops_table_and_column() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(
        """
        CREATE TABLE chart_objects (
            object_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, payload_json TEXT NOT NULL,
            group_id TEXT, visibility_start_at TEXT, visibility_end_at TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_chart_objects_group_id ON chart_objects(group_id);
        CREATE TABLE chart_object_groups (
            group_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, name TEXT NOT NULL,
            note TEXT, is_visible INTEGER NOT NULL DEFAULT 1, is_locked INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        """
    )

    _apply_remove_chart_object_groups_schema(connection)

    columns = {str(row["name"]) for row in connection.execute("PRAGMA table_info(chart_objects)")}
    assert "group_id" not in columns
    assert {"visibility_start_at", "visibility_end_at"} <= columns
    assert (
        connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'chart_object_groups'"
        ).fetchone()
        is None
    )


def test_retire_trading_profile_fields_migration_drops_only_the_retired_keys() -> None:
    """v17：设置行里的周期/持仓上限被清掉，密钥密文与其余段原样保留。"""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE settings (
            settings_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    payload = {
        "model": {"api_key": "encrypted-ciphertext", "model": "deepseek-flash"},
        "system": {"language": "zh-CN"},
        "workflow_defaults": {"queue_timeout_seconds": 90},
        "trading_profile": {
            "primary_timeframe": "1d",
            "reference_timeframes": ["1w", "4h"],
            "max_positions": 2,
            "setups": ["range_lower_pullback"],
            "entry_trigger": "close_confirmation",
            "divergence_lowers_conviction": True,
            "risk_per_trade_percent": "2.5",
        },
        "diagnostics": {"include_logs": True},
    }
    connection.execute(
        "INSERT INTO settings VALUES ('global', ?, '2026-01-01T00:00:00+00:00')",
        (json.dumps(payload),),
    )

    _apply_retire_trading_profile_fields(connection)

    row = connection.execute(
        "SELECT payload_json FROM settings WHERE settings_key = 'global'"
    ).fetchone()
    stored = json.loads(str(row["payload_json"]))
    assert set(stored["trading_profile"]) == {
        "setups",
        "entry_trigger",
        "divergence_lowers_conviction",
        "risk_per_trade_percent",
    }
    assert stored["trading_profile"]["risk_per_trade_percent"] == "2.5"
    # 同一行里的其余段一个字节都不该被动到（尤其是加密密钥的唯一副本）。
    assert stored["model"]["api_key"] == "encrypted-ciphertext"
    assert stored["system"]["language"] == "zh-CN"
    assert stored["workflow_defaults"]["queue_timeout_seconds"] == 90
    assert stored["diagnostics"]["include_logs"] is True

    # 幂等：再跑一次不应抛错或改动形状。
    _apply_retire_trading_profile_fields(connection)
    again = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert again["trading_profile"] == stored["trading_profile"]


def test_retire_trading_profile_fields_migration_skips_malformed_or_missing_rows() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE settings (
            settings_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )

    # 没有行、坏 JSON、没有档案段：三种都直接跳过，迁移不能让启动失败。
    _apply_retire_trading_profile_fields(connection)
    connection.execute("INSERT INTO settings VALUES ('global', '{', '2026-01-01T00:00:00+00:00')")
    _apply_retire_trading_profile_fields(connection)
    assert (
        connection.execute(
            "SELECT payload_json FROM settings WHERE settings_key = 'global'"
        ).fetchone()["payload_json"]
        == "{"
    )


def test_retire_judgment_profile_fields_migration_keeps_only_the_risk() -> None:
    """v18：判断侧三项从设置行里剥掉；风险与其余段原样保留。"""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE settings (
            settings_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    payload = {
        "model": {"api_key": "encrypted-ciphertext", "model": "deepseek-flash"},
        "system": {"language": "zh-CN"},
        "trading_profile": {
            "setups": ["range_lower_pullback"],
            "entry_trigger": "close_confirmation",
            "divergence_lowers_conviction": True,
            "risk_per_trade_percent": "2.5",
        },
    }
    connection.execute(
        "INSERT INTO settings VALUES ('global', ?, '2026-01-01T00:00:00+00:00')",
        (json.dumps(payload),),
    )

    _apply_retire_judgment_profile_fields(connection)

    stored = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert stored["trading_profile"] == {"risk_per_trade_percent": "2.5"}
    assert stored["model"]["api_key"] == "encrypted-ciphertext"
    assert stored["system"]["language"] == "zh-CN"

    # 幂等：再跑一次不改形状。
    _apply_retire_judgment_profile_fields(connection)
    again = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert again["trading_profile"] == {"risk_per_trade_percent": "2.5"}


def test_retire_judgment_profile_fields_migration_skips_malformed_or_missing_rows() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE settings (
            settings_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )

    _apply_retire_judgment_profile_fields(connection)
    connection.execute("INSERT INTO settings VALUES ('global', '{', '2026-01-01T00:00:00+00:00')")
    _apply_retire_judgment_profile_fields(connection)
    assert (
        connection.execute(
            "SELECT payload_json FROM settings WHERE settings_key = 'global'"
        ).fetchone()["payload_json"]
        == "{"
    )


def test_drop_market_candles_migration_drops_the_legacy_table() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    # 手工造出 v10 的现场：旧表形状只有 _apply_market_candles_schema 说了算，直接调用它。
    _apply_market_candles_schema(connection)
    assert (
        connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'market_candles'"
        ).fetchone()
        is not None
    )

    _apply_drop_market_candles_schema(connection)

    assert (
        connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'market_candles'"
        ).fetchone()
        is None
    )


def test_drop_market_candles_migration_is_idempotent_without_the_table() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row

    # 从没建过这张表的库（例如 v10 之后才落地的中间态）上直接执行不得抛错。
    _apply_drop_market_candles_schema(connection)

    assert (
        connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'market_candles'"
        ).fetchone()
        is None
    )


def test_chart_object_origin_report_index_migration_creates_expression_index() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.execute(
        """CREATE TABLE chart_objects (
            object_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )"""
    )

    _apply_chart_object_origin_report_index(connection)

    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'idx_chart_objects_origin_report_id'"
    ).fetchone()
    assert row is not None, "origin_report_id expression index should be created"
    assert "json_extract(payload_json, '$.origin_report_id')" in str(row["sql"])
    assert "json_valid(payload_json)" in str(row["sql"])

    # 守卫保证畸形行仍可写入（表达式索引在写入时求值，无守卫会抛 malformed JSON）
    connection.execute(
        "INSERT INTO chart_objects(object_id, symbol, payload_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        ("malformed", "BTCUSDT", "{", "2026-08-05T00:00:00+00:00", "2026-08-05T00:00:00+00:00"),
    )


def test_concurrent_upserts_and_reads_do_not_lock_or_lose_data(tmp_path: Path) -> None:
    import threading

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


def test_recognition_data_and_table_are_removed_by_migration(tmp_path: Path) -> None:
    """v19 直接删识别域：识别资产与决定表都不再存在。"""
    database = tmp_path / "prophex.db"
    storage = SQLiteStorage(database)
    storage.initialize()

    with sqlite3.connect(database) as connection:
        tables = {
            str(row[0])
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        recognition_assets = connection.execute(
            "SELECT COUNT(*) FROM chart_assets "
            "WHERE json_valid(payload_json) "
            "AND json_extract(payload_json, '$.origin.type') = 'recognition'"
        ).fetchone()[0]

    assert LATEST_VERSION >= 19
    assert "recognition_decisions" not in tables
    assert recognition_assets == 0
