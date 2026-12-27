from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from prophex_gateway.api.deps import get_alert_service, get_output_language, require_local_token
from prophex_gateway.api.routers._shared import raise_api_error
from prophex_gateway.contracts.generated import (
    OutputLanguage,
)
from prophex_gateway.localization import localize
from prophex_gateway.models.alerts import (
    MAX_ALERTS_TOTAL,
    PriceAlertAcknowledgeAllResponse,
    PriceAlertCreateRequest,
    PriceAlertResponse,
)
from prophex_gateway.models.chart_objects import normalize_chart_symbol
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.services.alerts.alert_service import AlertService

router = APIRouter(
    prefix="/api/v1/alerts",
    tags=["alerts"],
    dependencies=[Depends(require_local_token)],
)


@router.get("", response_model=ListEnvelope[PriceAlertResponse])
def list_price_alerts(
    symbol: str | None = Query(default=None),
    alert_service: AlertService = Depends(get_alert_service),
    language: OutputLanguage = Depends(get_output_language),
) -> ListEnvelope[PriceAlertResponse]:
    normalized: str | None = None
    if symbol is not None and symbol.strip():
        try:
            normalized = normalize_chart_symbol(symbol)
        except ValueError as exc:
            raise_api_error(
                422,
                "invalid_symbol",
                localize("alerts.invalid_symbol", language),
                cause=exc,
            )
    items = alert_service.list_alerts(symbol=normalized)
    return ListEnvelope(items=items, total=len(items))


@router.post("", response_model=DataEnvelope[PriceAlertResponse])
def create_price_alert(
    payload: PriceAlertCreateRequest,
    alert_service: AlertService = Depends(get_alert_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[PriceAlertResponse]:
    try:
        return DataEnvelope(data=alert_service.create_alert(payload))
    except ValueError as exc:
        if str(exc) == "alert_limit_exceeded":
            msg = localize("alerts.limit_exceeded", language, max=MAX_ALERTS_TOTAL)
            raise_api_error(409, "alert_limit_exceeded", msg, cause=exc)
        raise_api_error(
            422,
            "alert_invalid_price",
            localize("alerts.invalid_price", language),
            cause=exc,
        )


@router.post("/acknowledge-all", response_model=DataEnvelope[PriceAlertAcknowledgeAllResponse])
def acknowledge_all_price_alerts(
    symbol: str | None = Query(default=None),
    alert_service: AlertService = Depends(get_alert_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[PriceAlertAcknowledgeAllResponse]:
    normalized: str | None = None
    if symbol is not None and symbol.strip():
        try:
            normalized = normalize_chart_symbol(symbol)
        except ValueError as exc:
            raise_api_error(
                422,
                "invalid_symbol",
                localize("alerts.invalid_symbol", language),
                cause=exc,
            )
    count = alert_service.acknowledge_all(symbol=normalized)
    return DataEnvelope(data=PriceAlertAcknowledgeAllResponse(acknowledged_count=count))


@router.post("/{alert_id}/rearm", response_model=DataEnvelope[PriceAlertResponse])
def rearm_price_alert(
    alert_id: str,
    alert_service: AlertService = Depends(get_alert_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[PriceAlertResponse]:
    try:
        return DataEnvelope(data=alert_service.rearm_alert(alert_id))
    except KeyError as exc:
        raise_api_error(404, "alert_not_found", localize("alerts.not_found", language), cause=exc)


@router.post("/{alert_id}/acknowledge", response_model=DataEnvelope[PriceAlertResponse])
def acknowledge_price_alert(
    alert_id: str,
    alert_service: AlertService = Depends(get_alert_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[PriceAlertResponse]:
    try:
        return DataEnvelope(data=alert_service.acknowledge_alert(alert_id))
    except KeyError as exc:
        raise_api_error(404, "alert_not_found", localize("alerts.not_found", language), cause=exc)


@router.delete("/{alert_id}", response_model=DataEnvelope[bool])
def delete_price_alert(
    alert_id: str,
    alert_service: AlertService = Depends(get_alert_service),
) -> DataEnvelope[bool]:
    return DataEnvelope(data=alert_service.delete_alert(alert_id))
