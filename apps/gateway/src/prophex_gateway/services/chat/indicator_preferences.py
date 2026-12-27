"""会话与识别共用的技术指标偏好解析。"""

from __future__ import annotations

from prophex_gateway.contracts.generated import IndicatorMode
from prophex_gateway.models.technical import IndicatorSpec
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.ui_preferences_service import UiPreferenceService
from prophex_gateway.services.technical.indicator_catalog import resolve_indicator_preferences


class ChatIndicatorResolver:
    def __init__(
        self,
        ui_preferences: UiPreferenceService,
        log_service: LogService | None = None,
    ) -> None:
        self._ui_preferences = ui_preferences
        self._log_service = log_service

    def resolve(self) -> tuple[IndicatorMode, list[IndicatorSpec]]:
        mode, specs, warning = resolve_indicator_preferences(
            self._ui_preferences.get("analysis_indicator_mode"),
            self._ui_preferences.get("analysis_indicator_preset"),
            self._ui_preferences.get("analysis_custom_indicators"),
        )
        if warning is not None and self._log_service is not None:
            self._log_service.warning("gateway.ui_preferences", warning)
        return mode, specs

    def __call__(self) -> tuple[IndicatorMode, list[IndicatorSpec]]:
        return self.resolve()
