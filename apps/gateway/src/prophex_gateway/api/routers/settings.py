from __future__ import annotations

from fastapi import APIRouter, Body, Depends

from prophex_gateway.api.deps import (
    get_analysis_orchestrator_service,
    get_output_language,
    get_provider_registry_service,
    get_readiness_service,
    get_settings_service,
    get_task_service,
    require_local_token,
)
from prophex_gateway.api.routers._shared import raise_api_error
from prophex_gateway.contracts.generated import (
    OutputLanguage,
)
from prophex_gateway.error_codes import (
    BASE_URL_CHANGED_REQUIRES_API_KEY,
    PROMPT_TEMPLATES_ARE_NOT_EDITABLE,
)
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.common import DataEnvelope
from prophex_gateway.models.settings import (
    DeepSeekModelSettings,
    ModelProbeRequest,
    SettingsActionResponse,
    SettingsData,
    SettingsUpdateRequest,
    WorkflowDefaults,
)
from prophex_gateway.services.analysis.analysis_orchestrator_service import (
    AnalysisOrchestratorService,
)
from prophex_gateway.services.infra.provider_registry_service import DeepSeekProviderClient
from prophex_gateway.services.settings.settings_service import (
    BaseUrlChangedRequiresKeyError,
    PromptTemplatesNotEditableError,
    SettingsService,
)
from prophex_gateway.services.system.readiness_service import ReadinessService
from prophex_gateway.services.task.task_service import TaskService

router = APIRouter(
    prefix="/api/v1/settings", tags=["settings"], dependencies=[Depends(require_local_token)]
)


def _public_model(model: DeepSeekModelSettings) -> DeepSeekModelSettings:
    return model.model_copy(update={"api_key": None, "api_key_present": bool(model.api_key)})


def _apply_workflow_runtime_settings(
    *,
    provider_registry_service: DeepSeekProviderClient,
    analysis_orchestrator_service: AnalysisOrchestratorService,
    task_service: TaskService,
    previous: WorkflowDefaults,
    current: WorkflowDefaults,
) -> None:
    if current.provider_request_timeout_seconds != previous.provider_request_timeout_seconds:
        provider_registry_service.update_request_timeout(
            float(current.provider_request_timeout_seconds)
        )
    if current.analysis_global_timeout_seconds != previous.analysis_global_timeout_seconds:
        analysis_orchestrator_service.set_global_timeout(current.analysis_global_timeout_seconds)
    if current.queue_timeout_seconds != previous.queue_timeout_seconds:
        task_service.update_queue_timeout(current.queue_timeout_seconds)


@router.get("", response_model=DataEnvelope[SettingsData])
def get_settings(
    settings_service: SettingsService = Depends(get_settings_service),
) -> DataEnvelope[SettingsData]:
    return DataEnvelope(data=settings_service.get())


@router.put("", response_model=DataEnvelope[SettingsData])
def update_settings(
    payload: SettingsUpdateRequest,
    settings_service: SettingsService = Depends(get_settings_service),
    readiness_service: ReadinessService | None = Depends(get_readiness_service),
    provider_registry_service: DeepSeekProviderClient = Depends(get_provider_registry_service),
    analysis_orchestrator_service: AnalysisOrchestratorService = Depends(
        get_analysis_orchestrator_service
    ),
    task_service: TaskService = Depends(get_task_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[SettingsData]:
    previous = settings_service.workflow_defaults()
    previous_model_signature = settings_service.model_signature()
    try:
        settings_service.update(payload)
    except BaseUrlChangedRequiresKeyError as exc:
        raise_api_error(
            422,
            BASE_URL_CHANGED_REQUIRES_API_KEY,
            resolve_error_message("base_url_changed_requires_api_key", language),
            cause=exc,
        )
    except PromptTemplatesNotEditableError as exc:
        # 角色提示词由代码拥有：带了改动的模板整次拒绝，而不是静默忽略。
        raise_api_error(
            422,
            PROMPT_TEMPLATES_ARE_NOT_EDITABLE,
            resolve_error_message(
                "prompt_templates_not_editable", language, roles="、".join(exc.changed)
            ),
            cause=exc,
        )
    current = settings_service.workflow_defaults()
    _apply_workflow_runtime_settings(
        provider_registry_service=provider_registry_service,
        analysis_orchestrator_service=analysis_orchestrator_service,
        task_service=task_service,
        previous=previous,
        current=current,
    )
    if readiness_service and settings_service.model_signature() != previous_model_signature:
        # 仅在模型调用签名实际变化时同步刷新模型就绪态，避免保存语言/超时/单笔风险等非模型配置时
        # 被外部网络探测阻塞。
        if settings_service.get_model().api_key is None:
            readiness_service.mark_model_unconfigured()
        else:
            readiness_service.probe_model_connectivity()
    return DataEnvelope(data=settings_service.get())


@router.post("/reset", response_model=DataEnvelope[SettingsData])
def reset_settings(
    settings_service: SettingsService = Depends(get_settings_service),
    readiness_service: ReadinessService | None = Depends(get_readiness_service),
    provider_registry_service: DeepSeekProviderClient = Depends(get_provider_registry_service),
    analysis_orchestrator_service: AnalysisOrchestratorService = Depends(
        get_analysis_orchestrator_service
    ),
    task_service: TaskService = Depends(get_task_service),
) -> DataEnvelope[SettingsData]:
    previous = settings_service.workflow_defaults()
    reset_data = settings_service.reset()
    _apply_workflow_runtime_settings(
        provider_registry_service=provider_registry_service,
        analysis_orchestrator_service=analysis_orchestrator_service,
        task_service=task_service,
        previous=previous,
        current=reset_data.workflow_defaults,
    )
    if readiness_service:
        readiness_service.mark_model_unconfigured()
    return DataEnvelope(data=settings_service.get())


def _response(
    message: str, model: DeepSeekModelSettings, *, ok: bool = True
) -> SettingsActionResponse:
    public = _public_model(model)
    return SettingsActionResponse(
        ok=ok,
        message=message,
        runtime=public,
        available_models=public.available_models,
    )


@router.post("/model/test", response_model=SettingsActionResponse)
def test_model(
    payload: ModelProbeRequest | None = Body(default=None),
    settings_service: SettingsService = Depends(get_settings_service),
    readiness_service: ReadinessService | None = Depends(get_readiness_service),
    language: OutputLanguage = Depends(get_output_language),
) -> SettingsActionResponse:
    try:
        model = (
            readiness_service.probe_model(payload)
            if readiness_service
            else settings_service.resolve_probe_candidate(payload)[0]
        )
    except BaseUrlChangedRequiresKeyError as exc:
        raise_api_error(
            422,
            BASE_URL_CHANGED_REQUIRES_API_KEY,
            resolve_error_message("base_url_changed_requires_api_key", language),
            cause=exc,
        )
    except ValueError as exc:
        raise_api_error(422, "validation_error", str(exc), cause=exc)
    connected = model.runtime_status == "connected"
    return _response(
        resolve_error_message(
            "settings_test_connected" if connected else "settings_test_failed", language
        ),
        model,
        ok=connected,
    )


@router.post("/model/models", response_model=SettingsActionResponse)
def refresh_models(
    payload: ModelProbeRequest | None = Body(default=None),
    settings_service: SettingsService = Depends(get_settings_service),
    readiness_service: ReadinessService | None = Depends(get_readiness_service),
    language: OutputLanguage = Depends(get_output_language),
) -> SettingsActionResponse:
    try:
        model = (
            readiness_service.refresh_model_models(payload)
            if readiness_service
            else settings_service.resolve_probe_candidate(payload)[0]
        )
    except BaseUrlChangedRequiresKeyError as exc:
        raise_api_error(
            422,
            BASE_URL_CHANGED_REQUIRES_API_KEY,
            resolve_error_message("base_url_changed_requires_api_key", language),
            cause=exc,
        )
    except ValueError as exc:
        raise_api_error(422, "validation_error", str(exc), cause=exc)
    # `refresh_model_models` 探测不通时不抛异常：它回落到已保存的列表并写下 error_message。
    # `ok` 说的是这件事的结果，不是"请求被处理了"。没有 readiness service 时更是什么都没刷新。
    refreshed = readiness_service is not None and model.error_message is None
    message_key = (
        "settings_models_refreshed"
        if refreshed
        else "no_supported_models"
        if model.error_message == "no_supported_models"
        else "settings_models_stale"
    )
    return _response(
        resolve_error_message(message_key, language),
        model,
        ok=refreshed,
    )


@router.post("/model/clear-key", response_model=SettingsActionResponse)
def clear_model_key(
    settings_service: SettingsService = Depends(get_settings_service),
    readiness_service: ReadinessService | None = Depends(get_readiness_service),
    language: OutputLanguage = Depends(get_output_language),
) -> SettingsActionResponse:
    model = settings_service.clear_model_key()
    if readiness_service:
        readiness_service.mark_model_unconfigured()
    return _response(resolve_error_message("settings_key_cleared", language), model)
