from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from prophex_gateway.api.deps import get_output_language, get_runtime, require_local_token
from prophex_gateway.api.routers._shared import raise_api_error
from prophex_gateway.localization import OutputLanguage, resolve_error_message
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.models.report_outcome import ReportPlanOutcome
from prophex_gateway.models.reports import (
    AnalysisReport,
    ReportDeleteResponse,
    ReportDetailResponse,
    ReportListItem,
)
from prophex_gateway.runtime import GatewayRuntime

router = APIRouter(prefix="/api/v1", tags=["reports"], dependencies=[Depends(require_local_token)])


def _report_or_404(
    runtime: GatewayRuntime, report_id: str, language: OutputLanguage
) -> AnalysisReport:
    try:
        return runtime.report_service.get(report_id)
    except KeyError as exc:
        raise_api_error(
            404,
            "report_not_found",
            resolve_error_message("report_not_found", language),
            cause=exc,
        )


@router.get("/reports", response_model=ListEnvelope[ReportListItem])
def list_reports(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    symbol: str | None = Query(default=None),
    runtime: GatewayRuntime = Depends(get_runtime),
) -> ListEnvelope[ReportListItem]:
    normalized_symbol = symbol.strip().upper() if symbol and symbol.strip() else None
    items, total = runtime.report_service.list(limit=limit, offset=offset, symbol=normalized_symbol)
    return ListEnvelope(items=items, total=total)


@router.get("/reports/{report_id}", response_model=DataEnvelope[ReportDetailResponse])
def get_report(
    report_id: str,
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ReportDetailResponse]:
    return DataEnvelope(
        data=ReportDetailResponse.model_validate(
            _report_or_404(runtime, report_id, language).model_dump(mode="json")
        )
    )


@router.get("/reports/{report_id}/outcome", response_model=DataEnvelope[ReportPlanOutcome])
def get_report_outcome(
    report_id: str,
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ReportPlanOutcome]:
    report = _report_or_404(runtime, report_id, language)
    return DataEnvelope(data=runtime.report_outcome_service.evaluate(report))


@router.delete("/reports/{report_id}", response_model=DataEnvelope[ReportDeleteResponse])
def delete_report(
    report_id: str,
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ReportDeleteResponse]:
    try:
        runtime.report_service.delete(report_id)
    except KeyError as exc:
        raise_api_error(
            404,
            "report_not_found",
            resolve_error_message("report_not_found", language),
            cause=exc,
        )
    except ValueError as exc:
        reason = str(exc)
        raise_api_error(
            409, reason, resolve_error_message(reason, language, fallback=reason), cause=exc
        )
    return DataEnvelope(data=ReportDeleteResponse(report_id=report_id, deleted=True))
