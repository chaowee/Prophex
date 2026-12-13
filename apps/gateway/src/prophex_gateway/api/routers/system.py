from __future__ import annotations

from typing import cast

from fastapi import APIRouter, Depends, Query

from prophex_gateway.api.deps import get_output_language, get_runtime, require_local_token
from prophex_gateway.localization import OutputLanguage, resolve_error_message
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.models.system import (
    DiagnosticsExportResponse,
    DiagnosticsSummary,
    MigrationsStatus,
    RuntimeStatus,
    SystemLogEntry,
    TraySummaryResponse,
    TrayUnreadAlertBrief,
)
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.system.diagnostics_export_service import DiagnosticsExportService
from prophex_gateway.services.system.diagnostics_service import DiagnosticsService

router = APIRouter(prefix="/api/v1", tags=["system"], dependencies=[Depends(require_local_token)])


def _diagnostics_service(runtime: GatewayRuntime) -> DiagnosticsService:
    # diagnostic 服务由 GatewayRuntime.startup 装配（恒非 None），路由只在启动后
    # 可达，收敛类型而非运行时守卫。
    return cast(DiagnosticsService, runtime.diagnostics_service)


def _diagnostics_export_service(runtime: GatewayRuntime) -> DiagnosticsExportService:
    return cast(DiagnosticsExportService, runtime.diagnostics_export_service)


@router.get("/runtime/status", response_model=DataEnvelope[RuntimeStatus])
def runtime_status(runtime: GatewayRuntime = Depends(get_runtime)) -> DataEnvelope[RuntimeStatus]:
    return DataEnvelope(data=runtime.status())


@router.get("/diagnostics/summary", response_model=DataEnvelope[DiagnosticsSummary])
def diagnostics_summary(
    refresh: bool = Query(default=False),
    probe_model: bool = Query(default=False),
    runtime: GatewayRuntime = Depends(get_runtime),
) -> DataEnvelope[DiagnosticsSummary]:
    if refresh and runtime.readiness_service is not None:
        runtime.reconnect_upstreams()
    elif probe_model and runtime.readiness_service is not None:
        # 独立于 refresh：仅供前端心跳刷新模型连通性，避免顺带触发行情探测。
        runtime.readiness_service.probe_model_connectivity()
    return DataEnvelope(
        data=_diagnostics_service(runtime).build_summary(force_local_checks=refresh)
    )


@router.get("/system/logs", response_model=ListEnvelope[SystemLogEntry])
def system_logs(
    limit: int = Query(default=50, ge=1, le=500),
    runtime: GatewayRuntime = Depends(get_runtime),
) -> ListEnvelope[SystemLogEntry]:
    items = runtime.log_service.list_recent(limit=limit)
    return ListEnvelope(items=items, total=len(items))


@router.get("/system/migrations", response_model=DataEnvelope[MigrationsStatus])
def system_migrations(
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[MigrationsStatus]:
    migration_state = _diagnostics_service(runtime).migration_state
    up_to_date = migration_state.status == "applied"
    return DataEnvelope(
        data=MigrationsStatus(
            app_version=runtime.settings.version,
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
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DiagnosticsExportResponse:
    return _diagnostics_export_service(runtime).export_bundle(
        runtime.started_at,
        _diagnostics_service(runtime).migration_state,
        language,
    )


@router.get("/system/tray-summary", response_model=DataEnvelope[TraySummaryResponse])
def system_tray_summary(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> DataEnvelope[TraySummaryResponse]:
    """供桌面托盘单次轮询的轻量聚合快照：合并界面语言、提醒静音与未读/设防提醒摘要。"""
    language = (
        runtime.settings_service.output_language()
        if runtime.settings_service is not None
        else "zh-CN"
    )
    sound_muted = False
    for pref in runtime.ui_preference_service.list():
        if pref.key == "alert_sound_muted":
            sound_muted = pref.payload is True
            break

    alerts = runtime.alert_service.list_alerts()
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
        )
    )


@router.post("/system/shutdown")
def system_shutdown(runtime: GatewayRuntime = Depends(get_runtime)) -> dict[str, bool]:
    """受本机令牌保护的优雅停机端点：解决 Windows 跨控制台信号不可达导致的强杀问题。"""
    return {"ok": True, "accepted": runtime.request_server_exit()}
