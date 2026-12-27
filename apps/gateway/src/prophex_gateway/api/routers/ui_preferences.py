from __future__ import annotations

from fastapi import APIRouter, Depends

from prophex_gateway.api.deps import get_ui_preference_service, require_local_token
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.models.ui_preferences import (
    UiPreferenceKey,
    UiPreferenceRecord,
    UiPreferenceUpdateRequest,
)
from prophex_gateway.services.infra.ui_preferences_service import UiPreferenceService

router = APIRouter(
    prefix="/api/v1/ui-preferences",
    tags=["ui-preferences"],
    dependencies=[Depends(require_local_token)],
)


@router.get("", response_model=ListEnvelope[UiPreferenceRecord])
def list_ui_preferences(
    ui_preference_service: UiPreferenceService = Depends(get_ui_preference_service),
) -> ListEnvelope[UiPreferenceRecord]:
    items = ui_preference_service.list()
    return ListEnvelope(items=items, total=len(items))


@router.put("/{key}", response_model=DataEnvelope[UiPreferenceRecord])
def save_ui_preference(
    key: UiPreferenceKey,
    request: UiPreferenceUpdateRequest,
    ui_preference_service: UiPreferenceService = Depends(get_ui_preference_service),
) -> DataEnvelope[UiPreferenceRecord]:
    return DataEnvelope(data=ui_preference_service.save(key, request.payload))
