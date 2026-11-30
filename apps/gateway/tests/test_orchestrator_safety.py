from __future__ import annotations

import json
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal, cast
from unittest.mock import Mock

from prophex_gateway.models.prompting import (
    AnalysisExecutionContext,
    PersonaExecutionResult,
)
from prophex_gateway.models.reports import AnalysisReport, StructuredLevels
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.services.analysis.orchestrator_finalizer import AnalysisReportFinalizer
from prophex_gateway.services.analysis.orchestrator_personas import AnalysisPersonaExecutor
from prophex_gateway.services.analysis.orchestrator_types import (
    ExecutionRunContext,
    PersonaStageRequest,
)
from prophex_gateway.services.analysis.orchestrator_workflow import AnalysisWorkflowStages
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService
from prophex_gateway.services.report.report_service import ReportService


def _real_storage(tmp_path: Path) -> SQLiteStorage:
    storage = SQLiteStorage(tmp_path / "orchestrator.db")
    storage.initialize()
    return storage


def _fake_report(
    symbol: str = "BTCUSDT",
    status: Literal["completed", "partial", "cancelled"] = "completed",
    partial_reason: Literal["stage_failed", "evaluator_not_passed", "cancelled"] | None = None,
    failed_stage: str | None = None,
) -> AnalysisReport:
    return AnalysisReport(
        report_id="rpt_test",
        task_id="task_test",
        symbol=symbol,
        status=status,
        partial_reason=partial_reason,
        failed_stage=failed_stage,
        structured_levels=StructuredLevels(
            observation_zone="100 - 110",
            entry_hint="105",
            invalidation_level="99",
            target_level="120",
        ),
    )


class _FakeReportAssembler:
    """Minimal report assembler that returns a pre-built report."""

    def __init__(self, report: AnalysisReport) -> None:
        self._report = report
        #: 每次 assemble 收到的 kwargs——用来钉"原因与阶段有没有一路传到底"。
        self.assemblies: list[dict[str, object]] = []

    def assemble(self, **kwargs: object) -> AnalysisReport:
        self.assemblies.append(kwargs)
        return self._report


def _finalizer_with_recording_assembler(
    *, storage: SQLiteStorage, report: AnalysisReport
) -> tuple[AnalysisReportFinalizer, _FakeReportAssembler]:
    assembler = _FakeReportAssembler(report)
    finalizer = AnalysisReportFinalizer(
        report_service=ReportService(storage),
        report_assembler_service=cast(ReportAssemblerService, assembler),
        pop_validator_service=Mock(),
    )
    return finalizer, assembler


def _real_finalizer(
    *,
    storage: SQLiteStorage,
    report: AnalysisReport,
    log_service: LogService | None = None,
    report_service: ReportService | None = None,
) -> AnalysisReportFinalizer:
    """Construct a finalizer with only the 4 services it actually needs."""
    return AnalysisReportFinalizer(
        report_service=report_service or ReportService(storage),
        report_assembler_service=cast(ReportAssemblerService, _FakeReportAssembler(report)),
        pop_validator_service=Mock(),
        log_service=log_service,
    )


def _real_request() -> TaskCreateRequest:
    return TaskCreateRequest(
        symbol="BTCUSDT",
        timeframe="1h",
        workflow=WorkflowConfig(core_steps=["technical", "sentiment", "debate", "judge"]),
        output_language="zh-CN",
    )


def _context() -> AnalysisExecutionContext:
    return cast(
        AnalysisExecutionContext,
        SimpleNamespace(
            deterministic_analysis=None,
            derivatives_context=None,
            final_position_result=None,
        ),
    )


def test_the_stage_runner_hands_the_finished_report_to_the_evaluator() -> None:
    """终稿跑完之后四个成品槽位必须被填上——评估器审的就是它们。

    不钉这一条，"评估器看不到成品"会以它自己报"四项均为 null"的形式静默复发
    （这正是实机上发生过的那件事）。
    """
    from prophex_gateway.models.prompting import AnalysisExecutionContext
    from prophex_gateway.services.analysis.workflow_helpers import fill_final_report_slots

    report = _fake_report(status="partial")
    context = SimpleNamespace(
        final_report_summary=None,
        final_report_digest=None,
        final_report_structured_levels=None,
        final_position_result=None,
    )

    fill_final_report_slots(cast(AnalysisExecutionContext, context), report)

    assert context.final_report_summary is report.summary
    assert context.final_report_digest is report.digest
    assert context.final_report_structured_levels is report.structured_levels
    assert context.final_position_result is report.position_result


# ---------------------------------------------------------------------------
# Integration tests (real SQLiteStorage + ReportService)
# ---------------------------------------------------------------------------


def test_finalizer_completes_report_and_cancels_timer(tmp_path: Path) -> None:
    storage = _real_storage(tmp_path)
    report = _fake_report(status="completed")
    finalizer = _real_finalizer(storage=storage, report=report)
    task_service = Mock()
    timer = Mock()

    finalizer.complete(
        task_service=task_service,
        task_id="task_test",
        request=_real_request(),
        context=_context(),
        results=[],
        report_id="rpt_test",
        timer=timer,
        final_status="completed",
    )

    # Report is truly persisted in storage.
    raw = storage.get_report_payload("rpt_test")
    assert raw is not None, "report was not persisted to storage"
    persisted = json.loads(raw)
    assert persisted["symbol"] == "BTCUSDT", "persisted symbol mismatch"
    assert persisted["status"] == "completed", "persisted status mismatch"
    task_service.record_report_updated.assert_called_once_with(
        "task_test",
        "rpt_test",
        "completed",
    )
    task_service.complete_execution.assert_called_once_with("task_test", "rpt_test")
    timer.cancel.assert_called_once_with()


def test_finalizer_does_not_publish_completed_report_after_cancel(tmp_path: Path) -> None:
    storage = _real_storage(tmp_path)
    report = _fake_report(status="completed")
    finalizer = _real_finalizer(storage=storage, report=report)
    task_service = Mock()
    task_service.should_cancel.return_value = True
    timer = Mock()

    finalizer.complete(
        task_service=task_service,
        task_id="task_test",
        request=_real_request(),
        context=_context(),
        results=[],
        report_id="rpt_test",
        timer=timer,
        final_status="completed",
    )

    assert storage.get_report_payload("rpt_test") is None
    task_service.finish_cancelled_without_report.assert_called_once_with("task_test")
    task_service.complete_execution.assert_not_called()


def test_finalizer_persists_partial_report(tmp_path: Path) -> None:
    storage = _real_storage(tmp_path)
    report = _fake_report(status="partial", partial_reason="stage_failed", failed_stage="evaluator")
    finalizer, assembler = _finalizer_with_recording_assembler(storage=storage, report=report)
    task_service = Mock()

    finalizer.save_partial_failure(
        task_service=task_service,
        task_id="task_test",
        request=_real_request(),
        context=_context(),
        results=[Mock()],
        report_id="rpt_test",
        partial_reason="stage_failed",
        failed_stage="evaluator",
    )

    # 原因与阶段一路传到了组装器——断在"中间某一层把这它吞了"上。
    assert assembler.assemblies[-1]["partial_reason"] == "stage_failed"
    assert assembler.assemblies[-1]["failed_stage"] == "evaluator"

    raw = storage.get_report_payload("rpt_test")
    assert raw is not None, "partial report was not persisted"
    persisted = json.loads(raw)
    assert persisted["status"] == "partial", "persisted status should be partial"
    assert persisted["partial_reason"] == "stage_failed"
    assert persisted["failed_stage"] == "evaluator"
    task_service.record_report_updated.assert_called_once_with(
        "task_test",
        "rpt_test",
        "partial",
    )


def test_quality_retry_exhaustion_completes_without_log_service(tmp_path: Path) -> None:
    storage = _real_storage(tmp_path)
    report = _fake_report(status="partial", partial_reason="evaluator_not_passed")
    finalizer, assembler = _finalizer_with_recording_assembler(storage=storage, report=report)
    personas = AnalysisPersonaExecutor(
        prompt_builder_service=Mock(),
        persona_runner_service=Mock(),
        pop_validator_service=Mock(),
        log_service=None,
        finalizer=finalizer,
        get_global_timeout=lambda: 600,
    )
    task_service = Mock()
    evaluator_result = SimpleNamespace(
        validation=SimpleNamespace(degraded_reason="unauthorized_reference:FinalReporter")
    )
    timer = threading.Timer(60, lambda: None)
    req = PersonaStageRequest(
        task_service=task_service,
        task_id="task_test",
        request=_real_request(),
        context=_context(),
        results=[],
        run=ExecutionRunContext(
            report_id="rpt_test",
            stage_specs=[],
            total_stages=0,
            started_at=0.0,
            timeout_event=threading.Event(),
            timer=timer,
        ),
        completed_stages=0,
    )

    personas.save_final_report_and_complete(
        req,
        final_status="partial",
        retry_attempted=True,
        evaluator_result=cast(PersonaExecutionResult, evaluator_result),
    )

    raw = storage.get_report_payload("rpt_test")
    assert raw is not None, "report was not persisted after retry exhaustion"
    # 这条路径的 partial 只有一个来源：质量审计有结果但没有判定通过。
    # 原因必须写进去，页面才说得出"不是失败，是没判通过"。
    assert assembler.assemblies[-1]["partial_reason"] == "evaluator_not_passed"
    task_service.record_report_updated.assert_called_once_with(
        "task_test",
        "rpt_test",
        "partial",
    )
    task_service.complete_execution.assert_called_once_with("task_test", "rpt_test")


# ---------------------------------------------------------------------------
# Error-path minimal Mock tests
# ---------------------------------------------------------------------------


def test_finalizer_timeout_cancels_empty_execution_without_report(tmp_path: Path) -> None:
    storage = _real_storage(tmp_path)
    report = _fake_report()
    finalizer = _real_finalizer(storage=storage, report=report)
    task_service = Mock()
    timer = Mock()
    timeout_event = threading.Event()
    timeout_event.set()

    handled = finalizer.check_timeout(
        task_service,
        "task_timeout",
        timer,
        timeout_event,
        _real_request(),
        None,
        [],
        "rpt_timeout",
    )

    assert handled is True, "check_timeout should return True when timeout_event is set"
    task_service.emit_event.assert_called_once_with(
        "task_timeout",
        "workflow_timeout",
        {"task_id": "task_timeout"},
    )
    task_service.finish_cancelled_without_report.assert_called_once_with("task_timeout")
    timer.cancel.assert_called_once_with()


def test_the_mid_run_checkpoint_carries_the_facts_and_signal_events(tmp_path: Path) -> None:
    """中途落盘那一版必须与终稿**同一口径**：它会被存到同一个 report_id。

    此前它比终稿少两样（`technical_facts` → 触发价那条确定性审计整条不出、signal events），
    而进程若在那之后死掉，落库的永久是这一版。这条用例钉的就是"少两样"那件事：没有它，
    任何人把 `_assemble_checkpoint` 改回自己拼参数都不会红。
    """
    storage = _real_storage(tmp_path)
    finalizer, assembler = _finalizer_with_recording_assembler(
        storage=storage, report=_fake_report(status="partial", partial_reason="stage_failed")
    )
    # 这条只走 `finalizer` 那一格，其余协作者一律桩掉（`cast(Any, …)` 与
    # `test_canvas_context_orchestration` 同一写法）。
    unused = cast(Any, SimpleNamespace())
    stages = AnalysisWorkflowStages(
        market_service=unused,
        technical_analysis_service=unused,
        deterministic_analysis_service=unused,
        chart_asset_service=unused,
        objective_facts_service=unused,
        position_service=unused,
        log_service=None,
        personas=unused,
        finalizer=finalizer,
    )
    facts = SimpleNamespace(divergence_readings=[])
    context = cast(
        AnalysisExecutionContext,
        SimpleNamespace(
            snapshot=None,
            technical_facts=facts,
            deterministic_analysis=None,
            derivatives_context=None,
            final_position_result=None,
            risk_per_trade="5",
        ),
    )
    req = cast(
        PersonaStageRequest,
        SimpleNamespace(
            request=_real_request(), task_id="task_checkpoint", context=context, results=[]
        ),
    )

    stages._assemble_checkpoint(req, "rpt_checkpoint")

    passed = assembler.assemblies[-1]
    assert passed["status"] == "partial"
    assert passed["technical_facts"] is facts, "少了它，触发价那条审计在中途那一版里整条不出"
    assert "signal_events" in passed


def test_cancelled_partial_report_save_failure_still_finishes_the_task() -> None:
    report = _fake_report(status="partial", partial_reason="cancelled")
    report_service = Mock()
    report_service.save.side_effect = OSError("database unavailable")
    report_service.get = Mock(side_effect=KeyError)
    assembler = _FakeReportAssembler(report)
    finalizer = AnalysisReportFinalizer(
        report_service=report_service,
        report_assembler_service=cast(ReportAssemblerService, assembler),
        pop_validator_service=Mock(),
        log_service=Mock(),
    )
    task_service = Mock()

    finalizer.finalize_cancelled(
        task_service,
        "task_cancelled",
        _real_request(),
        _context(),
        [Mock()],
        report_id="rpt_cancelled",
    )

    # 取消留下的部分报告也要说得出原因：它是"你取消了"，不是"跑失败了"。
    assert assembler.assemblies[-1]["partial_reason"] == "cancelled"
    task_service.finish_cancelled_without_report.assert_called_once_with("task_cancelled")
    task_service.complete_cancelled_execution.assert_not_called()
