"""运行时状态快照：把设置、迁移状态与就绪服务聚合成一个只读视图。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import cast

from prophex_gateway.config import AppSettings
from prophex_gateway.contracts.generated import RuntimeMode, StatusCode
from prophex_gateway.models.system import ReadinessStatus, RuntimeStatus
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import StorageLifecycle
from prophex_gateway.services.system.diagnostics_service import DiagnosticsService
from prophex_gateway.services.system.readiness_service import ReadinessService


class RuntimeStatusService:
    def __init__(
        self,
        *,
        settings: AppSettings,
        started_at: datetime,
        storage: StorageLifecycle,
        diagnostics_provider: Callable[[], DiagnosticsService | None],
        readiness_provider: Callable[[], ReadinessService | None],
        log_service: LogService,
    ) -> None:
        self._settings = settings
        self._started_at = started_at
        self._storage = storage
        self._diagnostics_provider = diagnostics_provider
        self._readiness_provider = readiness_provider
        self._log_service = log_service

    def build(self) -> RuntimeStatus:
        migration_state = self._storage.get_migration_state()
        diagnostics_service = self._diagnostics_provider()
        if diagnostics_service is not None:
            readiness_status: ReadinessStatus = diagnostics_service.build_summary().overall_status
        else:
            self._log_service.warning(
                "gateway.runtime",
                "diagnostics_service not initialized, falling back to 'unknown'",
            )
            readiness_status = "unknown"
        readiness_service = self._readiness_provider()
        if readiness_service is not None:
            runtime_mode: str = readiness_service.runtime_mode
        else:
            self._log_service.warning(
                "gateway.runtime",
                "readiness_service not initialized, falling back to 'unknown'",
            )
            runtime_mode = "unknown"

        status_code: StatusCode | None = None
        if readiness_status == "ok":
            status_code = StatusCode.RUNTIME_OK
        elif readiness_status == "attention":
            status_code = StatusCode.RUNTIME_ATTENTION
        elif readiness_status == "fail":
            status_code = StatusCode.RUNTIME_FAIL

        return RuntimeStatus(
            app_name=self._settings.app_name,
            version=self._settings.version,
            environment=self._settings.environment,
            runtime_mode=cast(RuntimeMode, runtime_mode),
            readiness_status=readiness_status,
            started_at=self._started_at,
            state_dir=str(self._settings.paths.state_dir),
            discovery_file=str(self._settings.paths.discovery_file),
            database_file=str(self._settings.paths.database_file),
            schema_version=migration_state.version,
            migration_status=migration_state.status,
            token_required=True,
            status_code=status_code,
        )
