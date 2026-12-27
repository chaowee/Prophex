from __future__ import annotations

from fastapi import APIRouter, Depends

from prophex_gateway.api.deps import get_chart_asset_service, require_local_token
from prophex_gateway.contracts.generated import (
    ChartAssetKind,
)
from prophex_gateway.models.chart_objects import (
    ChartToolPreferenceRequest,
    ChartToolPreferenceResponse,
)
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.services.chart.chart_object_service import ChartAssetService

router = APIRouter(tags=["chart-workspace"], dependencies=[Depends(require_local_token)])


@router.get("/api/v1/chart-preferences", response_model=ListEnvelope[ChartToolPreferenceResponse])
def list_chart_preferences(
    chart_asset_service: ChartAssetService = Depends(get_chart_asset_service),
) -> ListEnvelope[ChartToolPreferenceResponse]:
    items = chart_asset_service.list_preferences()
    return ListEnvelope(items=items, total=len(items))


@router.put(
    "/api/v1/chart-preferences/{tool}", response_model=DataEnvelope[ChartToolPreferenceResponse]
)
def save_chart_preference(
    tool: ChartAssetKind,
    payload: ChartToolPreferenceRequest,
    chart_asset_service: ChartAssetService = Depends(get_chart_asset_service),
) -> DataEnvelope[ChartToolPreferenceResponse]:
    return DataEnvelope(data=chart_asset_service.save_preference(tool, payload))
