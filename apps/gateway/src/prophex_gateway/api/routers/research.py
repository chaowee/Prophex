"""战略研究工作台 API：0-Token 态势舱、外部宏观按需同步、研报异步编排、单点深潜与战略基线卡。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import NoReturn

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from prophex_gateway.api.deps import get_output_language, get_runtime, require_local_token
from prophex_gateway.api.routers._shared import raise_api_error
from prophex_gateway.localization import OutputLanguage
from prophex_gateway.models.common import DataEnvelope, ListEnvelope
from prophex_gateway.models.research import (
    AnalogPresetId,
    DailyHistoryFillRequest,
    DailyHistoryFillResponse,
    MacroSyncRequest,
    MacroSyncResponse,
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
from prophex_gateway.runtime import GatewayRuntime

router = APIRouter(prefix="/api/v1", tags=["research"], dependencies=[Depends(require_local_token)])


class ResearchDeleteResponse(BaseModel):
    research_id: str
    deleted: bool = True


def _not_found(entity: str, entity_id: str, language: OutputLanguage, cause: Exception) -> NoReturn:
    msg = (
        f"{entity} {entity_id} not found."
        if language == "en-US"
        else f"未找到对应的{entity}（{entity_id}）。"
    )
    raise_api_error(404, f"{entity}_not_found", msg, cause=cause)


@router.get("/research/cockpit", response_model=DataEnvelope[ResearchCockpitResponse])
def get_research_cockpit(
    symbol: str = Query(default="BTCUSDT"),
    analog_preset: AnalogPresetId = Query(default="extreme_oversold_volume"),
    lookback_days: int = Query(default=180, ge=30, le=730),
    include_breadth: bool = Query(default=False),
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchCockpitResponse]:
    normalized = symbol.strip().upper() or "BTCUSDT"
    cockpit = runtime.research.cockpit_service.build_cockpit(
        symbol=normalized,
        analog_preset=analog_preset,
        lookback_days=lookback_days,
        refresh_breadth=include_breadth,
        language=language,
    )
    scope = "global" if normalized == "BTCUSDT" else normalized
    runtime.research.context_bridge.build_and_dump_bundle(cockpit, scope=scope, language=language)
    return DataEnvelope(data=cockpit)


@router.get("/research/context-bundle", response_model=DataEnvelope[ResearchContextBundleResponse])
def get_research_context_bundle(
    symbol: str | None = Query(default=None),
    analog_preset: AnalogPresetId = Query(default="extreme_oversold_volume"),
    lookback_days: int = Query(default=180, ge=30, le=730),
    include_breadth: bool = Query(default=False),
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchContextBundleResponse]:
    focus = (symbol or "").strip().upper() or None
    benchmark = focus or "BTCUSDT"
    cockpit = runtime.research.cockpit_service.build_cockpit(
        symbol=benchmark,
        analog_preset=analog_preset,
        lookback_days=lookback_days,
        refresh_breadth=include_breadth,
        language=language,
    )
    bundle = runtime.research.context_bridge.build_and_dump_bundle(
        cockpit,
        scope=focus or "global",
        language=language,
    )
    return DataEnvelope(data=bundle)


@router.post("/research/import", response_model=DataEnvelope[ResearchDocument])
def import_external_research(
    payload: ResearchImportRequest,
    runtime: GatewayRuntime = Depends(get_runtime),
) -> DataEnvelope[ResearchDocument]:
    doc = runtime.research.context_bridge.import_external_document(payload)
    return DataEnvelope(data=doc)


@router.post("/research/macro/sync", response_model=DataEnvelope[MacroSyncResponse])
def sync_research_macro(
    payload: MacroSyncRequest,
    symbol: str = Query(default="BTCUSDT"),
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[MacroSyncResponse]:
    currency = "ETH" if symbol.strip().upper().startswith("ETH") else "BTC"
    statuses = runtime.research.macro_service.sync_sources(
        sources=payload.sources,
        currency=currency,
        force=payload.force,
    )
    macro = runtime.research.facts_service.macro_regime(language=language)
    option_wall = runtime.research.facts_service.option_wall(symbol)
    normalized = symbol.strip().upper() or "BTCUSDT"
    cockpit = runtime.research.cockpit_service.build_cockpit(
        symbol=normalized,
        language=language,
    )
    runtime.research.context_bridge.build_and_dump_bundle(
        cockpit,
        scope="global" if normalized == "BTCUSDT" else normalized,
        language=language,
    )
    return DataEnvelope(
        data=MacroSyncResponse(
            synced_at=datetime.now(UTC),
            sources=statuses,
            macro=macro,
            option_wall=option_wall,
        )
    )


@router.post("/research/daily-history/fill", response_model=DataEnvelope[DailyHistoryFillResponse])
def fill_research_daily_history(
    payload: DailyHistoryFillRequest,
    runtime: GatewayRuntime = Depends(get_runtime),
) -> DataEnvelope[DailyHistoryFillResponse]:
    sym = payload.symbol.strip().upper() or "BTCUSDT"
    result = runtime.research.facts_service.fill_full_daily_history(sym)
    return DataEnvelope(data=result)


@router.get("/research/documents", response_model=ListEnvelope[ResearchDocumentSummaryItem])
def list_research_documents(
    symbol: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    runtime: GatewayRuntime = Depends(get_runtime),
) -> ListEnvelope[ResearchDocumentSummaryItem]:
    normalized = symbol.strip().upper() if symbol and symbol.strip() else None
    items = runtime.research.research_service.list_documents(
        symbol=normalized, limit=limit, offset=offset
    )
    return ListEnvelope(items=items, total=len(items))


@router.get("/research/documents/{research_id}", response_model=DataEnvelope[ResearchDocument])
def get_research_document(
    research_id: str,
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchDocument]:
    try:
        doc = runtime.research.research_service.get_document(research_id)
    except KeyError as exc:
        _not_found("research_document", research_id, language, exc)
    return DataEnvelope(data=doc)


@router.delete(
    "/research/documents/{research_id}", response_model=DataEnvelope[ResearchDeleteResponse]
)
def delete_research_document(
    research_id: str,
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchDeleteResponse]:
    deleted = runtime.research.research_service.delete_document(research_id)
    if not deleted:
        _not_found("research_document", research_id, language, KeyError(research_id))
    return DataEnvelope(data=ResearchDeleteResponse(research_id=research_id, deleted=True))


@router.post("/research/run", response_model=DataEnvelope[ResearchRunStatusResponse])
def start_research_run(
    payload: ResearchRunRequest,
    runtime: GatewayRuntime = Depends(get_runtime),
) -> DataEnvelope[ResearchRunStatusResponse]:
    status_item = runtime.research.research_service.start_run(payload)
    return DataEnvelope(data=status_item)


@router.get("/research/runs/{run_id}", response_model=DataEnvelope[ResearchRunStatusResponse])
def get_research_run(
    run_id: str,
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchRunStatusResponse]:
    try:
        item = runtime.research.research_service.get_run(run_id)
    except KeyError as exc:
        _not_found("research_run", run_id, language, exc)
    return DataEnvelope(data=item)


@router.post(
    "/research/runs/{run_id}/cancel", response_model=DataEnvelope[ResearchRunStatusResponse]
)
def cancel_research_run(
    run_id: str,
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[ResearchRunStatusResponse]:
    try:
        item = runtime.research.research_service.cancel_run(run_id)
    except KeyError as exc:
        _not_found("research_run", run_id, language, exc)
    return DataEnvelope(data=item)


@router.get("/research/anchors/active", response_model=ListEnvelope[StrategicAnchorCard])
def list_active_strategic_anchors(
    symbol: str | None = Query(default=None),
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> ListEnvelope[StrategicAnchorCard]:
    normalized = symbol.strip().upper() if symbol and symbol.strip() else None
    items = runtime.research.anchor_service.list_active_anchors(
        symbol=normalized, language=language
    )
    return ListEnvelope(items=items, total=len(items))


@router.put("/research/anchors/{anchor_id}", response_model=DataEnvelope[StrategicAnchorCard])
def update_strategic_anchor(
    anchor_id: str,
    payload: StrategicAnchorUpdateRequest,
    runtime: GatewayRuntime = Depends(get_runtime),
    language: OutputLanguage = Depends(get_output_language),
) -> DataEnvelope[StrategicAnchorCard]:
    try:
        anchor = runtime.research.anchor_service.update_anchor(
            anchor_id, payload, language=language
        )
    except KeyError as exc:
        _not_found("strategic_anchor", anchor_id, language, exc)
    return DataEnvelope(data=anchor)
