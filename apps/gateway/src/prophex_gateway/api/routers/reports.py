from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query

from prophex_gateway.api.deps import (
    get_output_language,
    get_report_outcome_service,
    get_report_service,
    get_research_repository,
    require_local_token,
)
from prophex_gateway.api.routers._shared import raise_api_error
from prophex_gateway.contracts.generated import (
    OutputLanguage,
)
from prophex_gateway.localization import resolve_error_message
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.models.report_outcome import ReportPlanOutcome
from prophex_gateway.models.reports import (
    AnalysisReport,
    ReportDeleteResponse,
    ReportDetailResponse,
    ReportListItem,
)
from prophex_gateway.models.research import (
    ReportUserDecision,
    ReportUserDecisionUpsertRequest,
)
from prophex_gateway.services.infra.storage_research import ResearchRepository
from prophex_gateway.services.report.report_outcome_service import ReportOutcomeService
from prophex_gateway.services.report.report_service import ReportService

router = APIRouter(prefix="/api/v1", tags=["reports"], dependencies=[Depends(require_local_token)])


def _report_or_404(
    report_service: ReportService, report_id: str, language: OutputLanguage
) -> AnalysisReport:
    try:
        return report_service.get(report_id)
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
    report_service: ReportService = Depends(get_report_service),
) -> ListEnvelope[ReportListItem]:
    normalized_symbol = symbol.strip().upper() if symbol and symbol.strip() else None
    items, total = report_service.list(limit=limit, offset=offset, symbol=normalized_symbol)
    return ListEnvelope(items=items, total=total)


@router.get("/reports/{report_id}", response_model=DataEnvelope[ReportDetailResponse])
def get_report(
    report_id: str,
    report_service: ReportService = Depends(get_report_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ReportDetailResponse]:
    return DataEnvelope(
        data=ReportDetailResponse.model_validate(
            _report_or_404(report_service, report_id, language).model_dump(mode="json")
        )
    )


@router.get("/reports/{report_id}/outcome", response_model=DataEnvelope[ReportPlanOutcome])
def get_report_outcome(
    report_id: str,
    report_service: ReportService = Depends(get_report_service),
    report_outcome_service: ReportOutcomeService = Depends(get_report_outcome_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ReportPlanOutcome]:
    report = _report_or_404(report_service, report_id, language)
    return DataEnvelope(data=report_outcome_service.evaluate(report))


@router.put("/reports/{report_id}/decision", response_model=DataEnvelope[ReportUserDecision])
def upsert_report_decision(
    report_id: str,
    payload: ReportUserDecisionUpsertRequest,
    report_service: ReportService = Depends(get_report_service),
    research_repository: ResearchRepository = Depends(get_research_repository),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ReportUserDecision]:
    _report_or_404(report_service, report_id, language)
    decision = research_repository.upsert_report_decision(
        report_id=report_id,
        status=payload.status,
        note=payload.note,
        updated_at=datetime.now(UTC),
    )
    return DataEnvelope(data=decision)


@router.delete("/reports/{report_id}/decision", response_model=DataEnvelope[ReportDeleteResponse])
def delete_report_decision(
    report_id: str,
    report_service: ReportService = Depends(get_report_service),
    research_repository: ResearchRepository = Depends(get_research_repository),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ReportDeleteResponse]:
    _report_or_404(report_service, report_id, language)
    deleted = research_repository.delete_report_decision(report_id)
    return DataEnvelope(data=ReportDeleteResponse(report_id=report_id, deleted=deleted))


@router.delete("/reports/{report_id}", response_model=DataEnvelope[ReportDeleteResponse])
def delete_report(
    report_id: str,
    report_service: ReportService = Depends(get_report_service),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ReportDeleteResponse]:
    try:
        report_service.delete(report_id)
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
