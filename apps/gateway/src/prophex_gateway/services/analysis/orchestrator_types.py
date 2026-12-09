from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Literal

from prophex_gateway.models.prompting import AnalysisExecutionContext, PersonaExecutionResult
from prophex_gateway.models.tasks import TaskCreateRequest
from prophex_gateway.services.infra.protocols import TaskServiceProtocol

StageDegradationKind = Literal["input", "content"]
StageDegradationRecord = tuple[StageDegradationKind, str | None]


@dataclass(frozen=True)
class ExecutionRunContext:
    report_id: str
    stage_specs: list[str]
    total_stages: int
    started_at: float
    timeout_event: threading.Event
    timer: threading.Timer
    #: 这一跑里被标降级的阶段：随终稿报告落库，页头据此说"结论可信度请按此打折"。
    #: frozen 只管属性赋值，列表本身照旧可增（与 `stage_specs` 同一个用法）。
    degraded_stages: list[str] = field(default_factory=list)
    #: 各降级阶段的结构化类型与原因（如仓位缺风险参数、非关键 persona 超时或解析失败）。
    stage_degradations: dict[str, StageDegradationRecord] = field(default_factory=dict)


@dataclass(frozen=True)
class PersonaStageRequest:
    """Shared 7-tuple for persona stage and workflow methods.

    Replaces the parameter train (task_service/task_id/request/context/results/run/completed_stages)
    that was repeated across 6+ methods with 7-14 parameters each.
    """

    task_service: TaskServiceProtocol
    task_id: str
    request: TaskCreateRequest
    context: AnalysisExecutionContext
    results: list[PersonaExecutionResult]
    run: ExecutionRunContext
    completed_stages: int


def is_task_service_shutting_down(task_service: object) -> bool:
    """区分优雅关机与用户主动取消：关机期间不把运行中任务写死为 cancelled。"""
    fn = getattr(task_service, "is_shutting_down", None)
    return callable(fn) and fn() is True
