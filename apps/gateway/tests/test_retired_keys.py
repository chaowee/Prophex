"""退役的**请求字段**：`technical_options`。

它曾落在 `request_json` 顶层。现在由存储初始化时的一次性迁移改写，读路径只认当前契约；
这里钉住"迁移之后这条老行照样读得出来"，而不是让读路径继续为历史形状留分支。
"""

from __future__ import annotations

import json
from typing import Any

from _legacy_payload_helpers import insert_task, legacy_connection, task_row

from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.services.infra.legacy_payload_migrations import (
    _apply_normalize_legacy_payloads,
)
from prophex_gateway.services.task.task_state import parse_persisted_task


def _request_payload() -> dict[str, Any]:
    """盘上真实的样子：旧版本写下的 `request_json` 里**带着** `technical_options`。"""
    request = TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"]))
    return {
        **request.model_dump(mode="json"),
        "technical_options": {"auxiliary_indicators": ["cci", "obv", "vegas_context"]},
    }


def _task_payload() -> dict[str, Any]:
    now = "2026-08-04T00:00:00+00:00"
    return {
        "task_id": "task_with_options",
        "symbol": "BTCUSDT",
        "status": "running",
        "workflow_snapshot": {"core_steps": ["technical"]},
        "created_at": now,
        "updated_at": now,
    }


def test_a_migrated_request_carrying_the_retired_technical_options_key_still_parses() -> None:
    connection = legacy_connection()
    insert_task(connection, "task_with_options", _request_payload(), _task_payload())
    _apply_normalize_legacy_payloads(connection)

    parsed = parse_persisted_task(task_row(connection, "task_with_options"))

    # 读得出来 = 那条任务升级后还在；读不出来的表现是 `None`，而调用方只会静默跳过它。
    assert parsed is not None, "迁移之后的请求仍被整条丢掉了"
    task, request = parsed
    assert task.task_id == "task_with_options"
    assert request.symbol == "BTCUSDT"
    assert not hasattr(request, "technical_options"), "退役字段必须真的从模型上消失"


def test_the_same_row_without_the_retired_key_parses_the_same_way() -> None:
    """对照组：当前形状本来就是**正常载荷**，不是"靠迁移刚好读得出来"。"""
    connection = legacy_connection()
    payload = _request_payload()
    payload.pop("technical_options")
    insert_task(connection, "task_with_options", payload, _task_payload())

    parsed = parse_persisted_task(task_row(connection, "task_with_options"))

    assert parsed is not None
    assert not hasattr(parsed[1], "technical_options")


def test_the_retired_key_is_gone_from_the_migrated_row() -> None:
    connection = legacy_connection()
    insert_task(connection, "task_with_options", _request_payload(), _task_payload())
    _apply_normalize_legacy_payloads(connection)

    migrated = json.loads(str(task_row(connection, "task_with_options")["request_json"]))
    assert "technical_options" not in migrated
    assert migrated["symbol"] == "BTCUSDT"
