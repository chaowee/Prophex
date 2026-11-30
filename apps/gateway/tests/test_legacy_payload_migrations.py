"""存量载荷迁移：退役键、旧指标列与旧指标模式一次性改写为当前契约。

迁移跑在存储初始化时、任何读路径之前；这里直接对最小库执行迁移，逐列检查盘上形状。
"""

from __future__ import annotations

import json

import pytest
from _legacy_payload_helpers import (
    insert_preference,
    insert_report,
    insert_task,
    legacy_connection,
    task_row,
)

from prophex_gateway.services.infra.legacy_payload_migrations import (
    _apply_normalize_legacy_payloads,
)


def _request_payload() -> dict[str, object]:
    return {
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "indicator_mode": "follow_chart",
        "chart_indicators": [{"type": "rsi", "params": [14]}],
        "technical_options": {"auxiliary_indicators": ["cci"]},
        "workflow": {
            "core_steps": ["technical"],
            "analysis_profile": "research",
            "include_synthesizer": True,
        },
    }


def _task_payload() -> dict[str, object]:
    return {
        "task_id": "task_legacy",
        "status": "running",
        "error_code": "legacy_failure",
        "workflow_snapshot": {
            "core_steps": ["technical"],
            "analysis_profile": "research",
        },
    }


def test_the_migration_rewrites_retired_task_keys_and_indicator_shape() -> None:
    connection = legacy_connection()
    insert_task(connection, "task_legacy", _request_payload(), _task_payload())

    _apply_normalize_legacy_payloads(connection)

    row = task_row(connection, "task_legacy")
    request = json.loads(str(row["request_json"]))
    task = json.loads(str(row["task_json"]))
    assert request["indicator_mode"] == "custom"
    assert request["custom_indicators"] == [{"type": "rsi", "params": [14]}]
    assert "chart_indicators" not in request
    assert "technical_options" not in request
    assert "analysis_profile" not in request["workflow"]
    assert "include_synthesizer" not in request["workflow"]
    assert "error_code" not in task
    assert "analysis_profile" not in task["workflow_snapshot"]


def test_the_migration_does_not_overwrite_current_custom_indicators() -> None:
    request = _request_payload()
    request["custom_indicators"] = [{"type": "ema", "params": [20]}]
    connection = legacy_connection()
    insert_task(connection, "task_legacy", request, _task_payload())

    _apply_normalize_legacy_payloads(connection)

    migrated = json.loads(str(task_row(connection, "task_legacy")["request_json"]))
    assert migrated["custom_indicators"] == [{"type": "ema", "params": [20]}]
    assert "chart_indicators" not in migrated


@pytest.mark.parametrize("wrapped", [False, True])
def test_the_migration_rewrites_report_provenance_mode(wrapped: bool) -> None:
    report = {
        "report_id": "rpt_legacy",
        "task_id": "task_legacy",
        "symbol": "BTCUSDT",
        "status": "completed",
        "provenance": {"indicator_mode": "follow_chart"},
    }
    payload = {"report": report} if wrapped else report
    connection = legacy_connection()
    insert_report(connection, "rpt_legacy", payload)

    _apply_normalize_legacy_payloads(connection)

    row = connection.execute(
        "SELECT payload_json FROM reports WHERE report_id = 'rpt_legacy'"
    ).fetchone()
    assert row is not None
    migrated = json.loads(str(row[0]))
    body = migrated["report"] if wrapped else migrated
    assert body["provenance"]["indicator_mode"] == "custom"


def test_the_migration_rewrites_report_input_workflow_keys() -> None:
    connection = legacy_connection()
    connection.execute(
        "INSERT INTO report_inputs VALUES (?, ?)",
        (
            "rpt_legacy",
            json.dumps(
                {
                    "report_id": "rpt_legacy",
                    "workflow": {
                        "core_steps": ["technical"],
                        "analysis_profile": "research",
                        "include_synthesizer": True,
                    },
                }
            ),
        ),
    )

    _apply_normalize_legacy_payloads(connection)

    row = connection.execute(
        "SELECT payload_json FROM report_inputs WHERE report_id = 'rpt_legacy'"
    ).fetchone()
    assert row is not None
    workflow = json.loads(str(row[0]))["workflow"]
    assert workflow == {"core_steps": ["technical"]}


def test_the_migration_rewrites_the_analysis_indicator_mode_preference() -> None:
    connection = legacy_connection()
    insert_preference(connection, "analysis_indicator_mode", "follow_chart")
    insert_preference(connection, "analysis_indicator_preset", "trend_breakout")

    _apply_normalize_legacy_payloads(connection)

    mode = connection.execute(
        "SELECT payload_json FROM ui_preferences WHERE preference_key = 'analysis_indicator_mode'"
    ).fetchone()
    preset = connection.execute(
        "SELECT payload_json FROM ui_preferences WHERE preference_key = 'analysis_indicator_preset'"
    ).fetchone()
    assert mode is not None and json.loads(str(mode[0])) == "custom"
    assert preset is not None and json.loads(str(preset[0])) == "trend_breakout"


def test_the_migration_is_idempotent_and_leaves_clean_or_broken_payloads_alone() -> None:
    connection = legacy_connection()
    clean_request = {"symbol": "ETHUSDT", "indicator_mode": "custom", "custom_indicators": []}
    clean_task = {"task_id": "task_clean", "status": "running"}
    insert_task(connection, "task_clean", clean_request, clean_task)
    connection.execute(
        "INSERT INTO runtime_tasks VALUES (?, ?, ?)",
        ("task_broken", "{", "[]"),
    )
    insert_report(connection, "rpt_clean", {"report_id": "rpt_clean", "provenance": None})
    insert_preference(connection, "chart_layer_view", {"hidden": False})

    _apply_normalize_legacy_payloads(connection)
    _apply_normalize_legacy_payloads(connection)

    clean_row = task_row(connection, "task_clean")
    assert json.loads(str(clean_row["request_json"])) == clean_request
    assert json.loads(str(clean_row["task_json"])) == clean_task
    broken = connection.execute(
        "SELECT request_json, task_json FROM runtime_tasks WHERE task_id = 'task_broken'"
    ).fetchone()
    assert broken is not None
    assert broken[0] == "{"
    assert broken[1] == "[]"
    layer = connection.execute(
        "SELECT payload_json FROM ui_preferences WHERE preference_key = 'chart_layer_view'"
    ).fetchone()
    assert layer is not None and json.loads(str(layer[0])) == {"hidden": False}


def test_the_migration_keeps_a_malformed_preference_untouched() -> None:
    connection = legacy_connection()
    connection.execute(
        "INSERT INTO ui_preferences VALUES (?, ?, ?)",
        ("analysis_indicator_mode", "{", "2026-01-01T00:00:00+00:00"),
    )

    _apply_normalize_legacy_payloads(connection)

    row = connection.execute(
        "SELECT payload_json FROM ui_preferences WHERE preference_key = 'analysis_indicator_mode'"
    ).fetchone()
    assert row is not None
    assert row[0] == "{"
    connection.close()
