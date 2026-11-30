from __future__ import annotations

from fastapi import APIRouter, Depends

from prophex_gateway.api.deps import get_runtime, require_local_token
from prophex_gateway.models.chart_objects import (
    ChartAssetKind,
    ChartToolPreferenceRequest,
    ChartToolPreferenceResponse,
)
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.runtime import GatewayRuntime

router = APIRouter(tags=["chart-workspace"], dependencies=[Depends(require_local_token)])


@router.get("/api/v1/chart-preferences", response_model=ListEnvelope[ChartToolPreferenceResponse])
def list_chart_preferences(
    runtime: GatewayRuntime = Depends(get_runtime),
) -> ListEnvelope[ChartToolPreferenceResponse]:
    items = runtime.chart_asset_service.list_preferences()
    return ListEnvelope(items=items, total=len(items))


@router.put(
    "/api/v1/chart-preferences/{tool}", response_model=DataEnvelope[ChartToolPreferenceResponse]
)
def save_chart_preference(
    tool: ChartAssetKind,
    payload: ChartToolPreferenceRequest,
    runtime: GatewayRuntime = Depends(get_runtime),
) -> DataEnvelope[ChartToolPreferenceResponse]:
    return DataEnvelope(data=runtime.chart_asset_service.save_preference(tool, payload))
