from __future__ import annotations

from typing import Any

import pytest

from prophex_gateway.contracts.generated import AnalysisTimeframe
from prophex_gateway.models.tasks import (
    PositionInputs,
    Task,
    TaskCreateRequest,
    WorkflowConfig,
)


def test_debate_normalizes_the_required_judge_and_role_profile() -> None:
    workflow = WorkflowConfig(
        core_steps=["technical", "sentiment", "debate"],
        role_profile_id=None,
    )

    assert workflow.core_steps == ["technical", "sentiment", "debate", "judge"]
    assert workflow.role_profile_id == "long_short_split"


def test_judge_without_debate_is_rejected() -> None:
    with pytest.raises(ValueError, match="judge requires debate"):
        WorkflowConfig(core_steps=["technical", "judge"])


def test_position_step_and_inputs_are_required_together() -> None:
    with pytest.raises(ValueError, match="position workflow requires position_inputs"):
        TaskCreateRequest(
            symbol="BTCUSDT",
            workflow=WorkflowConfig(core_steps=["technical", "position"]),
        )


def test_task_symbol_normalizes_edges_and_rejects_inner_whitespace() -> None:
    request = TaskCreateRequest(
        symbol=" btcusdt\n",
        workflow=WorkflowConfig(core_steps=["technical"]),
    )
    assert request.symbol == "BTCUSDT"
    with pytest.raises(ValueError, match="Invalid symbol format"):
        TaskCreateRequest(
            symbol="BTC USDT",
            workflow=WorkflowConfig(core_steps=["technical"]),
        )

    with pytest.raises(ValueError, match="position_inputs requires the position workflow step"):
        TaskCreateRequest(
            symbol="BTCUSDT",
            workflow=WorkflowConfig(core_steps=["technical"]),
            position_inputs=PositionInputs(account_capital="1000"),
        )


def test_position_inputs_normalize_capital_and_take_an_optional_risk() -> None:
    inputs = PositionInputs(account_capital="10,000")

    assert inputs.account_capital == "10000"
    # 缺省 = 用设置里的默认风险；给出时必须是 (0, 100] 里的数。
    assert inputs.risk_per_trade is None
    assert PositionInputs(account_capital="1000", risk_per_trade="1.5").risk_per_trade == "1.5"
    with pytest.raises(ValueError, match="risk_per_trade must be within"):
        PositionInputs(account_capital="1000", risk_per_trade="0")
    with pytest.raises(ValueError, match="account_capital must be greater than zero"):
        PositionInputs(account_capital="0")


# --- 参考周期的兜底 -----------------------------------------------------------


def test_an_empty_reference_list_is_backfilled_from_the_interface_table() -> None:
    """载荷里 `reference_timeframes` 是空的 → 网关按表补回，且补进来的不含主周期本身。

    这条机制**没有用例**：`gate:contract` 那条新断言钉的是两份表的**值**相等，
    而"空列表会被补、补谁"是行为。选的三个主周期都刻意取自两份表**不一致**的那六个里，
    所以网关表被改回去时这里也会红。
    """
    for timeframe, expected in (
        ("6h", ["1d", "1h"]),
        ("15m", ["1h", "4h"]),
        ("12h", ["1d", "4h", "1h"]),
    ):
        request = TaskCreateRequest.model_validate(
            {
                "symbol": "BTCUSDT",
                "output_language": "zh-CN",
                "timeframe": timeframe,
                "reference_timeframes": [],
                "workflow": {
                    "core_steps": ["technical", "sentiment"],
                    "role_profile_id": None,
                    "debate_rounds": 1,
                    "include_evaluator": True,
                },
            }
        )
        assert request.reference_timeframes == expected
        assert timeframe not in request.reference_timeframes


# --- 目标周期的兜底与校验 ---------------------------------------------


def test_objective_timeframe_defaults_to_the_next_trading_scale() -> None:
    """4h → 1d、1d → 1w；1w 没有更高档，保持 None。

    这里刻意不用 `ANALYSIS_TIMEFRAMES` 的下一格：4h 的下一格是 6h，而目标周期要看的是
    日线结构。表在 `models/tasks.py`，前端镜像是权威那份，由 gate:contract 钉相等。
    """
    cases: list[tuple[AnalysisTimeframe, str | None]] = [
        ("15m", "1h"),
        ("1h", "4h"),
        ("4h", "1d"),
        ("1d", "1w"),
        ("3d", "1w"),
        ("1w", None),
    ]
    for timeframe, expected in cases:
        request = TaskCreateRequest(
            symbol="BTCUSDT",
            timeframe=timeframe,
            reference_timeframes=["4h"],
            workflow=WorkflowConfig(core_steps=["technical"]),
        )
        assert request.objective_timeframe == expected


def test_an_explicit_objective_timeframe_must_be_strictly_higher() -> None:
    request = TaskCreateRequest(
        symbol="BTCUSDT",
        timeframe="4h",
        objective_timeframe="1w",
        reference_timeframes=["1d"],
        workflow=WorkflowConfig(core_steps=["technical"]),
    )
    assert request.objective_timeframe == "1w"
    # 目标周期可以同时是参考周期，但不会被自动塞进参考集：对齐投票仍是用户选的那几档。
    assert request.reference_timeframes == ["1d"]

    for invalid in ("4h", "1h"):
        with pytest.raises(ValueError, match="objective_timeframe must be higher"):
            TaskCreateRequest(
                symbol="BTCUSDT",
                timeframe="4h",
                objective_timeframe=invalid,
                reference_timeframes=["1d"],
                workflow=WorkflowConfig(core_steps=["technical"]),
            )


# --- 退役字段：`analysis_profile` ---------------------------------------------


def test_a_persisted_request_carrying_the_retired_profile_key_still_parses() -> None:
    """**退役字段的读时防线**：盘上 2C 之后的任务行里带着 `analysis_profile`，而模型上已经没有它。

    这些行由存储初始化时的一次性迁移改写之后再读——`WorkflowConfig` 是 `extra="forbid"`（那条契约
    有测试钉着，不能为这件事放开），所以迁移必须在模型校验之前完成。这里直接测模型层：
    **不迁移就会抛**（这就是为什么那道迁移不能省）。
    """
    persisted: dict[str, Any] = {
        "symbol": "BTCUSDT",
        "output_language": "zh-CN",
        "timeframe": "1h",
        "reference_timeframes": [],
        "workflow": {
            "core_steps": ["technical", "sentiment"],
            "role_profile_id": None,
            "debate_rounds": 1,
            "include_evaluator": True,
            "analysis_profile": "research",
        },
    }

    # 不剔除：`extra="forbid"` 拒绝这个多余的键。
    with pytest.raises(ValueError, match="analysis_profile"):
        TaskCreateRequest.model_validate(persisted)

    # 剔掉之后照常解析。
    stripped = {**persisted, "workflow": dict(persisted["workflow"])}
    stripped["workflow"].pop("analysis_profile")
    parsed = TaskCreateRequest.model_validate(stripped)

    assert parsed.workflow.core_steps == ["technical", "sentiment"]
    assert not hasattr(parsed.workflow, "analysis_profile")


# --- 退役字段：`error_code`（顶层的那个，陷阱与上一个相同、位置不同）----------------


def test_a_persisted_task_carrying_the_retired_error_code_key_still_parses() -> None:
    """**退役顶层键的读时防线**：盘上带着 `error_code` 的行，而模型上已经没有这个字段。

    它们不是边角数据：那个字段从加进来到删掉之间的**每一行** `task_json` 都带着它（
    `Task.model_dump` 会把它写出来）。`Task` 是 `extra="forbid"`——那条契约有测试钉着，
    不能为这件事放开——所以旧行只能由存储初始化时的迁移改写。这里直接测模型层：
    **不迁移就抛**，这就是那道迁移不能省的原因（少了它，那些任务行会在重启后整条从世界里消失）。
    """
    persisted: dict[str, Any] = {
        "task_id": "task_with_code",
        "symbol": "BTCUSDT",
        "status": "failed",
        "workflow_snapshot": {
            "core_steps": ["technical"],
            "role_profile_id": None,
            "debate_rounds": 1,
            "include_evaluator": True,
        },
        "error": "示例：执行路径失败了（这是给人看的原话）",
        "error_code": "example_failure",
        "created_at": "2026-08-04T00:00:00+00:00",
        "updated_at": "2026-08-04T00:00:00+00:00",
    }

    # 不剔除：`extra="forbid"` 拒绝这个多余的键。
    with pytest.raises(ValueError, match="error_code"):
        Task.model_validate(persisted)

    # 剃掉之后照常解析，原话一个字都不改。
    stripped = {key: value for key, value in persisted.items() if key != "error_code"}
    parsed = Task.model_validate(stripped)

    assert parsed.status.value == "failed"
    assert parsed.error == "示例：执行路径失败了（这是给人看的原话）"
    assert not hasattr(parsed, "error_code")


# --- 退役字段：`technical_options`（同一个顶层陷阱，另一个载荷）----------------


def test_a_persisted_request_carrying_the_retired_technical_options_key_still_parses() -> None:
    """`TaskCreateRequest` 上那个退役键：**不剔除就等于丢掉整条任务**。

    `technical_options` 是"这次分析要补哪些指标"，补充指标全量注入、这个键从请求模型上
    删掉了。它存在期间写下的**每一行** `request_json` 都带着它，而 `TaskCreateRequest` 是
    `extra="forbid"`——所以旧行只能由存储初始化时的迁移改写。
    端到端那半边（迁移之后读回来照常进队列）由 `test_task_lifecycle_state.py` 钉着。
    """
    persisted: dict[str, Any] = {
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "workflow": {
            "core_steps": ["technical"],
            "debate_rounds": 1,
            "include_evaluator": True,
        },
        "technical_options": {"auxiliary_indicators": ["cci", "obv"]},
    }

    # 不剔除：`extra="forbid"` 拒绝这个多余的键。
    with pytest.raises(ValueError, match="technical_options"):
        TaskCreateRequest.model_validate(persisted)

    # 剔掉之后照常解析，其余字段一个字都不改。
    stripped = {key: value for key, value in persisted.items() if key != "technical_options"}
    parsed = TaskCreateRequest.model_validate(stripped)

    assert parsed.symbol == "BTCUSDT"
    assert parsed.workflow.core_steps == ["technical"]
    assert not hasattr(parsed, "technical_options")
