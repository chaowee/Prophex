from __future__ import annotations

import threading
from dataclasses import replace
from uuid import uuid4

from prophex_gateway.localization import output_language_context
from prophex_gateway.models.percent import readable_percent
from prophex_gateway.models.prompting import PersonaExecutionResult
from prophex_gateway.models.tasks import TaskCreateRequest
from prophex_gateway.services.analysis.deterministic_analysis_service import (
    DeterministicAnalysisService,
)
from prophex_gateway.services.analysis.orchestrator_finalizer import AnalysisReportFinalizer
from prophex_gateway.services.analysis.orchestrator_personas import AnalysisPersonaExecutor
from prophex_gateway.services.analysis.orchestrator_types import (
    ExecutionRunContext,
    PersonaStageRequest,
    is_task_service_shutting_down,
)
from prophex_gateway.services.analysis.orchestrator_workflow import AnalysisWorkflowStages
from prophex_gateway.services.analysis.persona_runner_service import PersonaRunnerService
from prophex_gateway.services.analysis.plan_selection import (
    sync_judge_plan_selection,
)
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.analysis.workflow_stages import (
    build_persona_plan,
    build_stage_specs,
)
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.price_decimal import plain_decimal_str
from prophex_gateway.services.infra.protocols import (
    StrategicAnchorContextProvider,
    TaskServiceProtocol,
)
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.recognition.recognition_service import RecognitionService
from prophex_gateway.services.report.reference_card import build_reference_card
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService
from prophex_gateway.services.report.report_outcome_service import ReportOutcomeService
from prophex_gateway.services.report.report_service import ReportService
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFactsService
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService
from prophex_gateway.services.trading.position_service import PositionService


class AnalysisOrchestratorService:
    """分析编排服务：按工作流阶段依次调度各 persona 运行，汇总结果并组装最终分析报告。

    主要方法：execute
    """

    def __init__(
        self,
        *,
        market_service: MarketService,
        technical_analysis_service: TechnicalAnalysisService,
        deterministic_analysis_service: DeterministicAnalysisService,
        chart_asset_service: ChartAssetService,
        objective_facts_service: ObjectiveFactsService,
        prompt_builder_service: PromptBuilderService,
        persona_runner_service: PersonaRunnerService,
        position_service: PositionService,
        pop_validator_service: PopValidatorService,
        report_assembler_service: ReportAssemblerService,
        report_service: ReportService,
        report_outcome_service: ReportOutcomeService | None = None,
        recognition_service: RecognitionService | None = None,
        strategic_anchor_service: StrategicAnchorContextProvider | None = None,
        global_timeout_seconds: int = 600,
        log_service: LogService | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._global_timeout_seconds = global_timeout_seconds
        self._clock = clock
        self._report_service = report_service
        self._report_outcome_service = report_outcome_service
        self._strategic_anchor_service = strategic_anchor_service
        self._finalizer = AnalysisReportFinalizer(
            report_service=report_service,
            report_assembler_service=report_assembler_service,
            pop_validator_service=pop_validator_service,
            log_service=log_service,
        )
        self._personas = AnalysisPersonaExecutor(
            prompt_builder_service=prompt_builder_service,
            persona_runner_service=persona_runner_service,
            pop_validator_service=pop_validator_service,
            log_service=log_service,
            finalizer=self._finalizer,
            get_global_timeout=lambda: self._global_timeout_seconds,
            clock=clock,
        )
        self._workflow = AnalysisWorkflowStages(
            market_service=market_service,
            technical_analysis_service=technical_analysis_service,
            deterministic_analysis_service=deterministic_analysis_service,
            chart_asset_service=chart_asset_service,
            objective_facts_service=objective_facts_service,
            position_service=position_service,
            log_service=log_service,
            personas=self._personas,
            finalizer=self._finalizer,
            recognition_service=recognition_service,
            clock=clock,
        )
        self._log_service = log_service

    def set_global_timeout(self, timeout_seconds: int) -> None:
        self._global_timeout_seconds = timeout_seconds

    def set_settings_service(self, settings_service: SettingsService) -> None:
        """Inject SettingsService after startup (settings created in startup, not __init__)."""
        self._personas.set_settings_service(settings_service)

    @staticmethod
    def _resolve_report_id(task_service: TaskServiceProtocol, task_id: str) -> str:
        """崩溃恢复重跑时优先复用既有 report_id，覆盖同份检查点报告而非留下孤儿报告。"""
        get_task = getattr(task_service, "get_task", None)
        if callable(get_task):
            try:
                task = get_task(task_id)
                existing = getattr(task, "report_id", None)
                if isinstance(existing, str) and existing.strip():
                    return existing
            except KeyError:
                return f"rpt_{uuid4().hex[:12]}"
        return f"rpt_{uuid4().hex[:12]}"

    def execute(self, task_service: TaskServiceProtocol, task_id: str) -> None:
        report_id = self._resolve_report_id(task_service, task_id)
        request = task_service.get_task_request(task_id)
        stage_specs = build_stage_specs(request, build_persona_plan(request.workflow))
        total_stages = len(stage_specs)

        timeout_event = threading.Event()
        timer = threading.Timer(self._global_timeout_seconds, lambda: timeout_event.set())
        timer.daemon = True
        run = ExecutionRunContext(
            report_id=report_id,
            stage_specs=stage_specs,
            total_stages=total_stages,
            started_at=self._clock.monotonic(),
            timeout_event=timeout_event,
            timer=timer,
        )
        timer.start()
        # try/finally 兜底所有异常路径，确保 timer 被 cancel，
        # 避免非守护线程延迟进程退出（默认 600s）。
        try:
            with output_language_context(request.output_language):
                self._execute_impl(task_service, task_id, request, run)
        finally:
            run.timer.cancel()

    def _execute_impl(
        self,
        task_service: TaskServiceProtocol,
        task_id: str,
        request: TaskCreateRequest,
        run: ExecutionRunContext,
    ) -> None:
        """阶段化编排：每个阶段抽到独立子方法，返回 None 表示提前退出。"""
        results: list[PersonaExecutionResult] = []

        data = self._workflow.gather_data_stage(
            task_service,
            task_id,
            request,
            run,
        )
        if data is None:
            return
        snapshot, derivatives_context, completed_stages = data

        technical_stage = self._workflow.build_technical_context(
            task_service,
            task_id,
            request,
            run,
            completed_stages,
            snapshot,
            derivatives_context,
        )
        if technical_stage is None:
            return
        context, completed_stages = technical_stage
        if is_task_service_shutting_down(task_service):
            run.timer.cancel()
            return
        if task_service.should_cancel(task_id):
            run.timer.cancel()
            self._finalizer.finalize_cancelled(
                task_service,
                task_id,
                request,
                context,
                results,
                report_id=run.report_id,
                degraded_stages=list(run.degraded_stages),
                stage_degradations=dict(run.stage_degradations),
            )
            return
        # 单笔风险在这一次分析开始时解析成**一个有效值**：仓位输入的本次覆盖优先，其次不填本金时的
        # 单笔风险覆盖，最后退回设置里的默认值。此后仓位阶段与 FinalReporter 的仓位参数读同一份。
        requested_risk: str | None = None
        if (
            request.position_inputs is not None
            and request.position_inputs.risk_per_trade is not None
        ):
            requested_risk = request.position_inputs.risk_per_trade
        elif request.risk_per_trade is not None:
            requested_risk = readable_percent(
                plain_decimal_str(request.risk_per_trade.normalize())
            ) or plain_decimal_str(request.risk_per_trade.normalize())
        context.risk_per_trade = requested_risk or self._personas.default_risk_per_trade()

        if request.reference_report_id is not None:
            # 只加载被引用的那一份，并把它压成有界卡片；不顺着 B.reference 再取 A。
            # 排队/执行期间被引用报告可能被用户删除：降级为无卡片继续（报告页的引用链
            # 如实显示"已被删除"），不为一次删除把已付了数据采集成本的整轮分析炸掉。
            try:
                reference_report = self._report_service.get(request.reference_report_id)
            except KeyError:
                reference_report = None
                if self._log_service is not None:
                    self._log_service.warning(
                        "gateway.tasks",
                        "Referenced report vanished while the task was pending; continuing without a reference card",
                        task_id=task_id,
                    )
            if reference_report is not None:
                prior_outcome = (
                    self._report_outcome_service.evaluate(reference_report)
                    if self._report_outcome_service is not None
                    else None
                )
                context.reference_card = build_reference_card(
                    reference_report, plan_outcome=prior_outcome
                )
            else:
                context.reference_card = None

        if self._strategic_anchor_service is not None:
            effective_anchor, tripped_anchor = self._strategic_anchor_service.get_effective_anchor(
                request.symbol
            )
            context.strategic_anchor = effective_anchor
            if tripped_anchor is not None:
                context.strategic_anchor_invalidated_reason = (
                    tripped_anchor.guardrail_reason or tripped_anchor.guardrail_status
                )
                if self._log_service is not None:
                    self._log_service.info(
                        "gateway.research",
                        "Strategic anchor auto-invalidated by mechanical guardrail before analysis",
                        task_id=task_id,
                        anchor_id=tripped_anchor.anchor_id,
                        reason=context.strategic_anchor_invalidated_reason,
                    )

        req = PersonaStageRequest(
            task_service=task_service,
            task_id=task_id,
            request=request,
            context=context,
            results=results,
            run=run,
            completed_stages=completed_stages,
        )

        next_stages = self._workflow.run_persona_plan_loop(req)
        if next_stages is None:
            return
        req = replace(req, completed_stages=next_stages)

        # 全部前序分析与辩论阶段完成后，将终审裁决与三态方案选择同步至上下文供仓位与终稿使用。
        sync_judge_plan_selection(context, results)

        next_stages = self._workflow.run_position_stage(req)
        if next_stages is None:
            return
        req = replace(req, completed_stages=next_stages)

        next_stages = self._workflow.run_final_reporter_stage(req)
        if next_stages is None:
            return
        req = replace(req, completed_stages=next_stages)

        self._workflow.run_evaluator_stage_with_retry(req)
