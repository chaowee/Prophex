from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from fastapi import APIRouter, Depends, Query

from prophex_gateway.api.deps import (
    get_alert_service,
    get_diagnostics_export_service,
    get_diagnostics_service,
    get_log_service,
    get_network_reconnect_service,
    get_output_language,
    get_readiness_service,
    get_runtime_started_at,
    get_runtime_status,
    get_server_exit_requester,
    get_settings_service,
    get_ui_preference_service,
    require_local_token,
)
from prophex_gateway.contracts.desktop_copy_generated import desktop_copy_text
from prophex_gateway.contracts.generated import OutputLanguage
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.models.system import (
    DiagnosticsExportResponse,
    DiagnosticsSummary,
    MigrationsStatus,
    RuntimeStatus,
    ShutdownResponse,
    SystemLogEntry,
    TraySummaryCopy,
    TraySummaryMenuCopy,
    TraySummaryNotificationCopy,
    TraySummaryResponse,
    TrayUnreadAlertBrief,
)
from prophex_gateway.services.alerts.alert_service import AlertService
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.network_reconnect import NetworkReconnectService
from prophex_gateway.services.infra.ui_preferences_service import UiPreferenceService
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.system.diagnostics_export_service import DiagnosticsExportService
from prophex_gateway.services.system.diagnostics_service import DiagnosticsService
from prophex_gateway.services.system.readiness_service import ReadinessService

router = APIRouter(prefix="/api/v1", tags=["system"], dependencies=[Depends(require_local_token)])


@router.get("/runtime/status", response_model=DataEnvelope[RuntimeStatus])
def runtime_status(
    status: RuntimeStatus = Depends(get_runtime_status),
) -> DataEnvelope[RuntimeStatus]:
    return DataEnvelope(data=status)


@router.get("/diagnostics/summary", response_model=DataEnvelope[DiagnosticsSummary])
def diagnostics_summary(
    refresh: bool = Query(default=False),
    probe_model: bool = Query(default=False),
    diagnostics_service: DiagnosticsService = Depends(get_diagnostics_service),
    readiness_service: ReadinessService | None = Depends(get_readiness_service),
    network_reconnect_service: NetworkReconnectService = Depends(get_network_reconnect_service),
) -> DataEnvelope[DiagnosticsSummary]:
    if refresh and readiness_service is not None:
        network_reconnect_service.reconnect()
    elif probe_model and readiness_service is not None:
        # 独立于 refresh：仅供前端心跳刷新模型连通性，避免顺带触发行情探测。
        readiness_service.probe_model_connectivity()
    return DataEnvelope(data=diagnostics_service.build_summary(force_local_checks=refresh))


@router.get("/system/logs", response_model=ListEnvelope[SystemLogEntry])
def system_logs(
    limit: int = Query(default=50, ge=1, le=500),
    log_service: LogService = Depends(get_log_service),
) -> ListEnvelope[SystemLogEntry]:
    items = log_service.list_recent(limit=limit)
    return ListEnvelope(items=items, total=len(items))


@router.get("/system/migrations", response_model=DataEnvelope[MigrationsStatus])
def system_migrations(
    diagnostics_service: DiagnosticsService = Depends(get_diagnostics_service),
    settings_service: SettingsService = Depends(get_settings_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[MigrationsStatus]:
    migration_state = diagnostics_service.migration_state
    up_to_date = migration_state.status == "applied"
    return DataEnvelope(
        data=MigrationsStatus(
            app_version=settings_service.app_version,
            schema_version=migration_state.version,
            status="up_to_date" if up_to_date else "migration_failed",
            last_migrated_at=migration_state.applied_at,
            message=resolve_error_message(
                "migration_none" if up_to_date else "migration_pending", language
            ),
        )
    )


@router.post("/system/diagnostics/export", response_model=DiagnosticsExportResponse)
def diagnostics_export(
    diagnostics_service: DiagnosticsService = Depends(get_diagnostics_service),
    diagnostics_export_service: DiagnosticsExportService = Depends(get_diagnostics_export_service),
    started_at: datetime = Depends(get_runtime_started_at),
    language: OutputLanguage = Depends(get_output_language),
) -> DiagnosticsExportResponse:
    return diagnostics_export_service.export_bundle(
        started_at,
        diagnostics_service.migration_state,
        language,
    )


def _tray_summary_copy(language: OutputLanguage) -> TraySummaryCopy:
    def text(key: str) -> str:
        return desktop_copy_text(key, language)

    return TraySummaryCopy(
        tooltip_starting=text("tray.tooltip.starting"),
        tooltip_idle=text("tray.tooltip.idle"),
        tooltip_unread=text("tray.tooltip.unread"),
        tooltip_armed=text("tray.tooltip.armed"),
        status_starting=text("tray.status.starting"),
        status_unread=text("tray.status.unread"),
        status_no_armed=text("tray.status.no_armed"),
        status_monitoring=text("tray.status.monitoring"),
        status_waiting=text("tray.status.waiting"),
        menu=TraySummaryMenuCopy(
            open=text("tray.menu.open"),
            sound_on=text("tray.menu.sound_on"),
            sound_off=text("tray.menu.sound_off"),
            open_data=text("tray.menu.open_data"),
            quit=text("tray.menu.quit"),
            latest=text("tray.menu.latest"),
            ack_all=text("tray.menu.ack_all"),
        ),
        notifications=TraySummaryNotificationCopy(
            alert_title=text("notification.alert.title"),
            alert_offline_title=text("notification.alert_offline.title"),
            alert_body=text("notification.alert.body"),
            offline_title=text("notification.offline.title"),
            offline_body=text("notification.offline.body"),
            tray_title=text("notification.tray.title"),
            tray_body=text("notification.tray.body"),
            watchdog_title=text("notification.watchdog.title"),
            watchdog_body=text("notification.watchdog.body"),
        ),
    )


@router.get("/system/tray-summary", response_model=DataEnvelope[TraySummaryResponse])
def system_tray_summary(
    settings_service: SettingsService = Depends(get_settings_service),
    ui_preference_service: UiPreferenceService = Depends(get_ui_preference_service),
    alert_service: AlertService = Depends(get_alert_service),
) -> DataEnvelope[TraySummaryResponse]:
    """供桌面托盘单次轮询的轻量聚合快照：合并界面语言、提醒静音与未读/设防提醒摘要。"""
    language = settings_service.output_language()
    sound_muted = False
    for pref in ui_preference_service.list():
        if pref.key == "alert_sound_muted":
            sound_muted = pref.payload is True
            break

    alerts = alert_service.list_alerts()
    armed_count = sum(1 for item in alerts if item.status == "armed")
    unread_items = sorted(
        (
            item
            for item in alerts
            if item.status in ("triggered", "triggered_offline") and not item.acknowledged
        ),
        key=lambda item: item.updated_at,
        reverse=True,
    )
    offline_unread_ids = [
        item.alert_id for item in unread_items if item.status == "triggered_offline"
    ]
    latest_unread = (
        TrayUnreadAlertBrief(
            alert_id=unread_items[0].alert_id,
            symbol=unread_items[0].symbol,
            label=unread_items[0].label,
            price=unread_items[0].triggered_price or unread_items[0].price_low,
        )
        if unread_items
        else None
    )
    return DataEnvelope(
        data=TraySummaryResponse(
            language=language,
            sound_muted=sound_muted,
            armed_count=armed_count,
            unread_count=len(unread_items),
            offline_unread_ids=offline_unread_ids,
            latest_unread=latest_unread,
            tray_copy=_tray_summary_copy(language),
        )
    )


@router.post("/system/shutdown", response_model=ShutdownResponse)
def system_shutdown(
    request_exit: Callable[[], bool] = Depends(get_server_exit_requester),
) -> ShutdownResponse:
    """受本机令牌保护的优雅停机端点：解决 Windows 跨控制台信号不可达导致的强杀问题。"""
    return ShutdownResponse(ok=True, accepted=request_exit())
