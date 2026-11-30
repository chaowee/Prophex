"""分析编排超时竞态、评估器二轮复核、任务单笔风险与取消响应性的回归测试。"""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from _canvas_prompt_sample import _derivatives, _deterministic, _snapshot, _technical_facts

from prophex_gateway.models.prompting import (
    AnalysisExecutionContext,
    MarketFactsBlock,
    PersonaExecutionResult,
    PersonaPop,
    PersonaPopAnalysis,
    PopValidationResult,
    PromptBuildResult,
)
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.services.analysis.analysis_orchestrator_service import (
    AnalysisOrchestratorService,
)
from prophex_gateway.services.analysis.orchestrator_finalizer import AnalysisReportFinalizer
from prophex_gateway.services.analysis.orchestrator_personas import AnalysisPersonaExecutor
from prophex_gateway.services.analysis.orchestrator_types import (
    ExecutionRunContext,
    PersonaStageRequest,
)
from prophex_gateway.services.analysis.orchestrator_workflow import AnalysisWorkflowStages
from prophex_gateway.services.analysis.persona_runner_service import PersonaResult
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.analysis.workflow_helpers import apply_round2_evaluator_fatal_defects
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.market.request_budget import current_pacing_policy
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService
from prophex_gateway.services.report.report_provenance import build_input_provenance
from prophex_gateway.services.report.report_service import ReportService
from prophex_gateway.services.task.task_service import TaskService
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService
from prophex_gateway.services.trading.position_service import PositionService


def _make_persona_exec_result(
    persona: Any,
    stage_id: str,
    *,
    direction: Any = "long",
    winner: Any = None,
    is_passed: bool | None = None,
    degraded_reason: str | None = None,
) -> PersonaExecutionResult:
    pop = PersonaPop(
        persona=persona,
        analysis=PersonaPopAnalysis(direction=direction, confidence=0.7),
        winner=winner,
        is_passed=is_passed,
        generated_at=datetime(2026, 2, 1, tzinfo=UTC),
    )
    validation = PopValidationResult(pop=pop, degraded_reason=degraded_reason)
    prompt = PromptBuildResult(
        persona=persona,
        market_facts=MarketFactsBlock(symbol="BTCUSDT", timeframe="1d", live_price="100"),
        deterministic_analysis=_deterministic(),
        metadata={"stage_id": stage_id},
    )
    return PersonaExecutionResult(persona=persona, prompt=prompt, validation=validation)


def test_global_timeout_during_critical_persona_parse_failure_skips_retry_and_raises_nothing() -> (
    None
):
    timeout_event = threading.Event()
    calls = 0

    def _run_persona(_prompt: Any, *, cancel_check: Any, timeout_seconds: float) -> PersonaResult:
        nonlocal calls
        del timeout_seconds
        calls += 1
        timeout_event.set()
        assert cancel_check() is True
        return PersonaResult(
            success=False,
            error="provider_parse_failure",
            degraded_reason="json_decode_error",
        )

    executor = AnalysisPersonaExecutor(
        prompt_builder_service=PromptBuilderService(),
        persona_runner_service=cast(Any, SimpleNamespace(run_persona=_run_persona)),
        pop_validator_service=PopValidatorService(),
        log_service=None,
        finalizer=cast(Any, SimpleNamespace()),
        get_global_timeout=lambda: 60,
    )
    task_service = SimpleNamespace(
        should_cancel=lambda _tid: False,
        record_stage_event=lambda *_a, **_kw: None,
    )
    request = TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"]))
    context = AnalysisExecutionContext(
        task=request,
        symbol="BTCUSDT",
        output_language="zh-CN",
        snapshot=_snapshot(),
        technical_facts=_technical_facts(),
        deterministic_analysis=_deterministic(),
        derivatives_context=_derivatives(),
    )
    run = ExecutionRunContext(
        report_id="rpt_timeout",
        stage_specs=["final_report"],
        total_stages=1,
        started_at=0.0,
        timeout_event=timeout_event,
        timer=threading.Timer(60, lambda: None),
    )
    req = PersonaStageRequest(
        task_service=cast(Any, task_service),
        task_id="tsk_timeout",
        request=request,
        context=context,
        results=[],
        run=run,
        completed_stages=2,
    )
    returned_stages = executor.run_persona_stage(
        req,
        stage_id="final_report",
        persona="FinalReporter",
        round_index=1,
        is_rebuttal=False,
    )
    assert calls == 1
    assert returned_stages == 2


def test_repaired_retry_clears_degradation_ledgers_and_round2_catches_direction_conflict(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "ledger.db")
    storage.initialize()
    task_service = TaskService(EventBus(), storage=storage, auto_start_monitor=False)
    request = TaskCreateRequest(
        symbol="BTCUSDT",
        workflow=WorkflowConfig(core_steps=["technical", "debate", "judge"]),
    )
    created = task_service.create_task(request)
    task_service.record_workflow_started(created.task_id, total_stages=4)
    task_service.record_stage_event(
        created.task_id,
        "final_report",
        "stage_degraded",
        {"stage_id": "final_report", "reason": "evidence_untraceable:FinalReporter.analysis"},
        completed_stages=1,
        total_stages=4,
        current_index=1,
        current_label="final_report",
    )
    assert "final_report" in task_service.get_task(created.task_id).stage_progress.degraded_labels

    # 二轮重试成功发出 stage_completed，任务进度里的旧降级标签必须移除。
    task_service.record_stage_event(
        created.task_id,
        "final_report",
        "stage_completed",
        {"stage_id": "final_report"},
        completed_stages=2,
        total_stages=4,
        current_index=1,
        current_label="final_report",
    )
    assert (
        "final_report" not in task_service.get_task(created.task_id).stage_progress.degraded_labels
    )

    # 溯源账只读同一 stage_id 的最新结果，不再残留第 1 轮已修复的降级记录。
    round1_bad = _make_persona_exec_result(
        "FinalReporter",
        "final_report",
        degraded_reason="evidence_untraceable:FinalReporter.analysis",
    )
    round2_clean = _make_persona_exec_result("FinalReporter", "final_report", degraded_reason=None)
    provenance = build_input_provenance(
        request,
        cast(Any, SimpleNamespace(derivatives_context=None)),
        [round1_bad, round2_clean],
        degraded_stages=[],
    )
    assert [item.stage_id for item in provenance.degradations] == []

    # 二轮 Evaluator LLM 虽给出 is_passed=True，但 FinalReporter 方向仍与 Judge 相反时强制判未通过。
    judge_long = _make_persona_exec_result(
        "Judge", "judge_round_1", direction="long", winner="long"
    )
    fr_short = _make_persona_exec_result("FinalReporter", "final_report", direction="short")
    eval_round2 = _make_persona_exec_result(
        "Evaluator", "evaluator", direction="neutral", is_passed=True
    )
    degraded_stages: list[str] = []
    defects = apply_round2_evaluator_fatal_defects(
        evaluator_result=eval_round2,
        results=[judge_long, fr_short, eval_round2],
        degraded_stages=degraded_stages,
    )
    assert "unauthorized_reference:FinalReporter.analysis.direction" in defects
    assert eval_round2.validation.pop.is_passed is False
    assert "evaluator" in degraded_stages


def test_top_level_risk_per_trade_persists_on_task_and_overrides_default_without_capital(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "tasks.db")
    storage.initialize()
    task_service = TaskService(EventBus(), storage=storage, auto_start_monitor=False)
    request = TaskCreateRequest(
        symbol="BTCUSDT",
        workflow=WorkflowConfig(core_steps=["technical"]),
        risk_per_trade=Decimal("2.25"),
    )
    created = task_service.create_task(request)
    stored_task = task_service.get_task(created.task_id)
    assert stored_task.risk_per_trade == Decimal("2.25")
    assert task_service.get_task_request(created.task_id).risk_per_trade == Decimal("2.25")

    captured_risks: list[str | None] = []
    orchestrator = AnalysisOrchestratorService(
        market_service=cast(Any, SimpleNamespace()),
        technical_analysis_service=TechnicalAnalysisService(),
        deterministic_analysis_service=cast(Any, SimpleNamespace()),
        chart_asset_service=cast(Any, SimpleNamespace()),
        objective_facts_service=cast(Any, SimpleNamespace()),
        prompt_builder_service=PromptBuilderService(),
        persona_runner_service=cast(Any, SimpleNamespace()),
        position_service=PositionService(),
        pop_validator_service=PopValidatorService(),
        report_assembler_service=ReportAssemblerService(),
        report_service=ReportService(storage=storage),
    )
    orchestrator_any = cast(Any, orchestrator)
    orchestrator_any._personas.default_risk_per_trade = lambda: "5"
    fake_context = AnalysisExecutionContext(
        task=request,
        symbol="BTCUSDT",
        output_language="zh-CN",
        snapshot=_snapshot(),
        technical_facts=_technical_facts(),
        deterministic_analysis=_deterministic(),
        derivatives_context=_derivatives(),
    )
    orchestrator_any._workflow.gather_data_stage = lambda *_a, **_kw: (
        _snapshot(),
        _derivatives(),
        1,
    )
    orchestrator_any._workflow.build_technical_context = lambda *_a, **_kw: (fake_context, 2)

    def _capture_loop(req: PersonaStageRequest) -> int | None:
        captured_risks.append(req.context.risk_per_trade)
        return None

    orchestrator_any._workflow.run_persona_plan_loop = _capture_loop
    orchestrator.execute(task_service, created.task_id)
    assert captured_risks == ["2.25"]


def test_gather_data_and_technical_context_abort_immediately_on_cancellation(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "cancel.db")
    storage.initialize()
    finalizer = AnalysisReportFinalizer(
        report_service=ReportService(storage=storage),
        report_assembler_service=ReportAssemblerService(),
        pop_validator_service=PopValidatorService(),
        log_service=None,
    )
    cancel_flag = False
    events: list[tuple[str, str]] = []
    pacing_saw_stop: list[bool] = []
    deterministic_called = False

    class _CancelableMarket:
        def build_snapshot(self, symbol: str, *, timeframe: str, **kwargs: Any) -> Any:
            nonlocal cancel_flag
            del symbol, kwargs
            if timeframe == "4h":
                cancel_flag = True
            return _snapshot().model_copy(update={"timeframe": timeframe})

        def build_derivatives_context(self, symbol: str, **_kwargs: Any) -> Any:
            nonlocal cancel_flag
            del symbol
            cancel_flag = True
            stop_fn = current_pacing_policy().should_stop
            pacing_saw_stop.append(bool(stop_fn and stop_fn()))
            return _derivatives()

    class _FailIfCalledDeterministic:
        def compute(self, **_kwargs: Any) -> Any:
            nonlocal deterministic_called
            deterministic_called = True
            raise AssertionError("cancelled stage must not run deterministic compute")

    task_service = SimpleNamespace(
        should_cancel=lambda _tid: cancel_flag,
        record_workflow_started=lambda *_a, **_kw: None,
        record_stage_event=lambda _tid, stage, event_type, *_a, **_kw: events.append(
            (stage, event_type)
        ),
        finish_cancelled_without_report=lambda _tid: events.append(("workflow", "cancelled")),
        complete_cancelled_execution=lambda _tid, _rid: events.append(("workflow", "cancelled")),
    )
    stages = AnalysisWorkflowStages(
        market_service=cast(Any, _CancelableMarket()),
        technical_analysis_service=TechnicalAnalysisService(),
        deterministic_analysis_service=cast(Any, _FailIfCalledDeterministic()),
        chart_asset_service=cast(Any, SimpleNamespace(is_layers_globally_hidden=lambda: True)),
        objective_facts_service=cast(Any, SimpleNamespace()),
        position_service=PositionService(),
        log_service=None,
        personas=cast(Any, SimpleNamespace()),
        finalizer=finalizer,
    )
    request = TaskCreateRequest(
        symbol="BTCUSDT",
        timeframe="1h",
        reference_timeframes=["4h", "1d"],
        workflow=WorkflowConfig(core_steps=["technical"]),
    )
    run = ExecutionRunContext(
        report_id="rpt_cancel",
        stage_specs=["data_gathering", "technical_facts"],
        total_stages=2,
        started_at=0.0,
        timeout_event=threading.Event(),
        timer=threading.Timer(60, lambda: None),
    )

    gathered = stages.gather_data_stage(cast(Any, task_service), "tsk_1", request, run)
    assert gathered is None
    assert pacing_saw_stop == [True]
    assert ("data_gathering", "stage_completed") not in events

    cancel_flag = False
    events.clear()
    tech_built = stages.build_technical_context(
        cast(Any, task_service),
        "tsk_2",
        request,
        run,
        1,
        _snapshot().model_copy(update={"timeframe": "1h"}),
        _derivatives(),
    )
    assert tech_built is None
    assert deterministic_called is False
    assert ("technical_facts", "stage_completed") not in events
