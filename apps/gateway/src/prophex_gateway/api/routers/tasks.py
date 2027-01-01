from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response

from prophex_gateway.api.deps import (
    get_event_bus,
    get_output_language,
    get_readiness_service,
    get_report_service,
    get_settings_service,
    get_task_service,
    require_local_token,
)
from prophex_gateway.api.routers._shared import raise_api_error
from prophex_gateway.contracts.generated import (
    OutputLanguage,
    TaskStatus,
)
from prophex_gateway.error_codes import GATEWAY_SHUTTING_DOWN, QUEUE_FULL, TASK_ALREADY_ACTIVE
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.common import DataEnvelope
from prophex_gateway.models.tasks import (
    CORE_ANALYSIS_STEPS,
    RuntimeEvent,
    RuntimeEventList,
    Task,
    TaskCreateRequest,
    TaskCreateResponse,
)
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.report.report_service import ReportService
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.system.readiness_service import ReadinessService
from prophex_gateway.services.task.task_service import (
    TaskAlreadyActiveError,
    TaskService,
    TaskShuttingDownError,
)

router = APIRouter(prefix="/api/v1", tags=["tasks"], dependencies=[Depends(require_local_token)])


def _task_or_404(task_service: TaskService, task_id: str, language: OutputLanguage) -> Task:
    try:
        return task_service.get_task(task_id)
    except KeyError as exc:
        raise_api_error(
            404, "task_not_found", resolve_error_message("task_not_found", language), cause=exc
        )


def _cancel_task_or_404(task_service: TaskService, task_id: str, language: OutputLanguage) -> Task:
    try:
        return task_service.cancel_task(task_id)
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
    # 「裁判依赖辩论」这条规则只有 `WorkflowConfig.normalize` 的 model_validator 一个住处；
    # FastAPI 在进入处理函数前完成模型校验，路由层不再重复实现该分支。


@router.post("/tasks", response_model=DataEnvelope[TaskCreateResponse])
def create_task(
    payload: TaskCreateRequest,
    response: Response,
    task_service: TaskService = Depends(get_task_service),
    report_service: ReportService = Depends(get_report_service),
    settings_service: SettingsService = Depends(get_settings_service),
    readiness_service: ReadinessService | None = Depends(get_readiness_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[TaskCreateResponse]:
    _validate_workflow(payload, language)
    if payload.reference_report_id is not None:
        try:
            reference = report_service.get(payload.reference_report_id)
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
    active = task_service.find_active_task_for_symbol(payload.symbol)
    if active is not None:
        raise_api_error(
            409,
            TASK_ALREADY_ACTIVE,
            resolve_error_message("task_already_active", language),
            detail={"task_id": active.task_id, "status": active.status.value},
        )
    analysis_model = settings_service.get_model().model
    if not settings_service.model_available(analysis_model):
        raise_api_error(
            409,
            "model_unavailable",
            resolve_error_message("model_unavailable", language, model=analysis_model),
        )
    if readiness_service is not None:
        blocker = readiness_service.analysis_blocker(language)
        if blocker is not None:
            error_code, detail = blocker
            raise_api_error(409, error_code, detail)

    try:
        result = task_service.create_task(payload)
    except TaskShuttingDownError as exc:
        raise_api_error(
            503,
            GATEWAY_SHUTTING_DOWN,
            resolve_error_message("gateway_shutting_down", language),
            cause=exc,
        )
    except TaskAlreadyActiveError as exc:
        active = exc.active_task or task_service.find_active_task_for_symbol(payload.symbol)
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
    task_service: TaskService = Depends(get_task_service),
) -> DataEnvelope[Task | None]:
    """Return the one active task for a symbol so a reloaded workbench can resume it."""
    return DataEnvelope(data=task_service.find_active_task_for_symbol(symbol))


@router.get("/tasks/{task_id}", response_model=DataEnvelope[Task])
def get_task(
    task_id: str,
    task_service: TaskService = Depends(get_task_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[Task]:
    return DataEnvelope(data=_task_or_404(task_service, task_id, language))


@router.post("/tasks/{task_id}/cancel", response_model=DataEnvelope[Task])
def cancel_task(
    task_id: str,
    task_service: TaskService = Depends(get_task_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[Task]:
    return DataEnvelope(data=_cancel_task_or_404(task_service, task_id, language))


@router.get("/tasks/{task_id}/events", response_model=DataEnvelope[RuntimeEventList])
def list_events(
    task_id: str,
    after_seq: int = Query(default=0, ge=0),
    task_service: TaskService = Depends(get_task_service),
    event_bus: EventBus = Depends(get_event_bus),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[RuntimeEventList]:
    _task_or_404(task_service, task_id, language)
    items = [RuntimeEvent(**event) for event in event_bus.get_events_after_seq(task_id, after_seq)]
    return DataEnvelope(data=RuntimeEventList(items=items, total=len(items)))
