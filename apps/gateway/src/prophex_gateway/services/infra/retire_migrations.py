"""设置域的退役清库迁移：把设置行里已退役的键剥掉。

注册表与迁移执行器在 `services/infra/storage_schema.py`；这几个迁移住在 settings 域，因为
"哪些设置键退役"是 settings 的事实（与 `models/settings.py` 的退役字段清单对应），
不是存储 schema 的形状。键在模型侧的兜底见 `SystemSettings._drop_retired_fields`。
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from typing import Any

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK


def _retire_settings_keys(connection: sqlite3.Connection, section: str, retired: set[str]) -> None:
    """清掉设置行指定段里的退役键；坏载荷跳过，不碰其他段与旧报告（只读快照）。"""
    _mutate_settings_payload(
        connection,
        lambda payload: _pop_keys_from_section(payload, section, retired),
    )


def _retire_settings_sections(connection: sqlite3.Connection, retired: set[str]) -> None:
    """把设置行里整个退役段剥掉；坏载荷跳过，不碰其他段与旧报告（只读快照）。"""
    _mutate_settings_payload(
        connection,
        lambda payload: _pop_sections(payload, retired),
    )


def _mutate_settings_payload(
    connection: sqlite3.Connection,
    mutate: Callable[[dict[str, Any]], bool],
) -> None:
    """按传入的变更函数改设置行；变更函数返回 False 表示没有要清的东西，不落写。"""
    row = connection.execute(
        "SELECT payload_json FROM settings WHERE settings_key = 'global'"
    ).fetchone()
    if row is None:
        return
    try:
        payload = json.loads(str(row["payload_json"]))
    except (TypeError, ValueError):
        return
    if not isinstance(payload, dict):
        return
    if not mutate(payload):
        return
    connection.execute(
        "UPDATE settings SET payload_json = ?, updated_at = ? WHERE settings_key = 'global'",
        (json.dumps(payload, ensure_ascii=False), SYSTEM_CLOCK.now_iso()),
    )


def _pop_keys_from_section(payload: dict[str, Any], section: str, retired: set[str]) -> bool:
    block = payload.get(section)
    if not isinstance(block, dict) or not retired.intersection(block):
        return False
    for key in retired:
        block.pop(key, None)
    payload[section] = block
    return True


def _pop_sections(payload: dict[str, Any], retired: set[str]) -> bool:
    found = retired.intersection(payload)
    if not found:
        return False
    for section in found:
        payload.pop(section, None)
    return True


def _apply_retire_trading_profile_fields(connection: sqlite3.Connection) -> None:
    """v17：退役周期字段与持仓上限。"""
    _retire_settings_keys(
        connection,
        "trading_profile",
        {"primary_timeframe", "reference_timeframes", "max_positions"},
    )


def _apply_retire_judgment_profile_fields(connection: sqlite3.Connection) -> None:
    """v18：退役判断侧三项，只保留单笔风险默认值。"""
    _retire_settings_keys(
        connection, "trading_profile", {"setups", "entry_trigger", "divergence_lowers_conviction"}
    )


def _apply_retire_unread_settings_fields(connection: sqlite3.Connection) -> None:
    """v20：退役两处无读者的设置键：`system.diagnostics_mode` 与 `diagnostics.export_format`。"""
    _retire_settings_keys(connection, "system", {"diagnostics_mode"})
    _retire_settings_keys(connection, "diagnostics", {"export_format"})


def _apply_retire_indicator_check_setting(connection: sqlite3.Connection) -> None:
    """v27：指标检查改为**常开**后，`system.indicator_check_enabled` 没有读者。

    模型侧的 `_RETIRED_SYSTEM_SETTINGS_FIELDS` 已经保证旧载荷不会让整段回落；
    这里清掉库里的原始键，让诊断导出与不回写的行也不再带着一条死设置。
    """
    _retire_settings_keys(connection, "system", {"indicator_check_enabled"})


def _apply_retire_diagnostics_preferences(connection: sqlite3.Connection) -> None:
    """v29：诊断导出恒全量后，`diagnostics` 段的两个开关没有读者，整段退役。

    读侧的 `_coerce_single_settings` 已不认这一段（未知键被忽略），这里把整段
    从设置行剥掉，让导出与落库的载荷也不再带着一段死设置。
    """
    _retire_settings_sections(connection, {"diagnostics"})


def _apply_retire_workflow_defaults_pipeline_fields(connection: sqlite3.Connection) -> None:
    """v30：分析流程改由任务载荷声明后，`workflow_defaults` 段的六个流程键没有读者。

    模型侧的 `_RETIRED_WORKFLOW_DEFAULTS_FIELDS` 已经保证旧载荷不会带着它们进模型；
    这里清掉库里的原始键，让诊断导出与不回写的行也不再带着一条死设置。
    """
    _retire_settings_keys(
        connection,
        "workflow_defaults",
        {
            "core_steps",
            "role_profile_id",
            "debate_rounds",
            "include_judge",
            "include_synthesizer",
            "include_evaluator",
        },
    )


def _apply_retire_workspace_live_refresh_setting(connection: sqlite3.Connection) -> None:
    """v31：断流兜底改成固定节拍的纯本地读后，`system.workspace_live_refresh_interval_seconds`
    没有读者。它原本限的是"会向上游取数的刷新"，那个前提没有了。

    模型侧的 `_RETIRED_SYSTEM_SETTINGS_FIELDS` 已经保证旧载荷不会让整段回落；
    这里清掉库里的原始键，让诊断导出与不回写的行也不再带着一条死设置。
    """
    _retire_settings_keys(connection, "system", {"workspace_live_refresh_interval_seconds"})


def _apply_drop_empty_v3_archives(connection: sqlite3.Connection) -> None:
    """v35：若历史 v3 归档表已无任何保留行，移除两张空归档表以精简业务库 schema。"""
    has_reports = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'reports_v3_archived'"
    ).fetchone()
    if has_reports is not None:
        count = int(connection.execute('SELECT COUNT(*) FROM "reports_v3_archived"').fetchone()[0])
        if count > 0:
            return
    connection.execute('DROP TABLE IF EXISTS "history_entries_v3_archived"')
    connection.execute('DROP TABLE IF EXISTS "reports_v3_archived"')


def _apply_tactical_report_v2_schema(connection: sqlite3.Connection) -> None:
    """v37：切换四章战术报告契约，移除建议双轨表并清理旧版报告行、关联任务记录与方案提醒。"""
    connection.execute(
        "DELETE FROM price_alerts WHERE source_kind = 'report_plan' OR report_id IS NOT NULL"
    )
    connection.execute("DROP TABLE IF EXISTS report_suggestion_reviews")
    connection.execute("DROP TABLE IF EXISTS report_suggestions")
    connection.execute(
        """
        DELETE FROM runtime_task_events
        WHERE task_id IN (
            SELECT task_id FROM runtime_tasks
            WHERE json_valid(task_json)
              AND json_extract(task_json, '$.report_id') IS NOT NULL
        )
        """
    )
    connection.execute(
        """
        DELETE FROM runtime_tasks
        WHERE json_valid(task_json)
          AND json_extract(task_json, '$.report_id') IS NOT NULL
        """
    )
    connection.execute("DELETE FROM report_inputs")
    connection.execute("DELETE FROM reports")
