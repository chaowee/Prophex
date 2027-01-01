from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Callable

from prophex_gateway.localization import output_language_context
from prophex_gateway.models.prompting import (
    FINAL_REPORT_PERSONAS,
    AnalysisExecutionContext,
    PersonaExecutionResult,
    PersonaType,
    PriorPersonaSummary,
    PromptBuildRequest,
    PromptBuildResult,
)
from prophex_gateway.models.tasks import TaskCreateRequest
from prophex_gateway.services.analysis.orchestrator_finalizer import AnalysisReportFinalizer
from prophex_gateway.services.analysis.orchestrator_persona_commit import (
    handle_persona_stage_failure,
    persist_and_record_persona_success,
)
from prophex_gateway.services.analysis.orchestrator_types import (
    PersonaStageRequest,
    is_task_service_shutting_down,
)
from prophex_gateway.services.analysis.persona_runner_service import (
    PersonaResult,
    PersonaRunnerService,
)
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.analysis.workflow_defects import (
    apply_round2_evaluator_fatal_defects,
    build_parse_retry_hint,
)
from prophex_gateway.services.analysis.workflow_stages import (
    PersonaPlanStep,
    fill_final_report_slots,
    filter_prior_summaries,
    note_prompt_size,
    record_stage_started,
    stage_index,
)
from prophex_gateway.services.evidence.payloads import build_shared_inputs
from prophex_gateway.services.infra.cancellable_pool import (
    CancellableWaitCancelled,
    wait_future_cancellable,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.settings.settings_service import SettingsService


class AnalysisPersonaExecutor:
    """Persona execution (including parallel waves), partial-report recovery and finalization."""

    _CRITICAL_PERSONAS = FINAL_REPORT_PERSONAS

    def __init__(
        self,
        *,
        prompt_builder_service: PromptBuilderService,
        persona_runner_service: PersonaRunnerService,
        pop_validator_service: PopValidatorService,
        log_service: LogService | None,
        finalizer: AnalysisReportFinalizer,
        get_global_timeout: Callable[[], int],
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._prompt_builder_service = prompt_builder_service
        self._persona_runner_service = persona_runner_service
        self._pop_validator_service = pop_validator_service
        self._log_service = log_service
        self._finalizer = finalizer
        self._get_global_timeout = get_global_timeout
        self._clock = clock
        self._settings_service: SettingsService | None = None

    def set_settings_service(self, settings_service: SettingsService) -> None:
        self._settings_service = settings_service

    @property
    def _global_timeout_seconds(self) -> int:
        return self._get_global_timeout()

    _RETRY_EXHAUSTED_DEFECT_TOKENS = ("unauthorized_reference", "evidence_untraceable")

    @classmethod
    def _is_retry_exhausted(cls, degraded_reason: str | None) -> bool:
        if not degraded_reason:
            return False
        lowered = degraded_reason.lower()
        return any(token in lowered for token in cls._RETRY_EXHAUSTED_DEFECT_TOKENS)

    def save_final_report_and_complete(
        self,
        req: PersonaStageRequest,
        *,
        final_status: str,
        retry_attempted: bool,
        evaluator_result: PersonaExecutionResult,
    ) -> None:
        if retry_attempted and self._is_retry_exhausted(
            evaluator_result.validation.degraded_reason
        ):
            if self._log_service:
                self._log_service.info("gateway.analysis", "quality_retry_exhausted")

        self._finalizer.complete(
            task_service=req.task_service,
            task_id=req.task_id,
            request=req.request,
            context=req.context,
            results=req.results,
            report_id=req.run.report_id,
            timer=req.run.timer,
            final_status=final_status,
            partial_reason="evaluator_not_passed" if final_status == "partial" else None,
            degraded_stages=list(req.run.degraded_stages),
            stage_degradations=dict(req.run.stage_degradations),
        )

    def save_partial_report_on_failure(
        self,
        req: PersonaStageRequest,
        *,
        exc: BaseException,
        failed_stage: str,
    ) -> None:
        run = req.run
        self._finalizer.save_partial_failure(
            task_service=req.task_service,
            task_id=req.task_id,
            request=req.request,
            context=req.context,
            results=req.results,
            report_id=run.report_id,
            partial_reason="stage_failed",
            failed_stage=failed_stage,
            degraded_stages=list(run.degraded_stages),
            stage_degradations=dict(run.stage_degradations),
        )
        if self._log_service:
            self._log_service.error(
                "gateway.orchestrator",
                "Analysis execution failed",
                task_id=req.task_id,
                error=str(exc),
            )
        req.task_service.record_stage_event(
            req.task_id,
            failed_stage,
            "stage_failed",
            {
                "stage_id": failed_stage,
                "error": str(exc),
            },
            completed_stages=req.completed_stages,
            total_stages=run.total_stages,
            current_index=stage_index(run.stage_specs, failed_stage),
            current_label=failed_stage,
        )

    def _abort_if_stopped(self, req: PersonaStageRequest) -> bool:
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

    def execute_evaluator_retry(
        self,
        req: PersonaStageRequest,
        *,
        retry_persona: PersonaType,
        retry_stage_id: str,
        fatal_defects: list[str],
        on_stage_change: Callable[[str], None] | None = None,
    ) -> tuple[int, PersonaExecutionResult, bool]:
        """重试目标 persona（如 FinalReporter）+ 刷新终稿槽位 + 重跑二轮 Evaluator。"""
        run = req.run
        report_id = run.report_id
        original_completed_stages = req.completed_stages
        is_final_reporter = retry_persona == "FinalReporter"
        if on_stage_change is not None:
            on_stage_change(retry_stage_id)
        retry_req = PersonaStageRequest(
            task_service=req.task_service,
            task_id=req.task_id,
            request=req.request,
            context=req.context,
            results=req.results,
            run=run,
            completed_stages=req.completed_stages,
        )
        completed_stages = self.run_persona_stage(
            retry_req,
            stage_id=retry_stage_id,
            persona=retry_persona,
            round_index=2,
            is_rebuttal=False,
            prior_context_only=is_final_reporter,
            replace_prior_summary=not is_final_reporter,
            correction_hints=fatal_defects,
        )
        if self._abort_if_stopped(req):
            return completed_stages, req.results[-1], True
        req.results[-1].retry_attempt = 1
        req.results[-1].correction_hints = fatal_defects

        refreshed = self._finalizer.assemble_from_context(
            req.request,
            req.task_id,
            req.results,
            req.context,
            "partial",
            report_id,
            degraded_stages=list(run.degraded_stages),
            stage_degradations=dict(run.stage_degradations),
        )
        fill_final_report_slots(req.context, refreshed)

        if on_stage_change is not None:
            on_stage_change("evaluator")
        evaluator_req = PersonaStageRequest(
            task_service=req.task_service,
            task_id=req.task_id,
            request=req.request,
            context=req.context,
            results=req.results,
            run=run,
            completed_stages=original_completed_stages,
        )
        self.run_persona_stage(
            evaluator_req,
            stage_id="evaluator",
            persona="Evaluator",
            round_index=2,
            is_rebuttal=False,
            prior_context_only=True,
        )
        completed_stages = original_completed_stages
        if self._abort_if_stopped(req):
            return completed_stages, req.results[-1], True
        evaluator_result = req.results[-1]
        apply_round2_evaluator_fatal_defects(
            evaluator_result=evaluator_result,
            results=req.results,
            degraded_stages=run.degraded_stages,
        )
        if "evaluator" in run.degraded_stages:
            run.stage_degradations["evaluator"] = (
                "content",
                evaluator_result.validation.degraded_reason,
            )

        new_degraded_reason = evaluator_result.validation.degraded_reason or ""
        if self._is_retry_exhausted(new_degraded_reason):
            if self._log_service:
                self._log_service.warning(
                    "gateway.orchestrator",
                    "Quality retry exhausted - fatal defects still present after 1 attempt",
                    task_id=req.task_id,
                )
        return completed_stages, evaluator_result, False

    def _ensure_shared_inputs(self, context: AnalysisExecutionContext) -> None:
        if getattr(context, "prompt_input_bundle", None) is not None:
            return
        context.prompt_input_bundle = build_shared_inputs(
            snapshot=context.snapshot,
            technical_facts=context.technical_facts,
            deterministic_analysis=context.deterministic_analysis,
            derivatives_context=context.derivatives_context,
            backgrounds=context.backgrounds,
            reference_snapshots=context.reference_snapshots,
            reference_technical_facts=context.reference_technical_facts,
            output_language=context.output_language,
            recognized_structures=context.recognized_structures,
        )

    def run_persona_wave(
        self,
        req: PersonaStageRequest,
        wave: list[PersonaPlanStep],
    ) -> int:
        """执行一波无相互依赖的 persona：单角色直跑，双角色并发推理并在主线程按固定顺序落账。"""
        if len(wave) == 1:
            stage_id, persona, round_index, is_rebuttal = wave[0]
            return self.run_persona_stage(
                req,
                stage_id=stage_id,
                persona=persona,
                round_index=round_index,
                is_rebuttal=is_rebuttal,
            )

        self._ensure_shared_inputs(req.context)
        run = req.run
        for wave_idx, (stage_id, _persona, _round, _rebuttal) in enumerate(wave):
            record_stage_started(
                req.task_service,
                req.task_id,
                stage_id,
                stage_index(run.stage_specs, stage_id),
                run.total_stages,
                concurrent=wave_idx > 0,
            )

        results_snapshot = list(req.results)
        summaries_snapshot = list(req.context.prior_persona_summaries)

        def _worker(
            step: PersonaPlanStep,
        ) -> tuple[PromptBuildResult, PersonaResult, bool]:
            stage_id, persona, round_index, is_rebuttal = step
            with output_language_context(req.request.output_language):
                return self._infer_persona_stage(
                    req,
                    stage_id=stage_id,
                    persona=persona,
                    round_index=round_index,
                    is_rebuttal=is_rebuttal,
                    correction_hints=None,
                    results_snapshot=results_snapshot,
                    summaries_snapshot=summaries_snapshot,
                )

        def _should_cancel() -> bool:
            return (
                req.task_service.should_cancel(req.task_id)
                or run.timeout_event.is_set()
                or is_task_service_shutting_down(req.task_service)
            )

        pool = ThreadPoolExecutor(max_workers=len(wave))
        aborted = False
        try:
            futures = [pool.submit(_worker, step) for step in wave]
            outcomes = []
            for future in futures:
                try:
                    outcomes.append(
                        wait_future_cancellable(
                            future, cancel_check=_should_cancel, clock=self._clock
                        )
                    )
                except CancellableWaitCancelled:
                    aborted = True
                    return req.completed_stages
        except BaseException:
            aborted = True
            raise
        finally:
            pool.shutdown(wait=not aborted, cancel_futures=aborted)

        completed_stages = req.completed_stages
        for step, (effective_prompt, persona_result, parse_retried) in zip(
            wave, outcomes, strict=True
        ):
            stage_id, persona, round_index, is_rebuttal = step
            step_req = replace(req, completed_stages=completed_stages)
            completed_stages = self._commit_persona_stage(
                step_req,
                stage_id=stage_id,
                persona=persona,
                round_index=round_index,
                is_rebuttal=is_rebuttal,
                prior_context_only=False,
                replace_prior_summary=False,
                effective_prompt=effective_prompt,
                persona_result=persona_result,
                parse_retried=parse_retried,
            )
        return completed_stages

    def run_persona_stage(
        self,
        req: PersonaStageRequest,
        *,
        stage_id: str,
        persona: PersonaType,
        round_index: int,
        is_rebuttal: bool,
        prior_context_only: bool = False,
        replace_prior_summary: bool = False,
        correction_hints: list[str] | None = None,
    ) -> int:
        run = req.run
        current_stage_index = stage_index(run.stage_specs, stage_id)
        record_stage_started(
            req.task_service, req.task_id, stage_id, current_stage_index, run.total_stages
        )
        self._ensure_shared_inputs(req.context)
        effective_prompt, persona_result, parse_retried = self._infer_persona_stage(
            req,
            stage_id=stage_id,
            persona=persona,
            round_index=round_index,
            is_rebuttal=is_rebuttal,
            correction_hints=correction_hints,
            results_snapshot=req.results,
            summaries_snapshot=req.context.prior_persona_summaries,
        )
        return self._commit_persona_stage(
            req,
            stage_id=stage_id,
            persona=persona,
            round_index=round_index,
            is_rebuttal=is_rebuttal,
            prior_context_only=prior_context_only,
            replace_prior_summary=replace_prior_summary,
            effective_prompt=effective_prompt,
            persona_result=persona_result,
            parse_retried=parse_retried,
        )

    def _infer_persona_stage(
        self,
        req: PersonaStageRequest,
        *,
        stage_id: str,
        persona: PersonaType,
        round_index: int,
        is_rebuttal: bool,
        correction_hints: list[str] | None,
        results_snapshot: list[PersonaExecutionResult],
        summaries_snapshot: list[PriorPersonaSummary],
    ) -> tuple[PromptBuildResult, PersonaResult, bool]:
        run = req.run
        execution_started_at = run.started_at
        prompt = self._build_persona_prompt(
            request=req.request,
            context=req.context,
            results=results_snapshot,
            persona=persona,
            stage_id=stage_id,
            round_index=round_index,
            is_rebuttal=is_rebuttal,
            correction_hints=correction_hints,
            prior_summaries_override=summaries_snapshot,
        )
        note_prompt_size(self._log_service, stage_id=stage_id, persona=persona, prompt=prompt)

        def should_abort() -> bool:
            return (
                req.task_service.should_cancel(req.task_id)
                or is_task_service_shutting_down(req.task_service)
                or run.timeout_event.is_set()
            )

        remaining = max(
            float(self._global_timeout_seconds) - (self._clock.monotonic() - execution_started_at),
            1.0,
        )
        persona_result = self._persona_runner_service.run_persona(
            prompt,
            cancel_check=should_abort,
            timeout_seconds=remaining,
        )
        effective_prompt = prompt
        parse_retried = False
        if (
            not persona_result.success
            and persona_result.error == "provider_parse_failure"
            and not should_abort()
        ):
            if self._log_service:
                self._log_service.warning(
                    "gateway.orchestrator",
                    "Persona output failed parse; retrying once with a correction hint",
                    task_id=req.task_id,
                    persona=persona,
                )
            retry_prompt = self._build_persona_prompt(
                request=req.request,
                context=req.context,
                results=results_snapshot,
                persona=persona,
                stage_id=stage_id,
                round_index=round_index,
                is_rebuttal=is_rebuttal,
                correction_hints=[
                    build_parse_retry_hint(
                        persona_result.degraded_reason,
                        persona_result.finish_reason,
                        req.context.output_language,
                    )
                ],
                prior_summaries_override=summaries_snapshot,
            )
            remaining = max(
                float(self._global_timeout_seconds)
                - (self._clock.monotonic() - execution_started_at),
                1.0,
            )
            persona_result = self._persona_runner_service.run_persona(
                retry_prompt,
                cancel_check=should_abort,
                timeout_seconds=remaining,
            )
            effective_prompt = retry_prompt
            parse_retried = True
        return effective_prompt, persona_result, parse_retried

    def _commit_persona_stage(
        self,
        req: PersonaStageRequest,
        *,
        stage_id: str,
        persona: PersonaType,
        round_index: int,
        is_rebuttal: bool,
        prior_context_only: bool,
        replace_prior_summary: bool,
        effective_prompt: PromptBuildResult,
        persona_result: PersonaResult,
        parse_retried: bool,
    ) -> int:
        if is_task_service_shutting_down(req.task_service):
            return req.completed_stages
        current_stage_index = stage_index(req.run.stage_specs, stage_id)
        if not persona_result.success or persona_result.data is None:
            return handle_persona_stage_failure(
                req,
                stage_id=stage_id,
                persona=persona,
                round_index=round_index,
                is_rebuttal=is_rebuttal,
                stage_idx=current_stage_index,
                persona_result=persona_result,
                log_service=self._log_service,
                on_final_reporter_failure=self.save_partial_report_on_failure,
                parse_retry=parse_retried,
            )
        return persist_and_record_persona_success(
            req,
            stage_id=stage_id,
            persona=persona,
            round_index=round_index,
            is_rebuttal=is_rebuttal,
            prior_context_only=prior_context_only,
            replace_prior_summary=replace_prior_summary,
            persona_result=persona_result,
            prompt=effective_prompt,
            pop_validator_service=self._pop_validator_service,
            parse_retry=parse_retried,
        )

    def _build_persona_prompt(
        self,
        *,
        request: TaskCreateRequest,
        context: AnalysisExecutionContext,
        results: list[PersonaExecutionResult],
        persona: PersonaType,
        stage_id: str,
        round_index: int,
        is_rebuttal: bool,
        correction_hints: list[str] | None,
        prior_summaries_override: list[PriorPersonaSummary] | None = None,
    ) -> PromptBuildResult:
        source_summaries = (
            prior_summaries_override
            if prior_summaries_override is not None
            else context.prior_persona_summaries
        )
        filtered_summaries = filter_prior_summaries(persona, source_summaries)

        cross_alerts: list[str] | None = None
        if persona == "FinalReporter" and len(results) >= 2:
            cross_alerts = self._pop_validator_service.check_cross_persona_consistency(
                results, context.output_language
            )
            cross_alerts = cross_alerts if cross_alerts else None

        shared_inputs = getattr(context, "prompt_input_bundle", None)
        if shared_inputs is None:
            shared_inputs = build_shared_inputs(
                snapshot=context.snapshot,
                technical_facts=context.technical_facts,
                deterministic_analysis=context.deterministic_analysis,
                derivatives_context=context.derivatives_context,
                backgrounds=context.backgrounds,
                reference_snapshots=context.reference_snapshots,
                reference_technical_facts=context.reference_technical_facts,
                output_language=context.output_language,
                recognized_structures=context.recognized_structures,
            )
            context.prompt_input_bundle = shared_inputs

        prompt = self._prompt_builder_service.build(
            PromptBuildRequest(
                persona=persona,
                output_language=context.output_language,
                task=request,
                snapshot=context.snapshot,
                technical_facts=context.technical_facts,
                deterministic_analysis=context.deterministic_analysis,
                derivatives_context=context.derivatives_context,
                reference_snapshots=context.reference_snapshots,
                reference_technical_facts=context.reference_technical_facts,
                chart_content=context.chart_content,
                fibonacci_readouts=context.fibonacci_readouts,
                geometry_readouts=context.geometry_readouts,
                backgrounds=context.backgrounds,
                recognized_structures=context.recognized_structures,
                shared_inputs=shared_inputs,
                post_judge_ruling=context.post_judge_ruling,
                strategic_anchor=context.strategic_anchor,
                prior_persona_summaries=filtered_summaries,
                reference_card=context.reference_card,
                final_report_summary=context.final_report_summary,
                final_report_digest=context.final_report_digest,
                final_report_structured_levels=context.final_report_structured_levels,
                final_position_result=context.final_position_result,
                market_regime_summary=context.market_regime_summary,
                cross_persona_alerts=cross_alerts,
                trading_style_template=self._resolve_trading_style(context.output_language),
                risk_per_trade=context.risk_per_trade,
                user_instruction=self._resolve_user_instruction(persona, context.output_language),
            )
        )
        prompt.metadata.update(
            {"stage_id": stage_id, "round": round_index, "is_rebuttal": is_rebuttal}
        )
        if correction_hints:
            prompt.metadata["correction_hints"] = correction_hints
        return prompt

    def _resolve_trading_style(self, language: str) -> str | None:
        if self._settings_service is None:
            return None
        return self._settings_service.trading_style_template(language).default_template

    def default_risk_per_trade(self) -> str | None:
        if self._settings_service is None:
            return None
        return self._settings_service.trading_profile().risk_per_trade_percent

    def _resolve_user_instruction(self, persona: PersonaType, language: str) -> str | None:
        if self._settings_service is None:
            return None
        role = self._settings_service.prompt_role(persona.lower(), language)
        return role.default_template if role is not None else None
