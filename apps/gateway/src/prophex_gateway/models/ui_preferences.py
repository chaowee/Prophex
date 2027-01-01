from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

from prophex_gateway.contracts.generated import UiPreferenceKey

__all__ = ["UiPreferenceKey", "UiPreferenceRecord", "UiPreferenceUpdateRequest"]


class UiPreferenceRecord(BaseModel):
    key: str
    payload: Any
    updated_at: str


class UiPreferenceUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payload: Any
