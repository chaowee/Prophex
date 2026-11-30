"""`POST /api/v1/tasks` 的入队契约：**行情库够不够不是准入条件**。

这里有一道准入门（`_reject_insufficient_market_data`）：库里缺、上游还有就 422
`market_data_insufficient`。它随"分析窗口自动补数"一起删除——
单人本地工具里，"点了分析却被告知还差 250 根、请你自己去补齐"不如直接去补齐：库不够在
**执行路径**里被补上（`MarketService.build_snapshot` → `ensure_analysis_window`），
上游历史本身不够时分析照跑，报告里的 LLM 自己会说清结论建立在多少根上。

本文件钉住两件事：

1. **准入不看行情库**：路由一次都不许问库——行情库接不接得上、够不够，都不影响任务入队。
2. 与行情无关的既有校验**原样保留**：工作流未知键是 422（`extra="forbid"`），退役的
   `analysis_profile` 键在模型层仍是错——所以旧行必须由存储初始化时的迁移先改写。

断言落在**可观测的接缝**上（HTTP 状态码、`create_task` 有没有被调过、替身有没有被问过），
而不是内部状态。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from prophex_gateway.api.routers.tasks import create_task as create_task_route
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.runtime import GatewayRuntime


class _UntouchedStore:
    """一被碰就炸的行情库替身：准入既然不看库，它就不该被问过一次。"""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"admission must not touch the market data store (asked for {name})")


def _task_service() -> Mock:
    """一个"什么都放行、然后在建任务时停住"的替身。

    `find_active_task_for_symbol` 必须显式返回 `None`——`Mock` 默认返回 truthy 的 Mock，
    路由会当成"该交易对已有任务"而 409，本文件的断言就全落到别的分支上去了。
    """
    service = Mock()
    service.find_active_task_for_symbol.return_value = None
    service.try_enqueue.return_value = ("accepted", None)
    service.create_task.side_effect = RuntimeError("stop-here-at-enqueue")
    return service


def _runtime(store: object | None = None, *, task_service: Mock | None = None) -> GatewayRuntime:
    return cast(
        GatewayRuntime,
        SimpleNamespace(
            market_data_store=store,
            task_service=task_service or _task_service(),
            readiness_service=None,
            report_service=Mock(),
        ),
    )


def _request() -> TaskCreateRequest:
    return TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"]))


def test_a_short_market_window_no_longer_blocks_the_queue() -> None:
    """库这一屏不够**照样入队**：补数属于执行路径，准入不再有第二个答案。

    替身对任何访问都抛错，所以本用例同时钉住"准入连问都不问库"——一个会拒绝的准入门
    不可能在完全不读库的情况下作出判断。
    """
    task_service = _task_service()

    with pytest.raises(RuntimeError, match="stop-here-at-enqueue"):
        create_task_route(
            payload=_request(),
            response=Mock(),
            runtime=_runtime(_UntouchedStore(), task_service=task_service),
        )

    task_service.try_enqueue.assert_called_once()
    task_service.create_task.assert_called_once()


def test_a_missing_market_store_does_not_change_admission() -> None:
    """没接行情库时准入与接了库时**逐字相同**：装配不完整不该表现成"这个任务不能建"。"""
    task_service = _task_service()

    with pytest.raises(RuntimeError, match="stop-here-at-enqueue"):
        create_task_route(
            payload=_request(), response=Mock(), runtime=_runtime(None, task_service=task_service)
        )

    task_service.create_task.assert_called_once()


# --- workflow 的校验：与行情无关，原样保留 -----------------------------------


def test_an_empty_core_steps_list_is_rejected() -> None:
    """`_validate_workflow` 仍在原地：一个核心步骤都没有的分析是空的，仍然是 422。"""
    with pytest.raises(HTTPException) as excinfo:
        create_task_route(
            payload=TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[])),
            response=Mock(),
            runtime=_runtime(),
        )

    assert excinfo.value.status_code == 422


def test_an_unknown_workflow_key_is_rejected_instead_of_silently_dropped() -> None:
    """`workflow` 里的未知键必须**报错**，不能悄悄丢掉再落回默认值。

    宽容的后果不是"少一层校验"：`debate_rounds` 这类字段有默认值，于是拼错键名（比如少个 s）
    的请求会被静默补成默认轮数——调用方以为设上了，实际拿到的是默认行为，全程没有任何信号。
    `WorkflowConfig` 因此与同族的 `TaskCreateRequest` / `TechnicalOptions` / `PositionInputs`
    一样 `extra="forbid"`。
    """
    with pytest.raises(ValidationError, match="debate_round"):
        TaskCreateRequest.model_validate(
            {"symbol": "BTCUSDT", "workflow": {"core_steps": ["technical"], "debate_round": 2}}
        )


def test_the_realistic_wrong_key_include_judge_is_also_rejected() -> None:
    """最容易踩的那个键：`include_judge` 属于旧设置段的流程键，在任务 `WorkflowConfig` 上**没有**。

    照着旧设置载荷的样子拼任务载荷就会带上它。收严之后这是一次 422，而不是"看起来生效了、
    实际被丢掉"——一个能被发现的错误胜过一条静默失效的设置。
    """
    with pytest.raises(ValidationError):
        TaskCreateRequest.model_validate(
            {"symbol": "BTCUSDT", "workflow": {"core_steps": ["technical"], "include_judge": True}}
        )


def test_a_persisted_workflow_carrying_the_retired_profile_key_is_rejected_at_the_model() -> None:
    """反向见证：**模型层不替退役字段兜底**（这一条保证上面那道迁移真的有必要）。

    `analysis_profile` 已从模型删除，而盘上老行里带着它。这里断言模型会拒绝这个多余的键——
    所以存储初始化时的那次迁移不能省（省了就是老任务读不出来）。
    """
    with pytest.raises(ValidationError, match="analysis_profile"):
        TaskCreateRequest.model_validate(
            {
                "symbol": "BTCUSDT",
                "workflow": {"core_steps": ["technical"], "analysis_profile": "research"},
            }
        )


def test_the_declared_workflow_shape_still_validates() -> None:
    """反向：收严不能把合法载荷一起拒掉。

    没有这条，上面几条可以靠"什么都拒绝"通过——那是用假红换真绿。
    """
    request = TaskCreateRequest.model_validate(
        {
            "symbol": "BTCUSDT",
            "workflow": {
                "core_steps": ["technical", "sentiment"],
                "role_profile_id": "long_short_split",
                "debate_rounds": 2,
                "include_evaluator": True,
            },
        }
    )

    assert request.workflow.debate_rounds == 2
    # 模型自己的归一化：没有辩论就没有角色分工，`role_profile_id` 被归为 None——
    # 即使请求里写了 `long_short_split`。（这条与准入无关，只是顺带钉住"合法载荷确实进来了"。）
    assert request.workflow.role_profile_id is None

    with_debate = TaskCreateRequest.model_validate(
        {
            "symbol": "BTCUSDT",
            "workflow": {
                "core_steps": ["technical", "debate"],
                "role_profile_id": "long_short_split",
            },
        }
    )

    assert with_debate.workflow.role_profile_id == "long_short_split"
