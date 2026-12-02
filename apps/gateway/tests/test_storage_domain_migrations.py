"""SQLite 各业务域具体版本迁移（v6/v8/v9/v12/v13/v17/v18/v19）的幂等与数据保真回归测试。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Final

from prophex_gateway.services.infra.retire_migrations import (
    _apply_retire_judgment_profile_fields,
    _apply_retire_trading_profile_fields,
)
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_schema import GATEWAY_MIGRATIONS
from prophex_gateway.services.infra.storage_schema_history import (
    _apply_chart_object_origin_report_index,
    _apply_chart_workspace_schema,
    _apply_drop_market_candles_schema,
    _apply_market_candles_schema,
    _apply_remove_chart_object_groups_schema,
    _apply_restore_v3_backups,
)

LATEST_VERSION: Final = GATEWAY_MIGRATIONS[-1].version


def test_restore_v3_backups_migrates_completed_reports_and_history() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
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

    report_ids = {
        str(row["report_id"]) for row in connection.execute("SELECT report_id FROM reports")
    }
    assert {"rpt_completed", "rpt_partial", "rpt_existing"} <= report_ids, (
        f"回迁后 reports 缺少 expected IDs, got: {report_ids}"
    )
    assert "rpt_cancelled" not in report_ids, "cancelled 行不应被回迁"
    assert (
        connection.execute(
            "SELECT COUNT(*) FROM reports WHERE report_id = 'rpt_existing'"
        ).fetchone()[0]
        == 1
    ), "rpt_existing 应仅有一份（冲突行未覆盖）"
    tables = {
        str(row["name"])
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert "reports_bak_v3" not in tables, "reports_bak_v3 应已改名归档"
    assert "reports_v3_archived" in tables, "reports_v3_archived 归档表应存在"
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
    assert stored["model"]["api_key"] == "encrypted-ciphertext"
    assert stored["system"]["language"] == "zh-CN"
    assert stored["workflow_defaults"]["queue_timeout_seconds"] == 90
    assert stored["diagnostics"]["include_logs"] is True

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

    connection.execute(
        "INSERT INTO chart_objects(object_id, symbol, payload_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
        ("malformed", "BTCUSDT", "{", "2026-08-05T00:00:00+00:00", "2026-08-05T00:00:00+00:00"),
    )


def test_recognition_data_and_table_are_removed_by_migration(tmp_path: Path) -> None:
    """v19 直接删识别域：识别资产与决定表都不再存在。"""
    database = tmp_path / "prophex.db"
    storage = SQLiteStorage(database)
    storage.initialize()
    try:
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
    finally:
        storage.close()
