from __future__ import annotations

from typing import Any

from prophex_gateway.contracts.generated import (
    DegradationKind,
)
from prophex_gateway.models.prompting import (
    FINAL_REPORT_PERSONAS,
    PersonaExecutionResult,
    PersonaType,
    PriorPersonaSummary,
    PromptBuildResult,
)
from prophex_gateway.services.analysis.orchestrator_types import (
    PersonaStageRequest,
)
from prophex_gateway.services.analysis.persona_runner_service import PersonaResult
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.analysis.workflow_defects import reconcile_sentiment_validation
from prophex_gateway.services.analysis.workflow_stages import stage_index
from prophex_gateway.services.infra.log_service import LogService


def remember_degraded_stage(
    req: PersonaStageRequest,
    stage_id: str,
    *,
    kind: DegradationKind = "content",
    reason: str | None = None,
) -> None:
    if stage_id not in req.run.degraded_stages:
        req.run.degraded_stages.append(stage_id)
    req.run.stage_degradations[stage_id] = (kind, reason)


def clear_degraded_stage(req: PersonaStageRequest, stage_id: str) -> None:
    if stage_id in req.run.degraded_stages:
        req.run.degraded_stages.remove(stage_id)
    req.run.stage_degradations.pop(stage_id, None)


def handle_persona_stage_failure(
    req: PersonaStageRequest,
    *,
    stage_id: str,
    persona: str,
    round_index: int,
    is_rebuttal: bool,
    stage_idx: int,
    persona_result: PersonaResult,
    log_service: LogService | None,
    on_final_reporter_failure: Any,
    parse_retry: bool = False,
) -> int:
    fail_reason = (
        persona_result.degraded_reason or persona_result.error or "persona_execution_failed"
    )
    if (
        req.run.timeout_event.is_set()
        or req.task_service.should_cancel(req.task_id)
        or fail_reason in {"cancelled", "cancelled_before_start"}
    ):
        return req.completed_stages
    scene = ""
    if persona_result.error == "provider_parse_failure":
        usage = persona_result.token_usage or {}
        scene = (
            f" [parse scene] finish_reason={persona_result.finish_reason}"
            f" completion_tokens={usage.get('completion_tokens')}"
            f" raw_chars={len(persona_result.raw_output or '')}"
            f" parse_retry={parse_retry}"
        )
    if log_service:
        log_service.error(
            "gateway.orchestrator",
            f"Persona execution failed: stage={stage_id} reason={fail_reason}{scene}",
            task_id=req.task_id,
            persona=persona,
        )
    if persona in FINAL_REPORT_PERSONAS:
        if persona == "FinalReporter" and req.results:
            on_final_reporter_failure(
                req,
                exc=RuntimeError(f"{persona} stage failed: {fail_reason}"),
                failed_stage=stage_id,
            )
        raise RuntimeError(f"{persona} stage failed: {fail_reason}")
    remember_degraded_stage(req, stage_id, kind="content", reason=fail_reason)
    payload_extra: dict[str, Any] = {"parse_retry": True} if parse_retry else {}
    req.task_service.record_stage_event(
        req.task_id,
        stage_id,
        "stage_degraded",
        {
            "stage_id": stage_id,
            "persona": persona,
            "round": round_index,
            "is_rebuttal": is_rebuttal,
            "reason": fail_reason,
            "degraded": True,
            **payload_extra,
        },
        completed_stages=req.completed_stages + 1,
        total_stages=req.run.total_stages,
        current_index=stage_idx,
        current_label=stage_id,
    )
    return req.completed_stages + 1


def persist_and_record_persona_success(
    req: PersonaStageRequest,
    *,
    stage_id: str,
    persona: PersonaType,
    round_index: int,
    is_rebuttal: bool,
    prior_context_only: bool,
    replace_prior_summary: bool,
    persona_result: PersonaResult,
    prompt: PromptBuildResult,
    pop_validator_service: PopValidatorService,
    parse_retry: bool = False,
) -> int:
    context = req.context
    results = req.results
    run = req.run
    stage_specs = run.stage_specs
    total_stages = run.total_stages
    current_stage_index = stage_index(stage_specs, stage_id)
    assert persona_result.data is not None
    normalized_payload = pop_validator_service.anchor_payload_to_system_levels(
        persona_result.data,
        context.deterministic_analysis,
    )
    validation = pop_validator_service.validate(
        normalized_payload,
        deterministic_analysis=context.deterministic_analysis,
        raw_payload=persona_result.data,
    )
    if persona == "Sentiment":
        validation = reconcile_sentiment_validation(validation, prompt)

    result = PersonaExecutionResult(
        persona=persona,
        prompt=prompt,
        validation=validation,
        runtime_degraded_reason=persona_result.degraded_reason,
        raw_provider_output=persona_result.raw_output,
        normalized_payload=normalized_payload,
    )
    results.append(result)
    if not prior_context_only:
        summary_entry = PriorPersonaSummary(
            persona=validation.pop.persona,
            analysis=validation.pop.analysis,
            summary_short=validation.pop.summary_short,
            data_gaps=list(validation.pop.data_gaps),
            sentiment_states=validation.pop.sentiment_states,
            winner=validation.pop.winner,
            selected_plan=validation.pop.selected_plan,
            reasoning=validation.pop.reasoning,
            bull_fatal_flaw=validation.pop.bull_fatal_flaw,
            bear_fatal_flaw=validation.pop.bear_fatal_flaw,
            generated_at=validation.pop.generated_at,
            round=round_index,
            is_rebuttal=is_rebuttal,
        )
        if replace_prior_summary:
            replaced = False
            for idx, existing in enumerate(context.prior_persona_summaries):
                if existing.persona == summary_entry.persona:
                    context.prior_persona_summaries[idx] = summary_entry
                    replaced = True
            if not replaced:
                context.prior_persona_summaries.append(summary_entry)
        else:
            context.prior_persona_summaries.append(summary_entry)

    completed_stages = req.completed_stages + 1
    degraded_reason = persona_result.degraded_reason or validation.degraded_reason
    event_type = "stage_degraded" if degraded_reason else "stage_completed"
    if degraded_reason:
        remember_degraded_stage(req, stage_id, kind="content", reason=degraded_reason)
    else:
        clear_degraded_stage(req, stage_id)
    payload_extra: dict[str, Any] = {"parse_retry": True} if parse_retry else {}
    req.task_service.record_stage_event(
        req.task_id,
        stage_id,
        event_type,
        {
            "stage_id": stage_id,
            "persona": persona,
            "round": round_index,
            "is_rebuttal": is_rebuttal,
            "direction": validation.pop.analysis.direction,
            "confidence": validation.pop.analysis.confidence,
            "summary_short": validation.pop.summary_short,
            "reason": degraded_reason,
            "provider_elapsed_ms": persona_result.provider_elapsed_ms,
            "token_usage": persona_result.token_usage,
            "finish_reason": persona_result.finish_reason,
            "prompt_chars": len(prompt.full_prompt),
            **payload_extra,
        },
        completed_stages=completed_stages,
        total_stages=total_stages,
        current_index=current_stage_index,
        current_label=stage_id,
    )

    if persona == "Judge":
        req.task_service.record_stage_event(
            req.task_id,
            stage_id,
            "debate_round_completed",
            {"round": round_index, "status": "completed"},
            completed_stages=completed_stages,
            total_stages=total_stages,
            current_index=current_stage_index,
            current_label=stage_id,
        )
    return completed_stages
