from __future__ import annotations

from dataclasses import replace
from time import sleep
from typing import cast

from prophex_gateway.json_types import JSONObject
from prophex_gateway.models.prompting import (
    AnalysisExecutionContext,
)
from prophex_gateway.models.reports import TRADE_SIDES, AnalysisReport
from prophex_gateway.models.tasks import TaskCreateRequest
from prophex_gateway.models.technical import DerivativeMarketContext, MarketAnalysisSnapshot
from prophex_gateway.services.analysis import technical_context as tech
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
from prophex_gateway.services.analysis.plan_selection import (
    selected_plan_waits_for_trigger,
)
from prophex_gateway.services.analysis.recognition_context import build_recognized_structures
from prophex_gateway.services.analysis.workflow_helpers import (
    build_objective_backgrounds,
    build_persona_plan,
    extract_evaluator_fatal_defects,
    fill_final_report_slots,
    group_persona_waves,
    log_skipped_retry_defects,
    record_stage_completed,
    record_stage_started,
    route_defect_to_retry_persona,
    stage_index,
)
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.chart.fibonacci_readout import fibonacci_readouts_for
from prophex_gateway.services.geometry_readout import geometry_readouts_for
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import TaskServiceProtocol
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market.request_budget import background_budget_pacing
from prophex_gateway.services.prompt_builder.canvas_context import chart_content_payloads
from prophex_gateway.services.recognition.recognition_service import RecognitionService
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFactsService
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService
from prophex_gateway.services.trading.position_service import PositionService


class AnalysisWorkflowStages:
    """Data gathering, stage progression and evaluator retry workflow."""

    def __init__(
        self,
        *,
        market_service: MarketService,
        technical_analysis_service: TechnicalAnalysisService,
        deterministic_analysis_service: DeterministicAnalysisService,
        chart_asset_service: ChartAssetService,
        objective_facts_service: ObjectiveFactsService,
        position_service: PositionService,
        log_service: LogService | None,
        personas: AnalysisPersonaExecutor,
        finalizer: AnalysisReportFinalizer,
        recognition_service: RecognitionService | None = None,
    ) -> None:
        self._market_service = market_service
        self._technical_analysis_service = technical_analysis_service
        self._deterministic_analysis_service = deterministic_analysis_service
        self._chart_asset_service = chart_asset_service
        self._objective_facts_service = objective_facts_service
        self._position_service = position_service
        self._log_service = log_service
        self._personas = personas
        self._finalizer = finalizer
        self._recognition_service = recognition_service or RecognitionService()

    def _abort_pre_context(
        self,
        task_service: TaskServiceProtocol,
        task_id: str,
        request: TaskCreateRequest,
        run: ExecutionRunContext,
    ) -> bool:
        if is_task_service_shutting_down(task_service):
            if run.timer is not None:
                run.timer.cancel()
            return True
        cancel_fn = getattr(task_service, "should_cancel", None)
        if callable(cancel_fn) and bool(cancel_fn(task_id)):
            if run.timer is not None:
                run.timer.cancel()
            self._finalizer.finalize_cancelled(
                task_service, task_id, request, None, [], report_id=run.report_id
            )
            return True
        if not run.timeout_event.is_set():
            return False
        return self._finalizer.check_timeout(
            task_service,
            task_id,
            run.timer,
            run.timeout_event,
            request,
            None,
            [],
            run.report_id,
        )

    def _abort_stage(self, req: PersonaStageRequest) -> bool:
        if is_task_service_shutting_down(req.task_service):
            req.run.timer.cancel()
            return True
        if req.task_service.should_cancel(req.task_id):
            req.run.timer.cancel()
            self._finalizer.finalize_cancelled(
                req.task_service,
                req.task_id,
                req.request,
                req.context,
                req.results,
                report_id=req.run.report_id,
                degraded_stages=list(req.run.degraded_stages),
                stage_degradations=dict(req.run.stage_degradations),
            )
            return True
        return self._check_timeout(req)

    def gather_data_stage(
        self,
        task_service: TaskServiceProtocol,
        task_id: str,
        request: TaskCreateRequest,
        run: ExecutionRunContext,
    ) -> tuple[MarketAnalysisSnapshot, DerivativeMarketContext, int] | None:
        """数据采集阶段：技术快照与一次跨周期衍生品背景。"""
        stage_specs = run.stage_specs
        total_stages = run.total_stages
        timeout_event = run.timeout_event
        completed_stages = 0
        task_service.record_workflow_started(task_id, total_stages=total_stages)
        data_stage_index = stage_index(stage_specs, "data_gathering")
        record_stage_started(
            task_service,
            task_id,
            "data_gathering",
            data_stage_index,
            total_stages,
            "market_core_loading",
        )

        def stop_gather() -> bool:
            return (
                task_service.should_cancel(task_id)
                or is_task_service_shutting_down(task_service)
                or timeout_event.is_set()
            )

        snapshot = self._market_service.build_snapshot(
            request.symbol,
            timeframe=request.timeframe,
            output_language=request.output_language,
            should_stop=stop_gather,
            # **extra：补数可见化把根数账（backfill_detail）随事件带进时间线。
            progress_callback=lambda note, **extra: task_service.record_stage_event(
                task_id,
                "data_gathering",
                "stage_progress",
                {"stage_id": "data_gathering", "note": note, **extra},
                total_stages=total_stages,
                current_index=data_stage_index,
                current_label="data_gathering",
                current_note=note,
            ),
        )
        if self._abort_pre_context(task_service, task_id, request, run):
            return None
        with background_budget_pacing(should_stop=stop_gather):
            derivatives_context = self._market_service.build_derivatives_context(
                request.symbol,
                progress_callback=lambda note, **extra: task_service.record_stage_event(
                    task_id,
                    "data_gathering",
                    "stage_progress",
                    {"stage_id": "data_gathering", "note": note, **extra},
                    total_stages=total_stages,
                    current_index=data_stage_index,
                    current_label="data_gathering",
                    current_note=note,
                ),
            )
        if self._abort_pre_context(task_service, task_id, request, run):
            return None
        completed_stages += 1
        snapshot_note = (
            "market_snapshot_complete"
            if derivatives_context.sentiment_collection_status == "complete"
            else "market_derivatives_partial"
        )
        data_payload = {
            "symbol": request.symbol,
            "derivatives_collection_status": derivatives_context.sentiment_collection_status,
            "derivatives_missing_sources": derivatives_context.sentiment_missing_sources,
            "derivatives_wait_ms": derivatives_context.sentiment_wait_ms,
        }
        if derivatives_context.sentiment_collection_status == "complete":
            record_stage_completed(
                task_service,
                task_id,
                "data_gathering",
                completed_stages,
                total_stages,
                data_payload,
                snapshot_note,
            )
        else:
            task_service.record_stage_event(
                task_id,
                "data_gathering",
                "stage_degraded",
                # 载荷元素均为 JSON 安全类型；dict 对值类型不变，故显式收窄到 JSONObject。
                cast(
                    JSONObject,
                    {
                        "stage_id": "data_gathering",
                        "reason": "market_derivatives_partial",
                        **data_payload,
                    },
                ),
                completed_stages=completed_stages,
                total_stages=total_stages,
                current_index=completed_stages,
                current_label="data_gathering",
                current_note=snapshot_note,
            )

        if self._abort_pre_context(task_service, task_id, request, run):
            return None
        return snapshot, derivatives_context, completed_stages

    def build_technical_context(
        self,
        task_service: TaskServiceProtocol,
        task_id: str,
        request: TaskCreateRequest,
        run: ExecutionRunContext,
        completed_stages: int,
        snapshot: MarketAnalysisSnapshot,
        derivatives_context: DerivativeMarketContext,
    ) -> tuple[AnalysisExecutionContext, int] | None:
        """技术面事实 + 确定性分析 + 构造 AnalysisExecutionContext。"""
        stage_specs = run.stage_specs
        total_stages = run.total_stages
        technical_stage_index = stage_index(stage_specs, "technical_facts")
        record_stage_started(
            task_service,
            task_id,
            "technical_facts",
            technical_stage_index,
            total_stages,
            "technical_facts_computing",
        )
        technical_facts = tech.facts(self._technical_analysis_service, request, snapshot)

        cancel_fn = getattr(task_service, "should_cancel", None)

        def should_stop() -> bool:
            return (
                (bool(cancel_fn(task_id)) if callable(cancel_fn) else False)
                or is_task_service_shutting_down(task_service)
                or run.timeout_event.is_set()
            )

        reference_snapshots: list[MarketAnalysisSnapshot] = []
        for timeframe in request.reference_timeframes:
            if self._abort_pre_context(task_service, task_id, request, run):
                return None
            ref_snap = self._market_service.build_snapshot(
                request.symbol,
                timeframe=timeframe,
                output_language=request.output_language,
                progress_callback=lambda note, reference_timeframe=timeframe, **extra: (
                    task_service.record_stage_event(
                        task_id,
                        "technical_facts",
                        "stage_progress",
                        {
                            "stage_id": "technical_facts",
                            "note": note,
                            "reference_timeframe": reference_timeframe,
                            **extra,
                        },
                        total_stages=total_stages,
                        current_index=technical_stage_index,
                        current_label="technical_facts",
                        current_note=note,
                    )
                ),
                should_stop=should_stop,
            )
            if self._abort_pre_context(task_service, task_id, request, run):
                return None
            reference_snapshots.append(tech.align_snapshot_anchor(snapshot, ref_snap))
        if self._abort_pre_context(task_service, task_id, request, run):
            return None
        reference_technical_facts = tech.reference(
            self._technical_analysis_service, request, reference_snapshots
        )
        # 目标周期：TP2 的来源。它不进参考集的队（对齐投票仍是用户选的那几档），
        # 取不到也不让整次分析失败——只让 TP2 缺席。
        raw_objective = tech.objective_snapshot(
            request,
            reference_snapshots,
            lambda symbol, timeframe: self._market_service.build_snapshot(
                symbol,
                timeframe=timeframe,
                output_language=request.output_language,
                should_stop=should_stop,
            ),
        )
        if self._abort_pre_context(task_service, task_id, request, run):
            return None
        objective_snapshot = (
            tech.align_snapshot_anchor(snapshot, raw_objective)
            if raw_objective is not None
            else None
        )
        objective_technical_facts = tech.objective_facts(
            self._technical_analysis_service,
            request,
            objective_snapshot,
            reference_snapshots,
            reference_technical_facts,
        )
        # 先读取当前可见手绘画布资产并计算派生读数，使确定性方案族能同步生成 `canvas_level` 候选，
        # 同时保证全部 persona 共享同一份画布快照。
        assets = (
            []
            if self._chart_asset_service.is_layers_globally_hidden()
            else self._chart_asset_service.list_assets(request.symbol)
        )
        window_start = snapshot.candles[0].ts if snapshot.candles else None
        window_end = snapshot.candles[-1].ts if snapshot.candles else None
        chart_content = chart_content_payloads(
            assets,
            timeframe=request.timeframe,
            window_start=window_start,
            window_end=window_end,
        )
        backgrounds = build_objective_backgrounds(
            request,
            snapshot,
            reference_snapshots,
            self._objective_facts_service,
        )
        recognized_structures = build_recognized_structures(
            self._recognition_service,
            snapshot=snapshot,
            request=request,
            reference_snapshots=reference_snapshots,
        )
        fibonacci_readouts = fibonacci_readouts_for(
            chart_content,
            basis_price=snapshot.live_price,
            price_scale=request.price_scale,
        )
        geometry_readouts = geometry_readouts_for(
            chart_content,
            snapshot=snapshot,
            current_price=snapshot.live_price,
            price_scale=request.price_scale,
        )
        deterministic_analysis = self._deterministic_analysis_service.compute(
            snapshot=snapshot,
            technical_facts=technical_facts,
            derivatives_context=derivatives_context,
            reference_snapshots=reference_snapshots,
            reference_technical_facts=reference_technical_facts,
            objective_snapshot=objective_snapshot,
            objective_technical_facts=objective_technical_facts,
            objective_timeframe=request.objective_timeframe,
            chart_content=chart_content,
            geometry_readouts=geometry_readouts,
            recognized_structures=recognized_structures,
            output_language=request.output_language,
        )
        market_regime_summary = self._deterministic_analysis_service.build_market_regime_summary(
            deterministic_analysis
        )
        completed_stages += 1
        record_stage_completed(
            task_service,
            task_id,
            "technical_facts",
            completed_stages,
            total_stages,
            {
                "generated_at": technical_facts.generated_at.isoformat(),
                "chart_assets": len(chart_content),
                "geometry_readouts": len(geometry_readouts),
            },
            "technical_facts_complete",
        )

        context = AnalysisExecutionContext(
            task=request,
            symbol=request.symbol,
            output_language=request.output_language,
            snapshot=snapshot,
            technical_facts=technical_facts,
            deterministic_analysis=deterministic_analysis,
            derivatives_context=derivatives_context,
            reference_snapshots=reference_snapshots,
            reference_technical_facts=reference_technical_facts,
            objective_snapshot=objective_snapshot,
            objective_technical_facts=objective_technical_facts,
            market_regime_summary=market_regime_summary,
            chart_content=chart_content,
            fibonacci_readouts=fibonacci_readouts,
            geometry_readouts=geometry_readouts,
            backgrounds=backgrounds,
            recognized_structures=recognized_structures,
        )
        return context, completed_stages

    def _check_timeout(self, req: PersonaStageRequest) -> bool:
        """每段开始前同一份时间/取消判据。"""
        return self._finalizer.check_timeout(
            req.task_service,
            req.task_id,
            req.run.timer,
            req.run.timeout_event,
            req.request,
            req.context,
            req.results,
            req.run.report_id,
            degraded_stages=list(req.run.degraded_stages),
            stage_degradations=dict(req.run.stage_degradations),
        )

    def run_persona_plan_loop(
        self,
        req: PersonaStageRequest,
    ) -> int | None:
        """按并行执行波运行前序与辩论 persona（独立同波角色并发推理，主线程按固定顺序落账）。"""
        if self._check_timeout(req):
            return None

        persona_plan = build_persona_plan(req.request.workflow)
        waves = group_persona_waves(persona_plan)
        per_step_delay = max(
            req.task_service.completion_interval_seconds / max(len(waves) + 2, 1), 0.01
        )

        completed_stages = req.completed_stages
        for wave in waves:
            if self._abort_stage(req):
                return None

            stage_req = replace(req, completed_stages=completed_stages)
            completed_stages = self._personas.run_persona_wave(stage_req, wave)

            remaining_delay = per_step_delay
            while (
                remaining_delay > 0
                and not req.task_service.should_cancel(req.task_id)
                and not is_task_service_shutting_down(req.task_service)
            ):
                step_sleep = min(0.02, remaining_delay)
                sleep(step_sleep)
                remaining_delay -= step_sleep
        return completed_stages

    def run_position_stage(
        self,
        req: PersonaStageRequest,
    ) -> int | None:
        """可选的 position 阶段：估算 final_position_result（含 cancel/timeout 检查）。"""
        run = req.run
        stage_specs = run.stage_specs
        total_stages = run.total_stages
        if not req.request.workflow.includes_position:
            return req.completed_stages
        if self._abort_stage(req):
            return None

        position_stage_index = stage_index(stage_specs, "position")
        record_stage_started(
            req.task_service, req.task_id, "position", position_stage_index, total_stages
        )
        levels = req.context.deterministic_analysis.structured_levels
        selected_direction = req.context.deterministic_analysis.execution_plans.selected_direction
        position_direction = selected_direction if selected_direction in TRADE_SIDES else "neutral"
        risk_per_trade = req.context.risk_per_trade
        account_capital = (
            req.request.position_inputs.account_capital
            if req.request.position_inputs is not None
            else None
        )
        completed_stages = req.completed_stages + 1
        plans = req.context.deterministic_analysis.execution_plans
        if selected_plan_waits_for_trigger(plans):
            skip_reason = (
                "no_actionable_plan" if not plans.selected_plan else "conditional_not_triggered"
            )
            req.context.final_position_result = None
            if "position" in req.run.degraded_stages:
                req.run.degraded_stages.remove("position")
            req.run.stage_degradations.pop("position", None)
            record_stage_completed(
                req.task_service,
                req.task_id,
                "position",
                completed_stages,
                total_stages,
                {"available": False, "reason": skip_reason},
            )
            return completed_stages
        if risk_per_trade is None or account_capital is None:
            # 有效风险在分析开始时已解析（本次覆盖或设置默认）；本金来自本次请求。
            # 缺了就如实记为输入降级，不要把"没算"写成"算出来是空"。
            reason = (
                "position_risk_missing" if risk_per_trade is None else "position_inputs_missing"
            )
            if "position" not in req.run.degraded_stages:
                req.run.degraded_stages.append("position")
            req.run.stage_degradations["position"] = ("input", reason)
            req.task_service.record_stage_event(
                req.task_id,
                "position",
                "stage_degraded",
                {
                    "stage_id": "position",
                    "reason": reason,
                    "degraded": True,
                },
                completed_stages=completed_stages,
                total_stages=total_stages,
                current_index=position_stage_index,
                current_label="position",
            )
            return completed_stages
        if "position" in req.run.degraded_stages:
            req.run.degraded_stages.remove("position")
        req.run.stage_degradations.pop("position", None)
        fallback_price = req.context.snapshot.live_price or req.context.snapshot.candles[-1].close
        req.context.final_position_result = self._position_service.estimate(
            symbol=req.request.symbol,
            price=fallback_price,
            direction=position_direction,
            account_capital=account_capital,
            risk_per_trade=risk_per_trade,
            entry_price_hint=levels.entry_hint or fallback_price,
            stop_loss_hint=levels.invalidation_level,
            target_price_hint=levels.target_level,
            output_language=req.request.output_language,
        )
        record_stage_completed(
            req.task_service,
            req.task_id,
            "position",
            completed_stages,
            total_stages,
            {"available": req.context.final_position_result is not None},
        )
        return completed_stages

    def run_final_reporter_stage(
        self,
        req: PersonaStageRequest,
    ) -> int | None:
        """final_report persona 阶段：组装 partial + 调用 FinalReporter + 保存 partial 报告。"""
        run = req.run
        timer = run.timer
        report_id = run.report_id
        if self._abort_stage(req):
            return None

        # final_report stage 在 `execute` 主 try/finally 之外，需要自己那层 try/except——
        # 确保 FinalReporter 失败抛 RuntimeError 时也取消 timer，避免非守护线程泄漏。
        try:
            completed_stages = self._personas.run_persona_stage(
                req,
                stage_id="final_report",
                persona="FinalReporter",
                round_index=1,
                is_rebuttal=False,
                prior_context_only=True,
            )
        except (RuntimeError, ValueError, OSError):
            timer.cancel()
            raise

        if self._abort_stage(req):
            return None

        checkpoint = self._assemble_checkpoint(req, report_id)
        self._finalizer.save_report(
            checkpoint,
            request=req.request,
            context=req.context,
            persona_results=req.results,
        )
        req.task_service.record_report_updated(req.task_id, checkpoint.report_id, checkpoint.status)
        fill_final_report_slots(req.context, checkpoint)
        return completed_stages

    def _assemble_checkpoint(
        self,
        req: PersonaStageRequest,
        report_id: str,
    ) -> AnalysisReport:
        """装配一次"终稿已就绪"的报告（不落库），终稿阶段与评估重试共用同一装配口径。"""
        run = getattr(req, "run", None)
        return self._finalizer.assemble_from_context(
            req.request,
            req.task_id,
            req.results,
            req.context,
            "partial",
            report_id,
            degraded_stages=list(run.degraded_stages) if run is not None else None,
            stage_degradations=dict(run.stage_degradations) if run is not None else None,
        )

    def run_evaluator_stage_with_retry(
        self,
        req: PersonaStageRequest,
    ) -> None:
        """Evaluator 阶段 + 缺陷注入 + retry 路由 + 最终 save + complete_execution。"""
        run = req.run
        timer = run.timer
        report_id = run.report_id
        if self._abort_stage(req):
            return

        completed_stages = req.completed_stages
        active_stage = "evaluator"
        try:
            evaluator_req = replace(req, completed_stages=completed_stages)
            completed_stages = self._personas.run_persona_stage(
                evaluator_req,
                stage_id="evaluator",
                persona="Evaluator",
                round_index=1,
                is_rebuttal=False,
                prior_context_only=True,
            )

            if self._abort_stage(req):
                return

            evaluator_result = req.results[-1]
            fatal_defects = extract_evaluator_fatal_defects(
                evaluator_result=evaluator_result,
                results=req.results,
            )
            retry_persona, retry_stage_id, retry_skip_reason = route_defect_to_retry_persona(
                fatal_defects
            )

            retry_attempted = False
            if retry_persona is not None and retry_stage_id is not None:
                retry_attempted = True
                active_stage = retry_stage_id
                retry_req = replace(req, completed_stages=completed_stages)

                def _mark_stage(stage_name: str) -> None:
                    nonlocal active_stage
                    active_stage = stage_name

                completed_stages, evaluator_result, cancelled = (
                    self._personas.execute_evaluator_retry(
                        retry_req,
                        retry_persona=retry_persona,
                        retry_stage_id=retry_stage_id,
                        fatal_defects=fatal_defects,
                        on_stage_change=_mark_stage,
                    )
                )
                active_stage = "evaluator"
                if cancelled:
                    return
                if retry_persona == "FinalReporter":
                    fill_final_report_slots(req.context, self._assemble_checkpoint(req, report_id))
            elif fatal_defects:
                evaluator_result.validation.pop.is_passed = False
                log_skipped_retry_defects(
                    self._log_service,
                    task_id=req.task_id,
                    fatal_defects=fatal_defects,
                    retry_skip_reason=retry_skip_reason,
                )

            if self._abort_stage(req):
                return

            # 只有 Evaluator 明确 is_passed=True 才算「已完成」；存在 Evaluator
            # 结果但没有显式结论（is_passed 为 None）或明确未通过，都降为 "partial"——
            # 缺结论不等于成功。
            # 注意：整条流程没有 Evaluator 结果（如 core_steps=["technical"] 无 judge
            # 步骤）不算「缺结论」，那类流程本就没有可等的判定，保持 "completed"。
            # 重试后取最后一个 Evaluator（重试结果追加到 results 末尾）
            evaluator_result_final = next(
                (r for r in reversed(req.results) if r.persona == "Evaluator"), None
            )
            final_status = "completed"
            if (
                evaluator_result_final is not None
                and evaluator_result_final.validation.pop.is_passed is not True
            ):
                final_status = "partial"

            complete_req = replace(req, completed_stages=completed_stages)
            self._personas.save_final_report_and_complete(
                complete_req,
                final_status=final_status,
                retry_attempted=retry_attempted,
                evaluator_result=evaluator_result,
            )
        except (RuntimeError, ValueError, OSError) as exc:
            timer.cancel()
            failure_req = replace(req, completed_stages=completed_stages)
            self._personas.save_partial_report_on_failure(
                failure_req,
                exc=exc,
                failed_stage=active_stage,
            )
            raise
