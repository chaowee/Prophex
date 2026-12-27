from __future__ import annotations

from fastapi import APIRouter, Depends

from prophex_gateway.api.deps import (
    get_chart_asset_service,
    get_output_language,
    require_local_token,
)
from prophex_gateway.api.routers._shared import raise_api_error
from prophex_gateway.contracts.generated import (
    OutputLanguage,
)
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.chart_objects import (
    MAX_ASSETS_PER_SYMBOL,
    ChartAssetCreateRequest,
    ChartAssetResponse,
    ChartAssetRestoreResponse,
    ChartAssetUpdateRequest,
    normalize_chart_symbol,
)
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.services.chart.chart_object_service import ChartAssetService

router = APIRouter(
    prefix="/api/v1/chart/assets",
    tags=["chart-assets"],
    dependencies=[Depends(require_local_token)],
)


def _validated_symbol(symbol: str, language: OutputLanguage) -> str:
    try:
        return normalize_chart_symbol(symbol)
    except ValueError as exc:
        raise_api_error(
            422,
            "invalid_symbol",
            resolve_error_message("asset_invalid_symbol", language),
            cause=exc,
        )


@router.get("", response_model=ListEnvelope[ChartAssetResponse])
def list_chart_assets(
    symbol: str,
    include_deleted: bool = False,
    chart_asset_service: ChartAssetService = Depends(get_chart_asset_service),
    language: OutputLanguage = Depends(get_output_language),
) -> ListEnvelope[ChartAssetResponse]:
    items = chart_asset_service.list_assets(
        _validated_symbol(symbol, language), include_deleted=include_deleted
    )
    return ListEnvelope(items=items, total=len(items))


@router.post("", response_model=DataEnvelope[ChartAssetResponse])
def create_chart_asset(
    payload: ChartAssetCreateRequest,
    chart_asset_service: ChartAssetService = Depends(get_chart_asset_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ChartAssetResponse]:
    try:
        return DataEnvelope(data=chart_asset_service.create_asset(payload))
    except ValueError as exc:
        if str(exc) == "chart_asset_limit_exceeded":
            raise_api_error(
                409,
                "chart_asset_limit_exceeded",
                resolve_error_message(
                    "chart_asset_limit_exceeded", language, max=MAX_ASSETS_PER_SYMBOL
                ),
                cause=exc,
            )
        raise_api_error(
            409,
            "chart_asset_id_conflict",
            resolve_error_message("chart_asset_id_conflict", language),
            cause=exc,
        )


@router.patch("/{asset_id}", response_model=DataEnvelope[ChartAssetResponse])
def update_chart_asset(
    asset_id: str,
    payload: ChartAssetUpdateRequest,
    chart_asset_service: ChartAssetService = Depends(get_chart_asset_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ChartAssetResponse]:
    try:
        return DataEnvelope(data=chart_asset_service.update_asset(asset_id, payload))
    except KeyError as exc:
        raise_api_error(
            404,
            "chart_asset_not_found",
            resolve_error_message("chart_asset_not_found", language),
            cause=exc,
        )
    except ValueError as exc:
        raise_api_error(
            409,
            "chart_asset_version_conflict",
            resolve_error_message("chart_asset_version_conflict", language),
            cause=exc,
        )


@router.delete("/{asset_id}", response_model=DataEnvelope[bool])
def delete_chart_asset(
    asset_id: str, chart_asset_service: ChartAssetService = Depends(get_chart_asset_service)
) -> DataEnvelope[bool]:
    return DataEnvelope(data=chart_asset_service.delete_asset(asset_id))


@router.post("/{asset_id}/restore", response_model=DataEnvelope[ChartAssetRestoreResponse])
def restore_chart_asset(
    asset_id: str,
    chart_asset_service: ChartAssetService = Depends(get_chart_asset_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ChartAssetRestoreResponse]:
    try:
        restored = chart_asset_service.restore_asset(asset_id)
    except ValueError as exc:
        if str(exc) == "chart_asset_limit_exceeded":
            raise_api_error(
                409,
                "chart_asset_limit_exceeded",
                resolve_error_message(
                    "chart_asset_limit_exceeded", language, max=MAX_ASSETS_PER_SYMBOL
                ),
                cause=exc,
            )
        raise
    if restored is None:
        raise_api_error(
            404,
            "chart_asset_not_found",
            resolve_error_message("chart_asset_not_found_recover", language),
        )
    return DataEnvelope(data=restored)
