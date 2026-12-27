from __future__ import annotations

import hmac
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, TypeVar, cast

from fastapi import Depends, Header, HTTPException, Request, WebSocket, status

from prophex_gateway.config import AppSettings
from prophex_gateway.contracts.generated import OutputLanguage
from prophex_gateway.localization import bound_output_language
from prophex_gateway.models.system import RuntimeStatus
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.runtime_research import ResearchSubsystem
from prophex_gateway.services.alerts.alert_event_channel import AlertEventChannel
from prophex_gateway.services.alerts.alert_service import AlertService
from prophex_gateway.services.analysis.analysis_orchestrator_service import (
    AnalysisOrchestratorService,
)
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.chat.agent_loop import ChatAgentLoop
from prophex_gateway.services.chat.attachments import ChatAttachmentService
from prophex_gateway.services.chat.indicator_preferences import ChatIndicatorResolver
from prophex_gateway.services.chat.session_store import ChatSessionStore
from prophex_gateway.services.chat.turn_bus import ChatEventBroker, ChatTurnRegistry
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.network_reconnect import NetworkReconnectService
from prophex_gateway.services.infra.protocols import IndicatorDebugStoreReader
from prophex_gateway.services.infra.provider_registry_service import DeepSeekProviderClient
from prophex_gateway.services.infra.storage_research import ResearchRepository
from prophex_gateway.services.infra.ui_preferences_service import UiPreferenceService
from prophex_gateway.services.market.market_download_service import MarketDownloadService
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market.market_storage_service import MarketStorageService
from prophex_gateway.services.market.market_stream_service import MarketStreamService
from prophex_gateway.services.recognition.recognition_service import RecognitionService
from prophex_gateway.services.report.report_outcome_service import ReportOutcomeService
from prophex_gateway.services.report.report_service import ReportService
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.system.diagnostics_export_service import DiagnosticsExportService
from prophex_gateway.services.system.diagnostics_service import DiagnosticsService
from prophex_gateway.services.system.readiness_service import ReadinessService
from prophex_gateway.services.task.task_service import TaskService
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFactsService
from prophex_gateway.services.trading.watchlist_service import WatchlistService

T = TypeVar("T")


def get_runtime(request: Request) -> GatewayRuntime:
    # FastAPI 的 app.state 是无类型的（Any），按组合根契约显式收窄。
    return cast(GatewayRuntime, request.app.state.runtime)


def _required(value: T | None) -> T:
    if value is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="gateway_starting",
        )
    return value


def output_language_of_runtime(runtime: GatewayRuntime) -> OutputLanguage:
    """从 runtime 读当前语言；settings_service 还没装配时按 zh-CN 兜底。"""
    service = runtime.settings_service
    if service is None:
        return "zh-CN"
    return service.output_language()


def get_output_language(runtime: GatewayRuntime = Depends(get_runtime)) -> OutputLanguage:
    """当前请求语言：请求中间件已绑定 ContextVar 时沿用绑定值，否则读保存的设置。"""
    return bound_output_language() or output_language_of_runtime(runtime)


def require_local_token(
    x_prophex_token: Annotated[str | None, Header(alias="X-Prophex-Token")] = None,
    runtime: GatewayRuntime = Depends(get_runtime),
) -> None:
    if not x_prophex_token or not hmac.compare_digest(x_prophex_token, runtime.settings.token):
        # 401 响应携带 WWW-Authenticate 头（RFC 7235），指明鉴权方案。
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid_local_token",
            headers={"WWW-Authenticate": 'Bearer realm="prophex"'},
        )


def get_settings_service(runtime: GatewayRuntime = Depends(get_runtime)) -> SettingsService:
    return _required(runtime.settings_service)


def get_readiness_service(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> ReadinessService | None:
    return runtime.readiness_service


def get_diagnostics_service(runtime: GatewayRuntime = Depends(get_runtime)) -> DiagnosticsService:
    return _required(runtime.diagnostics_service)


def get_diagnostics_export_service(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> DiagnosticsExportService:
    return _required(runtime.diagnostics_export_service)


def get_log_service(runtime: GatewayRuntime = Depends(get_runtime)) -> LogService:
    return runtime.log_service


def get_alert_service(runtime: GatewayRuntime = Depends(get_runtime)) -> AlertService:
    return runtime.alert_service


def get_chart_asset_service(runtime: GatewayRuntime = Depends(get_runtime)) -> ChartAssetService:
    return runtime.chart_asset_service


def get_market_service(runtime: GatewayRuntime = Depends(get_runtime)) -> MarketService:
    return runtime.market_service


def get_objective_facts_service(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> ObjectiveFactsService:
    return runtime.objective_facts_service


def get_market_download_service(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> MarketDownloadService:
    return runtime.market_download_service


def get_market_storage_service(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> MarketStorageService:
    return runtime.market_storage_service


def get_market_stream_service(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> MarketStreamService:
    return runtime.market_stream_service


def get_recognition_service(runtime: GatewayRuntime = Depends(get_runtime)) -> RecognitionService:
    return runtime.recognition_service


def get_report_service(runtime: GatewayRuntime = Depends(get_runtime)) -> ReportService:
    return runtime.report_service


def get_report_outcome_service(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> ReportOutcomeService:
    return runtime.report_outcome_service


def get_research_repository(runtime: GatewayRuntime = Depends(get_runtime)) -> ResearchRepository:
    return runtime.research_repository


def get_research_subsystem(runtime: GatewayRuntime = Depends(get_runtime)) -> ResearchSubsystem:
    return runtime.research


def get_task_service(runtime: GatewayRuntime = Depends(get_runtime)) -> TaskService:
    return runtime.task_service


def get_event_bus(runtime: GatewayRuntime = Depends(get_runtime)) -> EventBus:
    return runtime.event_bus


def get_ui_preference_service(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> UiPreferenceService:
    return runtime.ui_preference_service


def get_watchlist_service(runtime: GatewayRuntime = Depends(get_runtime)) -> WatchlistService:
    return runtime.watchlist_service


def get_provider_registry_service(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> DeepSeekProviderClient:
    return runtime.provider_registry_service


def get_analysis_orchestrator_service(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> AnalysisOrchestratorService:
    return runtime.analysis_orchestrator_service


def get_chat_store(runtime: GatewayRuntime = Depends(get_runtime)) -> ChatSessionStore:
    return runtime.chat_store


def get_chat_event_broker(runtime: GatewayRuntime = Depends(get_runtime)) -> ChatEventBroker:
    return runtime.chat_event_broker


def get_chat_turn_registry(runtime: GatewayRuntime = Depends(get_runtime)) -> ChatTurnRegistry:
    return runtime.chat_turn_registry


def get_chat_attachments(runtime: GatewayRuntime = Depends(get_runtime)) -> ChatAttachmentService:
    return runtime.chat_attachments


def get_chat_agent_loop(runtime: GatewayRuntime = Depends(get_runtime)) -> ChatAgentLoop | None:
    return runtime.chat_agent_loop


def get_network_reconnect_service(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> NetworkReconnectService:
    return runtime.network_reconnect_service


def get_market_data_store(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> IndicatorDebugStoreReader:
    return runtime.market_data_store


def get_chat_indicator_resolver(
    ui_preferences: UiPreferenceService = Depends(get_ui_preference_service),
    log_service: LogService = Depends(get_log_service),
) -> ChatIndicatorResolver:
    return ChatIndicatorResolver(ui_preferences, log_service)


def get_runtime_status(runtime: GatewayRuntime = Depends(get_runtime)) -> RuntimeStatus:
    return runtime.runtime_status_service.build()


def get_runtime_started_at(runtime: GatewayRuntime = Depends(get_runtime)) -> datetime:
    return runtime.started_at


def get_server_exit_requester(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> Callable[[], bool]:
    return runtime.request_server_exit


def get_websocket_runtime(websocket: WebSocket) -> GatewayRuntime:
    return cast(GatewayRuntime, websocket.app.state.runtime)


def get_websocket_settings(
    runtime: GatewayRuntime = Depends(get_websocket_runtime),
) -> AppSettings:
    return runtime.settings


def get_websocket_market_stream_service(
    runtime: GatewayRuntime = Depends(get_websocket_runtime),
) -> MarketStreamService:
    return runtime.market_stream_service


def get_websocket_alert_event_channel(
    runtime: GatewayRuntime = Depends(get_websocket_runtime),
) -> AlertEventChannel:
    return runtime.alert_event_channel
