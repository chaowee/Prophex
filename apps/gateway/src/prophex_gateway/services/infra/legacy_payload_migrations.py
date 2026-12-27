"""一次性迁移：把退役键与旧指标模式从存量载荷里改写掉。

读时归一化只能让老行“看起来能用”，盘上仍是旧形状；迁移跑完之后，任务、报告与界面偏好
都只认当前契约，读路径不再为历史形状留分支。坏 JSON 原样跳过——读路径会单独把它报成
“这行读不出来”，迁移不替它猜。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Final

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK

RETIRED_WORKFLOW_KEYS: Final = ("analysis_profile", "include_synthesizer")
RETIRED_TASK_KEYS: Final = ("error_code", "technical_options", "detection_options")


def _load_object(raw: object) -> dict[str, object] | None:
    try:
        payload = json.loads(str(raw))
    except (json.JSONDecodeError, TypeError):
        return None
    return payload if isinstance(payload, dict) else None


def _rewrite_task_payload(payload: dict[str, object]) -> bool:
    """把一条任务载荷改写成当前契约；返回是否真的改过。"""
    changed = False
    for key in RETIRED_TASK_KEYS:
        if key in payload:
            payload.pop(key)
            changed = True
    if payload.get("indicator_mode") == "follow_chart":
        payload["indicator_mode"] = "custom"
        changed = True
    if "chart_indicators" in payload:
        legacy_specs = payload.pop("chart_indicators")
        if "custom_indicators" not in payload:
            payload["custom_indicators"] = legacy_specs
        changed = True
    for container in ("workflow", "workflow_snapshot"):
        nested = payload.get(container)
        if not isinstance(nested, dict):
            continue
        for key in RETIRED_WORKFLOW_KEYS:
            if key in nested:
                nested.pop(key)
                changed = True
    return changed


def _migrate_runtime_tasks(connection: sqlite3.Connection) -> None:
    rows = connection.execute(
        "SELECT task_id, request_json, task_json FROM runtime_tasks"
    ).fetchall()
    for row in rows:
        request_json, task_json = str(row[1]), str(row[2])
        request_payload = _load_object(request_json)
        task_payload = _load_object(task_json)
        request_changed = request_payload is not None and _rewrite_task_payload(request_payload)
        task_changed = task_payload is not None and _rewrite_task_payload(task_payload)
        if not request_changed and not task_changed:
            continue
        connection.execute(
            "UPDATE runtime_tasks SET request_json = ?, task_json = ? WHERE task_id = ?",
            (
                json.dumps(request_payload, ensure_ascii=False)
                if request_changed and request_payload is not None
                else request_json,
                json.dumps(task_payload, ensure_ascii=False)
                if task_changed and task_payload is not None
                else task_json,
                row[0],
            ),
        )


def _migrate_reports(connection: sqlite3.Connection) -> None:
    rows = connection.execute("SELECT report_id, payload_json FROM reports").fetchall()
    for row in rows:
        payload = _load_object(row[1])
        if payload is None:
            continue
        # 历史报告可能整份包在 `report` 里；两层都看。
        body = payload.get("report")
        body = body if isinstance(body, dict) else payload
        provenance = body.get("provenance")
        if not isinstance(provenance, dict) or provenance.get("indicator_mode") != "follow_chart":
            continue
        provenance["indicator_mode"] = "custom"
        connection.execute(
            "UPDATE reports SET payload_json = ? WHERE report_id = ?",
            (json.dumps(payload, ensure_ascii=False), row[0]),
        )


def _migrate_report_inputs(connection: sqlite3.Connection) -> None:
    rows = connection.execute("SELECT report_id, payload_json FROM report_inputs").fetchall()
    for row in rows:
        payload = _load_object(row[1])
        if payload is None:
            continue
        workflow = payload.get("workflow")
        if not isinstance(workflow, dict):
            continue
        changed = False
        for key in RETIRED_WORKFLOW_KEYS:
            if key in workflow:
                workflow.pop(key)
                changed = True
        if not changed:
            continue
        connection.execute(
            "UPDATE report_inputs SET payload_json = ? WHERE report_id = ?",
            (json.dumps(payload, ensure_ascii=False), row[0]),
        )


def _migrate_ui_preferences(connection: sqlite3.Connection) -> None:
    row = connection.execute(
        "SELECT payload_json FROM ui_preferences WHERE preference_key = 'analysis_indicator_mode'"
    ).fetchone()
    if row is None:
        return
    try:
        payload = json.loads(str(row[0]))
    except (json.JSONDecodeError, TypeError):
        return
    if payload != "follow_chart":
        return
    connection.execute(
        "UPDATE ui_preferences SET payload_json = ?, updated_at = ? WHERE preference_key = ?",
        (json.dumps("custom"), SYSTEM_CLOCK.now_iso(), "analysis_indicator_mode"),
    )


def _apply_normalize_legacy_payloads(connection: sqlite3.Connection) -> None:
    """v38：退役键、旧指标模式与旧指标列一次性改写为当前契约。"""
    _migrate_runtime_tasks(connection)
    _migrate_reports(connection)
    _migrate_report_inputs(connection)
    _migrate_ui_preferences(connection)
