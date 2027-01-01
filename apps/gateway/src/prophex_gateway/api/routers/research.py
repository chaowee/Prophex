"""战略研究工作台 API：0-Token 态势舱、外部宏观按需同步、研报异步编排、单点深潜与战略基线卡。"""

from __future__ import annotations

from typing import NoReturn

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from prophex_gateway.api.deps import (
    get_output_language,
    get_research_subsystem,
    require_local_token,
)
from prophex_gateway.api.routers._shared import normalize_symbol, raise_api_error
from prophex_gateway.contracts.generated import (
    AnalogPresetId,
    OutputLanguage,
)
from prophex_gateway.error_codes import GATEWAY_SHUTTING_DOWN
from prophex_gateway.localization import localize
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.models.research import (
    ResearchCockpitResponse,
    ResearchDocument,
    ResearchDocumentSummaryItem,
    ResearchRunRequest,
    ResearchRunStatusResponse,
    StrategicAnchorCard,
    StrategicAnchorUpdateRequest,
)
from prophex_gateway.models.research_bridge import (
    ResearchContextBundleResponse,
    ResearchImportRequest,
)
from prophex_gateway.models.research_sync import ResearchSyncJob, ResearchSyncJobRequest
from prophex_gateway.runtime_research import ResearchSubsystem
from prophex_gateway.services.research.research_service import (
    ResearchRunConflictError,
    ResearchRunShuttingDownError,
)
from prophex_gateway.services.research.sync_job_service import (
    ResearchSyncConflictError,
    ResearchSyncShuttingDownError,
)

router = APIRouter(prefix="/api/v1", tags=["research"], dependencies=[Depends(require_local_token)])


class ResearchDeleteResponse(BaseModel):
    research_id: str
    deleted: bool = True


def _not_found(entity: str, entity_id: str, language: OutputLanguage, cause: Exception) -> NoReturn:
    msg = localize(
        "research.router.not_found",
        language,
        entity=entity,
        entity_id=entity_id,
    )
    raise_api_error(404, f"{entity}_not_found", msg, cause=cause)


@router.get("/research/cockpit", response_model=DataEnvelope[ResearchCockpitResponse])
def get_research_cockpit(
    symbol: str = Query(default="BTCUSDT"),
    analog_preset: AnalogPresetId = Query(default="extreme_oversold_volume"),
    lookback_days: int = Query(default=180, ge=30, le=730),
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchCockpitResponse]:
    normalized = symbol.strip().upper() or "BTCUSDT"
    cockpit = research.cockpit_service.build_cockpit(
        symbol=normalized,
        analog_preset=analog_preset,
        lookback_days=lookback_days,
        language=language,
    )
    scope = "global" if normalized == "BTCUSDT" else normalized
    research.context_bridge.build_and_dump_bundle(cockpit, scope=scope, language=language)
    return DataEnvelope(data=cockpit)


@router.get("/research/context-bundle", response_model=DataEnvelope[ResearchContextBundleResponse])
def get_research_context_bundle(
    symbol: str | None = Query(default=None),
    analog_preset: AnalogPresetId = Query(default="extreme_oversold_volume"),
    lookback_days: int = Query(default=180, ge=30, le=730),
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchContextBundleResponse]:
    focus = (symbol or "").strip().upper() or None
    benchmark = focus or "BTCUSDT"
    cockpit = research.cockpit_service.build_cockpit(
        symbol=benchmark,
        analog_preset=analog_preset,
        lookback_days=lookback_days,
        language=language,
    )
    bundle = research.context_bridge.build_and_dump_bundle(
        cockpit,
        scope=focus or "global",
        language=language,
    )
    return DataEnvelope(data=bundle)


@router.post("/research/import", response_model=DataEnvelope[ResearchDocument])
def import_external_research(
    payload: ResearchImportRequest,
    research: ResearchSubsystem = Depends(get_research_subsystem),
) -> DataEnvelope[ResearchDocument]:
    doc = research.context_bridge.import_external_document(payload)
    return DataEnvelope(data=doc)


@router.post(
    "/research/sync-jobs",
    status_code=202,
    response_model=DataEnvelope[ResearchSyncJob],
)
def start_research_sync_job(
    payload: ResearchSyncJobRequest,
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchSyncJob]:
    normalized_payload = payload
    if payload.symbol is not None and payload.symbol.strip():
        normalized = normalize_symbol(
            payload.symbol, include_symbol_in_error=False, language=language
        )
        normalized_payload = payload.model_copy(update={"symbol": normalized})
    try:
        job = research.sync_job_service.start(normalized_payload, language=language)
    except ResearchSyncShuttingDownError as exc:
        raise_api_error(
            503,
            GATEWAY_SHUTTING_DOWN,
            localize("research.router.shutting_down", language),
            cause=exc,
        )
    except ResearchSyncConflictError as exc:
        raise_api_error(
            409,
            "research_sync_job_active",
            localize("research.router.sync_active", language),
            cause=exc,
            detail={
                "job_id": exc.active_job.job_id,
                "kind": exc.active_job.kind,
                "status": exc.active_job.status,
            },
        )
    return DataEnvelope(data=job)


@router.get("/research/sync-jobs/active", response_model=DataEnvelope[ResearchSyncJob | None])
def get_active_research_sync_job(
    research: ResearchSubsystem = Depends(get_research_subsystem),
) -> DataEnvelope[ResearchSyncJob | None]:
    return DataEnvelope(data=research.sync_job_service.active())


@router.get("/research/sync-jobs/{job_id}", response_model=DataEnvelope[ResearchSyncJob])
def get_research_sync_job(
    job_id: str,
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchSyncJob]:
    try:
        job = research.sync_job_service.get(job_id)
    except KeyError as exc:
        _not_found("research_sync_job", job_id, language, exc)
    return DataEnvelope(data=job)


@router.post("/research/sync-jobs/{job_id}/cancel", response_model=DataEnvelope[ResearchSyncJob])
def cancel_research_sync_job(
    job_id: str,
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchSyncJob]:
    try:
        job = research.sync_job_service.cancel(job_id, language=language)
    except KeyError as exc:
        _not_found("research_sync_job", job_id, language, exc)
    return DataEnvelope(data=job)


@router.get("/research/documents", response_model=ListEnvelope[ResearchDocumentSummaryItem])
def list_research_documents(
    symbol: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    research: ResearchSubsystem = Depends(get_research_subsystem),
) -> ListEnvelope[ResearchDocumentSummaryItem]:
    normalized = symbol.strip().upper() if symbol and symbol.strip() else None
    items = research.research_service.list_documents(symbol=normalized, limit=limit, offset=offset)
    total = research.research_service.count_documents(symbol=normalized)
    return ListEnvelope(items=items, total=total)


@router.get("/research/documents/{research_id}", response_model=DataEnvelope[ResearchDocument])
def get_research_document(
    research_id: str,
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchDocument]:
    try:
        doc = research.research_service.get_document(research_id)
    except KeyError as exc:
        _not_found("research_document", research_id, language, exc)
    return DataEnvelope(data=doc)


@router.delete(
    "/research/documents/{research_id}", response_model=DataEnvelope[ResearchDeleteResponse]
)
def delete_research_document(
    research_id: str,
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchDeleteResponse]:
    deleted = research.research_service.delete_document(research_id)
    if not deleted:
        _not_found("research_document", research_id, language, KeyError(research_id))
    return DataEnvelope(data=ResearchDeleteResponse(research_id=research_id, deleted=True))


@router.post("/research/run", response_model=DataEnvelope[ResearchRunStatusResponse])
def start_research_run(
    payload: ResearchRunRequest,
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchRunStatusResponse]:
    try:
        status_item = research.research_service.start_run(payload)
    except ResearchRunShuttingDownError as exc:
        raise_api_error(
            503,
            GATEWAY_SHUTTING_DOWN,
            localize("research.router.run_shutting_down", language),
            cause=exc,
        )
    except ResearchRunConflictError as exc:
        raise_api_error(
            409,
            "research_run_active",
            localize("research.router.run_active", language),
            cause=exc,
            detail={
                "run_id": exc.active_run.run_id,
                "status": exc.active_run.status,
            },
        )
    return DataEnvelope(data=status_item)


@router.get("/research/runs/active", response_model=DataEnvelope[ResearchRunStatusResponse | None])
def get_active_research_run(
    research: ResearchSubsystem = Depends(get_research_subsystem),
) -> DataEnvelope[ResearchRunStatusResponse | None]:
    return DataEnvelope(data=research.research_service.get_active_run())


@router.get("/research/runs/{run_id}", response_model=DataEnvelope[ResearchRunStatusResponse])
def get_research_run(
    run_id: str,
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchRunStatusResponse]:
    try:
        item = research.research_service.get_run(run_id)
    except KeyError as exc:
        _not_found("research_run", run_id, language, exc)
    return DataEnvelope(data=item)


@router.post(
    "/research/runs/{run_id}/cancel", response_model=DataEnvelope[ResearchRunStatusResponse]
)
def cancel_research_run(
    run_id: str,
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchRunStatusResponse]:
    try:
        item = research.research_service.cancel_run(run_id)
    except KeyError as exc:
        _not_found("research_run", run_id, language, exc)
    return DataEnvelope(data=item)


@router.get("/research/anchors/active", response_model=ListEnvelope[StrategicAnchorCard])
def list_active_strategic_anchors(
    symbol: str | None = Query(default=None),
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> ListEnvelope[StrategicAnchorCard]:
    normalized = symbol.strip().upper() if symbol and symbol.strip() else None
    items = research.anchor_service.list_active_anchors(symbol=normalized, language=language)
    return ListEnvelope(items=items, total=len(items))


@router.put("/research/anchors/{anchor_id}", response_model=DataEnvelope[StrategicAnchorCard])
def update_strategic_anchor(
    anchor_id: str,
    payload: StrategicAnchorUpdateRequest,
    research: ResearchSubsystem = Depends(get_research_subsystem),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[StrategicAnchorCard]:
    try:
        anchor = research.anchor_service.update_anchor(anchor_id, payload, language=language)
    except KeyError as exc:
        _not_found("strategic_anchor", anchor_id, language, exc)
    return DataEnvelope(data=anchor)
