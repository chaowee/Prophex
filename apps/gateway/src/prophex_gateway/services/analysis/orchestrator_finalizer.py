from __future__ import annotations

import logging
import threading
import traceback
from collections.abc import Mapping
from datetime import datetime

from prophex_gateway.models.prompting import (
    AnalysisExecutionContext,
    DeterministicAnalysisBundle,
    PersonaExecutionResult,
)
from prophex_gateway.models.report_provenance import ReportInputProvenance
from prophex_gateway.models.reports import (
    AnalysisReport,
    PositionResult,
    SignalEvent,
)
from prophex_gateway.models.research import StrategicAnchorCard
from prophex_gateway.models.tasks import TaskCreateRequest
from prophex_gateway.models.technical import DerivativeMarketContext, TechnicalFacts
from prophex_gateway.services.analysis.orchestrator_types import (
    StageDegradationRecord,
    is_task_service_shutting_down,
)
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import TaskServiceProtocol
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService
from prophex_gateway.services.report.report_inputs import build_report_input_snapshot
from prophex_gateway.services.report.report_provenance import build_input_provenance
from prophex_gateway.services.report.report_service import ReportService
from prophex_gateway.services.technical.signal_event_service import build_signal_events

logger = logging.getLogger(__name__)


class AnalysisReportFinalizer:
    """Owns report assembly and every terminal execution path."""

    def __init__(
        self,
        *,
        report_service: ReportService,
        report_assembler_service: ReportAssemblerService,
        pop_validator_service: PopValidatorService,
        log_service: LogService | None = None,
    ) -> None:
        self._report_service = report_service
        self._report_assembler_service = report_assembler_service
        self._pop_validator_service = pop_validator_service
        self._log_service = log_service

    def save_report(
        self,
        report: AnalysisReport,
        *,
        request: TaskCreateRequest,
        context: AnalysisExecutionContext,
        persona_results: list[PersonaExecutionResult],
    ) -> None:
        """保存报告 + 输入快照；快照构建失败不拖垮报告。"""
        try:
            inputs = build_report_input_snapshot(request, context, report)
        except Exception:
            message = f"Failed to capture report inputs\n{traceback.format_exc()}"
            if self._log_service:
                self._log_service.error("gateway.orchestrator", message)
            else:
                logger.error(message)
            inputs = None
        self._report_service.save(report, inputs=inputs)

    def assemble_report(
        self,
        *,
        request: TaskCreateRequest,
        task_id: str,
        persona_results: list[PersonaExecutionResult],
        deterministic_analysis: DeterministicAnalysisBundle | None,
        status: str,
        report_id: str,
        derivatives_context: DerivativeMarketContext | None = None,
        position_result: PositionResult | None = None,
        signal_events: list[SignalEvent] | None = None,
        partial_reason: str | None = None,
        failed_stage: str | None = None,
        degraded_stages: list[str] | None = None,
        #: 确定性复核（"方案自己的触发价推翻它自己的评级"）要读多窗口结构，而那份在 facts 里。
        technical_facts: TechnicalFacts | None = None,
        #: 这一次分析实际收到的输入与结构授权账。
        provenance: ReportInputProvenance | None = None,
        #: 按下分析那一刻冻结的实时价及其时刻（快照 `live_price`/`live_price_at` 的盖章）。
        live_price: str | None = None,
        live_price_at: datetime | None = None,
        strategic_anchor: StrategicAnchorCard | None = None,
        strategic_anchor_invalidated_reason: str | None = None,
    ) -> AnalysisReport:
        return self._report_assembler_service.assemble(
            task_id=task_id,
            symbol=request.symbol,
            primary_timeframe=request.timeframe,
            reference_timeframes=list(request.reference_timeframes),
            persona_results=persona_results,
            deterministic_analysis=deterministic_analysis,
            status=status,
            report_id=report_id,
            output_language=request.output_language,
            reference_report_id=request.reference_report_id,
            position_result=position_result,
            quality_score=self._pop_validator_service.compute_quality_score(persona_results),
            derivatives_context=derivatives_context,
            signal_events=signal_events or [],
            partial_reason=partial_reason,
            failed_stage=failed_stage,
            degraded_stages=degraded_stages,
            technical_facts=technical_facts,
            provenance=provenance,
            live_price=live_price,
            live_price_at=live_price_at,
            strategic_anchor=strategic_anchor,
            strategic_anchor_invalidated_reason=strategic_anchor_invalidated_reason,
        )

    def assemble_from_context(
        self,
        request: TaskCreateRequest,
        task_id: str,
        persona_results: list[PersonaExecutionResult],
        context: AnalysisExecutionContext,
        status: str,
        report_id: str,
        partial_reason: str | None = None,
        failed_stage: str | None = None,
        degraded_stages: list[str] | None = None,
        stage_degradations: Mapping[str, StageDegradationRecord] | None = None,
    ) -> AnalysisReport:
        """从 context 装配一份报告：确定性/衍生品/仓位/signal events 全从它取。

        公开（不是 `_assemble_from_context`）：`orchestrator_workflow._assemble_checkpoint` 也走它
        ——那一版会被存到与终稿同一个 report_id，两处参数各拼一遍的表现是"中途那一版比终稿少
        三样东西"，而三样都不会红任何门禁。
        """
        signal_events: list[SignalEvent] = []
        snapshot = getattr(context, "snapshot", None)
        technical_facts = getattr(context, "technical_facts", None)
        if (
            snapshot is not None
            and technical_facts is not None
            and context.deterministic_analysis is not None
        ):
            signal_events = build_signal_events(
                snapshot=snapshot,
                technical_facts=technical_facts,
                derivatives_context=context.derivatives_context,
                deterministic_analysis=context.deterministic_analysis,
                language=request.output_language,
            )
        provenance = build_input_provenance(
            request,
            context,
            persona_results,
            degraded_stages,
            stage_degradations=stage_degradations,
        )
        snapshot = getattr(context, "snapshot", None)
        return self.assemble_report(
            request=request,
            task_id=task_id,
            persona_results=persona_results,
            deterministic_analysis=context.deterministic_analysis,
            status=status,
            report_id=report_id,
            derivatives_context=context.derivatives_context,
            position_result=context.final_position_result,
            signal_events=signal_events,
            partial_reason=partial_reason,
            failed_stage=failed_stage,
            degraded_stages=degraded_stages,
            # 确定性复核（"方案自己的触发价推翻它自己的评级"）要读多窗口结构，而那份在 facts 里。
            technical_facts=technical_facts,
            provenance=provenance,
            # 冻结现价盖章：报告级"现价"就是快照按下那一刻的那一口价。
            live_price=snapshot.live_price if snapshot is not None else None,
            live_price_at=snapshot.live_price_at if snapshot is not None else None,
            strategic_anchor=getattr(context, "strategic_anchor", None),
            strategic_anchor_invalidated_reason=getattr(
                context, "strategic_anchor_invalidated_reason", None
            ),
        )

    def finalize_cancelled(
        self,
        task_service: TaskServiceProtocol,
        task_id: str,
        request: TaskCreateRequest,
        context: AnalysisExecutionContext | None,
        persona_results: list[PersonaExecutionResult],
        *,
        report_id: str,
        degraded_stages: list[str] | None = None,
        stage_degradations: Mapping[str, StageDegradationRecord] | None = None,
    ) -> None:
        if not persona_results:
            task_service.finish_cancelled_without_report(task_id)
            return
        assert context is not None
        report = self.assemble_from_context(
            request,
            task_id,
            persona_results,
            context,
            "partial",
            report_id,
            partial_reason="cancelled",
            degraded_stages=degraded_stages,
            stage_degradations=stage_degradations,
        )
        try:
            self.save_report(
                report,
                request=request,
                context=context,
                persona_results=persona_results,
            )
            task_service.record_report_updated(task_id, report.report_id, report.status)
        except Exception:
            if self._log_service:
                self._log_service.error(
                    "gateway.orchestrator",
                    f"Failed to save cancelled partial report\n{traceback.format_exc()}",
                )
            task_service.finish_cancelled_without_report(task_id)
            return
        task_service.complete_cancelled_execution(task_id, report.report_id)

    def check_timeout(
        self,
        task_service: TaskServiceProtocol,
        task_id: str,
        timer: threading.Timer,
        timeout_event: threading.Event,
        request: TaskCreateRequest,
        context: AnalysisExecutionContext | None,
        results: list[PersonaExecutionResult],
        report_id: str,
        *,
        degraded_stages: list[str] | None = None,
        stage_degradations: Mapping[str, StageDegradationRecord] | None = None,
    ) -> bool:
        if not timeout_event.is_set():
            return False
        task_service.emit_event(task_id, "workflow_timeout", {"task_id": task_id})
        task_service.cancel_task(task_id)
        timer.cancel()
        self.finalize_cancelled(
            task_service,
            task_id,
            request,
            context,
            results,
            report_id=report_id,
            degraded_stages=degraded_stages,
            stage_degradations=stage_degradations,
        )
        return True

    def complete(
        self,
        *,
        task_service: TaskServiceProtocol,
        task_id: str,
        request: TaskCreateRequest,
        context: AnalysisExecutionContext,
        results: list[PersonaExecutionResult],
        report_id: str,
        timer: threading.Timer,
        final_status: str,
        partial_reason: str | None = None,
        degraded_stages: list[str] | None = None,
        stage_degradations: Mapping[str, StageDegradationRecord] | None = None,
    ) -> None:
        if is_task_service_shutting_down(task_service):
            timer.cancel()
            return
        if task_service.should_cancel(task_id) is True:
            # 用户已取消：终稿不得再落成 completed，否则任务与报告会互相矛盾。
            self.finalize_cancelled(
                task_service,
                task_id,
                request,
                context,
                results,
                report_id=report_id,
                degraded_stages=degraded_stages,
                stage_degradations=stage_degradations,
            )
            return
        report = self.assemble_from_context(
            request,
            task_id,
            results,
            context,
            final_status,
            report_id,
            partial_reason=partial_reason,
            degraded_stages=degraded_stages,
            stage_degradations=stage_degradations,
        )
        self.save_report(
            report,
            request=request,
            context=context,
            persona_results=results,
        )
        task_service.record_report_updated(task_id, report.report_id, report.status)
        timer.cancel()
        task_service.complete_execution(task_id, report.report_id)

    def save_partial_failure(
        self,
        *,
        task_service: TaskServiceProtocol,
        task_id: str,
        request: TaskCreateRequest,
        context: AnalysisExecutionContext,
        results: list[PersonaExecutionResult],
        report_id: str,
        partial_reason: str | None = None,
        failed_stage: str | None = None,
        degraded_stages: list[str] | None = None,
        stage_degradations: Mapping[str, StageDegradationRecord] | None = None,
    ) -> None:
        if not results:
            return
        report = self.assemble_from_context(
            request,
            task_id,
            results,
            context,
            "partial",
            report_id,
            partial_reason=partial_reason,
            failed_stage=failed_stage,
            degraded_stages=degraded_stages,
            stage_degradations=stage_degradations,
        )
        try:
            self.save_report(
                report,
                request=request,
                context=context,
                persona_results=results,
            )
            task_service.record_report_updated(task_id, report.report_id, report.status)
        except Exception:
            if self._log_service:
                self._log_service.error(
                    "gateway.orchestrator",
                    f"Failed to save partial report\n{traceback.format_exc()}",
                )
