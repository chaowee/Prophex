from __future__ import annotations

from fastapi import APIRouter, Depends

from prophex_gateway.api.deps import get_runtime, require_local_token
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.models.ui_preferences import (
    UiPreferenceKey,
    UiPreferenceRecord,
    UiPreferenceUpdateRequest,
)
from prophex_gateway.runtime import GatewayRuntime

router = APIRouter(
    prefix="/api/v1/ui-preferences",
    tags=["ui-preferences"],
    dependencies=[Depends(require_local_token)],
)


@router.get("", response_model=ListEnvelope[UiPreferenceRecord])
def list_ui_preferences(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> ListEnvelope[UiPreferenceRecord]:
    items = runtime.ui_preference_service.list()
    return ListEnvelope(items=items, total=len(items))


@router.put("/{key}", response_model=DataEnvelope[UiPreferenceRecord])
def save_ui_preference(
    key: UiPreferenceKey,
    request: UiPreferenceUpdateRequest,
    runtime: GatewayRuntime = Depends(get_runtime),
) -> DataEnvelope[UiPreferenceRecord]:
    return DataEnvelope(data=runtime.ui_preference_service.save(key, request.payload))
