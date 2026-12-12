from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

#: 界面偏好 key 白名单。payload 的形状由前端持有（同一份偏好只有一个校验器），
#: 网关只负责按 key 存取，避免把图表/聊天 schema 抄成第二份。
UiPreferenceKey = Literal[
    "alert_sound_muted",
    "analysis_custom_indicators",
    "analysis_indicator_mode",
    "analysis_indicator_preset",
    "chart_indicators",
    "chart_layer_view",
    "chart_right_margin",
    "chat_tabs",
    "market_data_onboarding",
    "workspace_view",
]


class UiPreferenceRecord(BaseModel):
    key: str
    payload: Any
    updated_at: str


class UiPreferenceUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payload: Any
