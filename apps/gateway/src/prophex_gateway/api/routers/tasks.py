from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response

from prophex_gateway.api.deps import get_output_language, get_runtime, require_local_token
from prophex_gateway.api.routers._shared import raise_api_error
from prophex_gateway.error_codes import QUEUE_FULL, TASK_ALREADY_ACTIVE
from prophex_gateway.localization import OutputLanguage, resolve_error_message
from prophex_gateway.models.common import DataEnvelope
from prophex_gateway.models.tasks import (
    CORE_ANALYSIS_STEPS,
    RuntimeEvent,
    RuntimeEventList,
    Task,
    TaskCreateRequest,
    TaskCreateResponse,
    TaskStatus,
)
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.task.task_service import TaskAlreadyActiveError

router = APIRouter(prefix="/api/v1", tags=["tasks"], dependencies=[Depends(require_local_token)])


def _task_or_404(runtime: GatewayRuntime, task_id: str, language: OutputLanguage) -> Task:
    try:
        return runtime.task_service.get_task(task_id)
    except KeyError as exc:
        raise_api_error(
            404, "task_not_found", resolve_error_message("task_not_found", language), cause=exc
        )


def _cancel_task_or_404(runtime: GatewayRuntime, task_id: str, language: OutputLanguage) -> Task:
    try:
        return runtime.task_service.request_cancel(task_id)
    except KeyError as exc:
        raise_api_error(
            404, "task_not_found", resolve_error_message("task_not_found", language), cause=exc
        )


def _validate_workflow(payload: TaskCreateRequest, language: OutputLanguage) -> None:
    core_analysis_steps = [
        step for step in payload.workflow.core_steps if step in CORE_ANALYSIS_STEPS
    ]
    if not core_analysis_steps:
        raise_api_error(422, "no_core_steps", resolve_error_message("no_core_steps", language))
    # 「裁判依赖辩论」这条规则**只有一个住处**：`WorkflowConfig.normalize` 的 model_validator。
    # 这里过去还复制了一份 422 分支，但它永远不会跑到——FastAPI 先进模型校验，请求根本到不了
    # 处理函数。留着一个跑不到的守卫比没有守卫更糟：它让下一个人以为规则在这里也要改一份。


@router.post("/tasks", response_model=DataEnvelope[TaskCreateResponse])
def create_task(
    payload: TaskCreateRequest,
    response: Response,
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[TaskCreateResponse]:
    _validate_workflow(payload, language)
    if payload.reference_report_id is not None:
        try:
            reference = runtime.report_service.get(payload.reference_report_id)
        except KeyError as exc:
            raise_api_error(
                422,
                "reference_report_not_found",
                resolve_error_message("reference_report_not_found", language),
                cause=exc,
            )
        if reference.symbol != payload.symbol or reference.status not in {"completed", "partial"}:
            raise_api_error(
                422,
                "reference_report_invalid",
                resolve_error_message("reference_report_invalid", language),
            )
    active = runtime.task_service.find_active_task_for_symbol(payload.symbol)
    if active is not None:
        raise_api_error(
            409,
            TASK_ALREADY_ACTIVE,
            resolve_error_message("task_already_active", language),
            detail={"task_id": active.task_id, "status": active.status.value},
        )
    settings_service = getattr(runtime, "settings_service", None)
    if settings_service is not None:
        analysis_model = settings_service.get_model().model
        if not settings_service.model_available(analysis_model):
            raise_api_error(
                409,
                "model_unavailable",
                resolve_error_message("model_unavailable", language, model=analysis_model),
            )
    if runtime.readiness_service is not None:
        blocker = runtime.readiness_service.analysis_blocker(language)
        if blocker is not None:
            error_code, detail = blocker
            raise_api_error(409, error_code, detail)

    decision, _reason = runtime.task_service.try_enqueue()
    if decision == "rejected":
        raise_api_error(429, QUEUE_FULL, resolve_error_message("queue_full", language))

    try:
        result = runtime.task_service.create_task(payload)
    except TaskAlreadyActiveError as exc:
        active = runtime.task_service.find_active_task_for_symbol(payload.symbol)
        raise_api_error(
            409,
            TASK_ALREADY_ACTIVE,
            resolve_error_message("task_already_active", language),
            cause=exc,
            detail={"task_id": active.task_id, "status": active.status.value}
            if active is not None
            else None,
        )
    except OverflowError as exc:
        raise_api_error(429, QUEUE_FULL, resolve_error_message("queue_full", language), cause=exc)

    if result.status == TaskStatus.queued:
        response.status_code = 202
    return DataEnvelope(data=result)


@router.get("/tasks/active", response_model=DataEnvelope[Task | None])
def get_active_task(
    symbol: str = Query(min_length=1, max_length=32),
    runtime: GatewayRuntime = Depends(get_runtime),
) -> DataEnvelope[Task | None]:
    """Return the one active task for a symbol so a reloaded workbench can resume it."""
    return DataEnvelope(data=runtime.task_service.find_active_task_for_symbol(symbol))


@router.get("/tasks/{task_id}", response_model=DataEnvelope[Task])
def get_task(
    task_id: str,
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[Task]:
    return DataEnvelope(data=_task_or_404(runtime, task_id, language))


@router.post("/tasks/{task_id}/cancel", response_model=DataEnvelope[Task])
def cancel_task(
    task_id: str,
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[Task]:
    return DataEnvelope(data=_cancel_task_or_404(runtime, task_id, language))


@router.get("/tasks/{task_id}/events", response_model=DataEnvelope[RuntimeEventList])
def list_events(
    task_id: str,
    after_seq: int = Query(default=0, ge=0),
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[RuntimeEventList]:
    _task_or_404(runtime, task_id, language)
    items = [
        RuntimeEvent(**event)
        for event in runtime.event_bus.get_events_after_seq(task_id, after_seq)
    ]
    return DataEnvelope(data=RuntimeEventList(items=items, total=len(items)))
