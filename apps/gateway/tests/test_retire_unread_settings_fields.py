"""设置行退役迁移的判据：只剥退役键/段、幂等、坏载荷跳过。

从 `test_storage_schema.py` 拆出（该文件贴着 750 行预算，**预算不抬，超了就拆**）；
v17 / v18 的同类判据仍在那边，这里收 v20 / v27 / v29 / v30 / v31 这一族。
"""

import json
import sqlite3

from prophex_gateway.services.infra.retire_migrations import (
    _apply_retire_diagnostics_preferences,
    _apply_retire_indicator_check_setting,
    _apply_retire_unread_settings_fields,
    _apply_retire_workflow_defaults_pipeline_fields,
    _apply_retire_workspace_live_refresh_setting,
)


def test_retire_unread_settings_fields_migration_drops_only_the_retired_keys() -> None:
    """v20：`system.diagnostics_mode` 与 `diagnostics.export_format` 从设置行里剥掉；
    两段的其余键、`model` 密钥与别的段原样保留。"""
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
        "system": {
            "language": "zh-CN",
            "diagnostics_mode": "detailed",
            "indicator_check_enabled": False,
        },
        "trading_profile": {"risk_per_trade_percent": "2.5"},
        "diagnostics": {"export_format": "zip", "include_logs": False},
    }
    connection.execute(
        "INSERT INTO settings VALUES ('global', ?, '2026-01-01T00:00:00+00:00')",
        (json.dumps(payload),),
    )

    _apply_retire_unread_settings_fields(connection)

    stored = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert stored["system"] == {"language": "zh-CN", "indicator_check_enabled": False}
    # v20 的辖区只有上面两个键；`indicator_check_enabled` 由 v27 清（见下一个用例）。
    assert stored["diagnostics"] == {"include_logs": False}
    assert stored["model"]["api_key"] == "encrypted-ciphertext"
    assert stored["trading_profile"] == {"risk_per_trade_percent": "2.5"}

    # 幂等：再跑一次不改形状。
    _apply_retire_unread_settings_fields(connection)
    again = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert again["system"] == {"language": "zh-CN", "indicator_check_enabled": False}
    assert again["diagnostics"] == {"include_logs": False}


def test_retire_unread_settings_fields_migration_skips_malformed_or_missing_rows() -> None:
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

    _apply_retire_unread_settings_fields(connection)
    connection.execute("INSERT INTO settings VALUES ('global', '{', '2026-01-01T00:00:00+00:00')")
    _apply_retire_unread_settings_fields(connection)
    assert (
        connection.execute(
            "SELECT payload_json FROM settings WHERE settings_key = 'global'"
        ).fetchone()["payload_json"]
        == "{"
    )


def test_retire_indicator_check_setting_removes_only_that_key() -> None:
    """v27：指标检查常开后清掉 `system.indicator_check_enabled`，同一段其它键原样保留。"""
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
        "system": {
            "language": "zh-CN",
            "indicator_check_enabled": False,
            "gateway_sync_interval_seconds": 60,
        },
        "trading_profile": {"risk_per_trade_percent": "2.5"},
    }
    connection.execute(
        "INSERT INTO settings VALUES ('global', ?, '2026-01-01T00:00:00+00:00')",
        (json.dumps(payload),),
    )

    _apply_retire_indicator_check_setting(connection)

    stored = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert stored["system"] == {
        "language": "zh-CN",
        "gateway_sync_interval_seconds": 60,
    }
    assert stored["model"]["api_key"] == "encrypted-ciphertext"
    assert stored["trading_profile"] == {"risk_per_trade_percent": "2.5"}

    _apply_retire_indicator_check_setting(connection)
    again = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert again["system"] == stored["system"]


def test_retire_diagnostics_preferences_drops_the_whole_section() -> None:
    """v29：诊断导出恒全量后 `diagnostics` 段整段退役；其余段与 `model` 密钥原样保留。"""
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
        "trading_profile": {"risk_per_trade_percent": "2.5"},
        "diagnostics": {"include_logs": False, "include_settings": True},
    }
    connection.execute(
        "INSERT INTO settings VALUES ('global', ?, '2026-01-01T00:00:00+00:00')",
        (json.dumps(payload),),
    )

    _apply_retire_diagnostics_preferences(connection)

    stored = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert "diagnostics" not in stored
    assert stored["model"]["api_key"] == "encrypted-ciphertext"
    assert stored["system"] == {"language": "zh-CN"}
    assert stored["trading_profile"] == {"risk_per_trade_percent": "2.5"}

    # 幂等：再跑一次不改形状。
    _apply_retire_diagnostics_preferences(connection)
    again = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert again == stored


def test_retire_workflow_defaults_pipeline_fields_drops_only_the_six_keys() -> None:
    """v30：流程改由任务载荷声明后，`workflow_defaults` 段的六个流程键没有读者；
    三个超时键与 `model` 密钥、其余段原样保留。"""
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
        "workflow_defaults": {
            "core_steps": ["technical", "sentiment"],
            "role_profile_id": "long_short_split",
            "debate_rounds": 2,
            "include_judge": True,
            "include_synthesizer": True,
            "include_evaluator": True,
            "provider_request_timeout_seconds": 1800,
            "analysis_global_timeout_seconds": 7200,
            "queue_timeout_seconds": 60,
        },
        "trading_profile": {"risk_per_trade_percent": "2.5"},
    }
    connection.execute(
        "INSERT INTO settings VALUES ('global', ?, '2026-01-01T00:00:00+00:00')",
        (json.dumps(payload),),
    )

    _apply_retire_workflow_defaults_pipeline_fields(connection)

    stored = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert stored["workflow_defaults"] == {
        "provider_request_timeout_seconds": 1800,
        "analysis_global_timeout_seconds": 7200,
        "queue_timeout_seconds": 60,
    }
    assert stored["model"]["api_key"] == "encrypted-ciphertext"
    assert stored["trading_profile"] == {"risk_per_trade_percent": "2.5"}

    # 幂等：再跑一次不改形状。
    _apply_retire_workflow_defaults_pipeline_fields(connection)
    again = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert again == stored


def test_retire_workspace_live_refresh_setting_removes_only_that_key() -> None:
    """v31：断流兜底改成固定节拍的纯本地读后，`system.workspace_live_refresh_interval_seconds`
    没有读者；同一段其它键原样保留。"""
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
        "system": {
            "language": "zh-CN",
            "workspace_live_refresh_interval_seconds": 45,
            "gateway_sync_interval_seconds": 60,
        },
        "trading_profile": {"risk_per_trade_percent": "2.5"},
    }
    connection.execute(
        "INSERT INTO settings VALUES ('global', ?, '2026-01-01T00:00:00+00:00')",
        (json.dumps(payload),),
    )

    _apply_retire_workspace_live_refresh_setting(connection)

    stored = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert stored["system"] == {"language": "zh-CN", "gateway_sync_interval_seconds": 60}
    assert stored["model"]["api_key"] == "encrypted-ciphertext"
    assert stored["trading_profile"] == {"risk_per_trade_percent": "2.5"}

    # 幂等：再跑一次不改形状。
    _apply_retire_workspace_live_refresh_setting(connection)
    again = json.loads(
        str(
            connection.execute(
                "SELECT payload_json FROM settings WHERE settings_key = 'global'"
            ).fetchone()["payload_json"]
        )
    )
    assert again == stored
