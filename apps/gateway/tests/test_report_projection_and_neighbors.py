"""报告装配容错、编排降级溯源、v34 触发器同步、单行损坏隔离与相邻报告导航回归测试。"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from _report_assembly_helpers import assemble_report
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.api.deps import get_runtime, require_local_token
from prophex_gateway.api.routers import reports as reports_router
from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import (
    AnalysisReport,
    ExecutionPlan,
    ExecutionPlans,
    ReportReference,
    ReportSummary,
    StructuredLevels,
)
from prophex_gateway.models.tasks import PositionInputs, TaskCreateRequest, WorkflowConfig
from prophex_gateway.models.technical import DerivativeMarketContext
from prophex_gateway.services.analysis.orchestrator_finalizer import AnalysisReportFinalizer
from prophex_gateway.services.analysis.orchestrator_personas import AnalysisPersonaExecutor
from prophex_gateway.services.analysis.orchestrator_types import (
    ExecutionRunContext,
    PersonaStageRequest,
)
from prophex_gateway.services.analysis.orchestrator_workflow import AnalysisWorkflowStages
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_reports import upsert_report_in_transaction
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService
from prophex_gateway.services.report.report_service import ReportService


def test_assembler_levels_uses_deterministic_bundle_and_recovers_malformed_payload() -> None:
    anchored = StructuredLevels(entry_hint="98500", invalidation_level="96000")
    bundle = DeterministicAnalysisBundle.model_construct(
        technical_assessment=TechnicalAssessmentBlock.model_construct(data_profile={}),
        sentiment_assessment=SentimentAssessmentBlock.model_construct(data_profile={}),
        structured_levels=anchored,
        execution_plans=ExecutionPlans(selected_direction="long"),
    )
    anchored_report = assemble_report(
        {"report_structured_levels": {"entry_hint": ["not_a_string"]}},
        deterministic_analysis=bundle,
    )
    assert anchored_report.structured_levels == anchored
    assert not any(
        issue.type == "structured_levels_rejected" for issue in anchored_report.quality_issues
    )

    malformed_report = assemble_report(
        {"report_structured_levels": {"entry_hint": ["not_a_string"]}},
        deterministic_analysis=None,
    )
    assert malformed_report.structured_levels is None
    rejected = [
        issue
        for issue in malformed_report.quality_issues
        if issue.type == "structured_levels_rejected"
    ]
    assert len(rejected) == 1
    assert rejected[0].location == "structured_levels"
    assert rejected[0].severity == "warning"


def test_assembler_data_quality_downgrades_complete_when_technical_sources_missing() -> None:
    bundle = DeterministicAnalysisBundle.model_construct(
        technical_assessment=TechnicalAssessmentBlock.model_construct(
            data_profile={"missing_sources": ["4h_reference"]}
        ),
        sentiment_assessment=SentimentAssessmentBlock.model_construct(data_profile={}),
        structured_levels=StructuredLevels(),
        execution_plans=ExecutionPlans(selected_direction="neutral"),
    )
    derivatives = DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
        sentiment_collection_status="complete",
        sentiment_data_completeness=1.0,
        sentiment_missing_sources=[],
    )
    report_with_derivs = assemble_report(
        {"report_summary_thesis": "结构观察。"},
        deterministic_analysis=bundle,
        derivatives_context=derivatives,
    )
    assert report_with_derivs.data_quality is not None
    assert report_with_derivs.data_quality.status == "partial"
    assert report_with_derivs.data_quality.missing_sources == ["4h_reference"]

    report_without_derivs = assemble_report(
        {"report_summary_thesis": "结构观察。"},
        deterministic_analysis=bundle,
        derivatives_context=None,
    )
    assert report_without_derivs.data_quality is not None
    assert report_without_derivs.data_quality.status == "partial"
    assert report_without_derivs.data_quality.missing_sources == ["4h_reference"]


def test_position_stage_and_all_assembly_paths_preserve_structured_degradations(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    report_service = ReportService(storage)
    finalizer = AnalysisReportFinalizer(
        report_service=report_service,
        report_assembler_service=ReportAssemblerService(),
        pop_validator_service=PopValidatorService(),
    )
    personas = AnalysisPersonaExecutor(
        prompt_builder_service=cast(Any, SimpleNamespace()),
        persona_runner_service=cast(Any, SimpleNamespace()),
        pop_validator_service=PopValidatorService(),
        log_service=None,
        finalizer=finalizer,
        get_global_timeout=lambda: 60,
    )
    workflow = AnalysisWorkflowStages(
        market_service=cast(Any, SimpleNamespace()),
        technical_analysis_service=cast(Any, SimpleNamespace()),
        deterministic_analysis_service=cast(Any, SimpleNamespace()),
        chart_asset_service=cast(Any, SimpleNamespace()),
        objective_facts_service=cast(Any, SimpleNamespace()),
        position_service=cast(Any, SimpleNamespace()),
        log_service=None,
        personas=personas,
        finalizer=finalizer,
    )
    request = TaskCreateRequest(
        symbol="BTCUSDT",
        timeframe="4h",
        reference_timeframes=["1d"],
        workflow=WorkflowConfig(
            core_steps=["technical", "position"],
            debate_rounds=1,
            include_evaluator=True,
        ),
        position_inputs=PositionInputs(account_capital="10000"),
    )
    bundle = DeterministicAnalysisBundle.model_construct(
        technical_assessment=TechnicalAssessmentBlock.model_construct(
            data_profile={}, timeframe_alignment=None
        ),
        sentiment_assessment=SentimentAssessmentBlock.model_construct(data_profile={}),
        structured_levels=StructuredLevels(entry_hint="98000", invalidation_level="96000"),
        execution_plans=ExecutionPlans(selected_direction="long"),
        segment_context=None,
    )
    context: Any = SimpleNamespace(
        deterministic_analysis=bundle,
        derivatives_context=None,
        final_position_result=None,
        risk_per_trade=None,
        snapshot=SimpleNamespace(
            candles=[SimpleNamespace(close="98000")],
            live_price="98000",
            live_price_at=datetime(2026, 11, 1, tzinfo=timezone.utc),
        ),
        technical_facts=None,
        chart_content=[],
        backgrounds=[],
    )
    events: list[tuple[str, str, dict[str, Any]]] = []
    task_stub: Any = SimpleNamespace(
        should_cancel=lambda _tid: False,
        record_stage_event=lambda _tid, sid, etype, payload, **_kw: events.append(
            (sid, etype, payload)
        ),
        record_report_updated=lambda *_a, **_kw: None,
        complete_cancelled_execution=lambda *_a, **_kw: None,
        finish_cancelled_without_report=lambda *_a, **_kw: None,
        complete_execution=lambda *_a, **_kw: None,
    )
    timer = threading.Timer(60, lambda: None)
    run = ExecutionRunContext(
        report_id="rpt_deg",
        stage_specs=["data_gathering", "technical_facts", "technical", "position", "final_report"],
        total_stages=5,
        started_at=0.0,
        timeout_event=threading.Event(),
        timer=timer,
    )
    persona_stub: Any = SimpleNamespace(
        persona="Technical",
        prompt=SimpleNamespace(metadata={"stage_id": "technical"}, full_prompt=""),
        validation=SimpleNamespace(
            degraded_reason=None,
            overall_score=None,
            consistency_score=None,
            data_accuracy_score=None,
            actionability_score=None,
            pop=SimpleNamespace(analysis=None, sentiment_states=None, issues=[]),
        ),
        runtime_degraded_reason=None,
        normalized_payload={},
    )
    req = PersonaStageRequest(
        task_service=task_stub,
        task_id="task_deg",
        request=request,
        context=context,
        results=[persona_stub],
        run=run,
        completed_stages=3,
    )
    workflow.run_position_stage(req)
    assert run.degraded_stages == ["position"]
    assert run.stage_degradations["position"] == ("input", "position_risk_missing")

    # 1. Checkpoint path preserves degraded_stages & structured input degradation
    checkpoint = workflow._assemble_checkpoint(req, "rpt_checkpoint")
    assert checkpoint.degraded_stages == ["position"]
    assert checkpoint.provenance is not None
    assert [
        (item.stage_id, item.kind, item.reason) for item in checkpoint.provenance.degradations
    ] == [("position", "input", "position_risk_missing")]

    # 2. Partial failure path preserves degraded_stages & structured input degradation
    personas.save_partial_report_on_failure(req, exc=RuntimeError("boom"), failed_stage="evaluator")
    saved_fail = report_service.get("rpt_deg")
    assert saved_fail.degraded_stages == ["position"]
    assert saved_fail.provenance is not None
    assert [
        (item.stage_id, item.kind, item.reason) for item in saved_fail.provenance.degradations
    ] == [("position", "input", "position_risk_missing")]

    # 3. Cancelled path preserves degraded_stages & structured input degradation
    finalizer.finalize_cancelled(
        task_stub,
        "task_deg",
        request,
        context,
        [persona_stub],
        report_id="rpt_cancelled",
        degraded_stages=list(run.degraded_stages),
        stage_degradations=dict(run.stage_degradations),
    )
    saved_cancel = report_service.get("rpt_cancelled")
    assert saved_cancel.degraded_stages == ["position"]
    assert saved_cancel.provenance is not None
    assert [
        (item.stage_id, item.kind, item.reason) for item in saved_cancel.provenance.degradations
    ] == [("position", "input", "position_risk_missing")]


def test_v34_trigger_recomputes_summary_and_corrupt_summary_row_falls_back(tmp_path: Path) -> None:
    db_path = tmp_path / "prophex.db"
    storage = SQLiteStorage(db_path)
    storage.initialize()
    assert storage.get_migration_state().version >= 34
    service = ReportService(storage)

    base = AnalysisReport(
        report_id="rpt_sync",
        task_id="task_sync",
        symbol="BTCUSDT",
        status="partial",
        created_at=datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc),
        updated_at=datetime(2026, 11, 1, 10, 5, tzinfo=timezone.utc),
        summary=ReportSummary(direction="neutral", confidence="50%", thesis="初始检查点"),
    )
    service.save(base)

    # Direct SQL update of payload_json must recompute summary_json & reference_report_id
    updated_model = base.model_copy(
        update={
            "status": "completed",
            "summary": ReportSummary(direction="long", confidence="85%", thesis="直接更新后的结论"),
            "reference": ReportReference(report_id="rpt_ref_0", comparison_summary="对比"),
        }
    )
    with storage.write_connection() as conn:
        conn.execute(
            "UPDATE reports SET payload_json = ?, status = 'completed' WHERE report_id = 'rpt_sync'",
            (
                json.dumps(
                    updated_model.model_dump(
                        mode="json", exclude={"older_report_id", "newer_report_id"}
                    )
                ),
            ),
        )
        conn.commit()

    items, total = service.list(symbol="BTCUSDT", limit=10, offset=0)
    assert total == 1
    assert items[0].status == "completed"
    assert items[0].summary is not None
    assert items[0].summary.thesis == "直接更新后的结论"
    assert items[0].reference_report_id == "rpt_ref_0"

    # Independent column backfill when only one of summary_json / reference_report_id is None
    second = AnalysisReport(
        report_id="rpt_half",
        task_id="task_half",
        symbol="BTCUSDT",
        status="completed",
        reference=ReportReference(report_id="rpt_sync", comparison_summary="延续"),
    )
    with storage.write_connection() as conn:
        upsert_report_in_transaction(
            conn,
            report_id=second.report_id,
            task_id=second.task_id,
            symbol=second.symbol,
            status=second.status,
            payload_json=json.dumps(second.model_dump(mode="json")),
            summary_json=None,
            reference_report_id="rpt_sync",
        )
        conn.commit()
    items_after, total_after = service.list(symbol="BTCUSDT", limit=10, offset=0)
    assert total_after == 2
    assert {item.report_id for item in items_after} == {"rpt_sync", "rpt_half"}

    # Corrupt summary_json row falls back to payload_json instead of 500-crashing
    with sqlite3.connect(db_path) as raw_conn:
        raw_conn.execute(
            "UPDATE reports SET summary_json = '{corrupt' WHERE report_id = 'rpt_sync'"
        )
        raw_conn.commit()
    recovered_items, recovered_total = service.list(symbol="BTCUSDT", limit=10, offset=0)
    assert recovered_total == 2
    recovered_sync = next(item for item in recovered_items if item.report_id == "rpt_sync")
    assert recovered_sync.summary is not None
    assert recovered_sync.summary.thesis == "直接更新后的结论"


def test_get_report_endpoint_returns_neighbors_beyond_100_reports(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    service = ReportService(storage)

    start = datetime(2026, 11, 1, 0, 0, tzinfo=timezone.utc)
    for idx in range(105):
        ts = start + timedelta(minutes=idx)
        service.save(
            AnalysisReport(
                report_id=f"rpt_{idx:03d}",
                task_id=f"task_{idx:03d}",
                symbol="BTCUSDT",
                status="completed",
                created_at=ts,
                updated_at=ts,
            )
        )

    app = FastAPI()
    app.include_router(reports_router.router)
    app.dependency_overrides[require_local_token] = lambda: None
    app.dependency_overrides[get_runtime] = lambda: SimpleNamespace(
        report_service=service, settings_service=None
    )
    client = TestClient(app)

    # rpt_002 is at index 102 from the newest (past the 100-item list limit!)
    resp = client.get("/api/v1/reports/rpt_002")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["older_report_id"] == "rpt_001"
    assert data["newer_report_id"] == "rpt_003"

    oldest = client.get("/api/v1/reports/rpt_000").json()["data"]
    assert oldest["older_report_id"] is None
    assert oldest["newer_report_id"] == "rpt_001"

    newest = client.get("/api/v1/reports/rpt_104").json()["data"]
    assert newest["older_report_id"] == "rpt_103"
    assert newest["newer_report_id"] is None


def test_list_projection_preserves_primary_timeframe_and_selected_plan_summary(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    service = ReportService(storage)

    service.save(
        AnalysisReport(
            report_id="rpt_plan_meta",
            task_id="task_plan_meta",
            symbol="BTCUSDT",
            status="completed",
            summary=ReportSummary(
                direction="long",
                confidence="82%",
                thesis="4h 回踩守住。",
                primary_timeframe="4h",
            ),
            execution_plans=ExecutionPlans(
                ruling_state="actionable_selected",
                selected_direction="long",
                selected_plan="long_trend",
                candidates=[
                    ExecutionPlan(
                        plan_id="long_trend",
                        direction="long",
                        setup="trend_continuation",
                        entry_zone="98000 - 98500",
                        stop_loss="96500",
                        grade="B",
                        status="actionable",
                    )
                ],
            ),
        )
    )

    items, total = service.list(symbol="BTCUSDT", limit=10, offset=0)
    assert total == 1
    assert items[0].summary is not None
    assert items[0].summary.primary_timeframe == "4h"
    assert items[0].selected_plan_setup == "trend_continuation"
    assert items[0].selected_plan_grade == "B"
    assert items[0].ruling_state == "actionable_selected"
