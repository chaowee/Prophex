from __future__ import annotations

from typing import Any

from prophex_gateway.models.prompting import (
    _VISIBLE_PRIOR_PERSONAS,
    AnalysisExecutionContext,
    MarketBackgroundBlock,
    PersonaType,
    PriorPersonaSummary,
    PromptBuildResult,
)
from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.models.tasks import (
    TaskCreateRequest,
    WorkflowConfig,
)
from prophex_gateway.models.technical import MarketAnalysisSnapshot
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import TaskServiceProtocol
from prophex_gateway.services.prompt_builder.canvas_context import level_payloads
from prophex_gateway.services.prompt_builder.prompt_size import (
    PROMPT_SIZE_BUDGET_CHARS,
    exceeds_budget,
    largest_layers,
)
from prophex_gateway.services.technical.objective_facts_service import ObjectiveFactsService


def build_stage_specs(
    request: TaskCreateRequest,
    workflow_plan: list[tuple[str, PersonaType, int, bool]],
) -> list[str]:
    stages = ["data_gathering", "technical_facts"]
    stages.extend(stage_id for stage_id, _persona, _round, _is_rebuttal in workflow_plan)
    if request.workflow.includes_position:
        stages.append("position")
    stages.extend(["final_report", "evaluator"])
    return stages


def build_objective_backgrounds(
    request: TaskCreateRequest,
    snapshot: MarketAnalysisSnapshot,
    reference_snapshots: list[MarketAnalysisSnapshot],
    objective_facts: ObjectiveFactsService,
) -> list[MarketBackgroundBlock]:
    """主周期 + 参考周期的客观背景。

    同一周期只出现一次；`roles` 说明它是主背景还是参考背景。分析快照全部来自
    `build_snapshot` 的 live 闸门，所以这里固定 `data_source="live"`；`as_of` 是各档末根
    已收盘 K 的时间。
    """
    snapshots: dict[str, MarketAnalysisSnapshot] = {snapshot.timeframe: snapshot}
    for reference in reference_snapshots:
        snapshots.setdefault(reference.timeframe, reference)

    backgrounds: list[MarketBackgroundBlock] = []
    for timeframe in dict.fromkeys([request.timeframe, *request.reference_timeframes]):
        window = snapshots.get(timeframe)
        if window is None:
            continue
        facts = objective_facts.for_snapshot(window, data_source="live")
        roles: list[str] = []
        if timeframe == request.timeframe:
            roles.append("analysis_main")
        if timeframe in request.reference_timeframes:
            roles.append("analysis_reference")
        backgrounds.append(
            MarketBackgroundBlock(
                timeframe=timeframe,
                roles=roles,
                as_of=facts.as_of,
                data_source=facts.data_source,
                levels=level_payloads(facts.levels),
                candle_signals=list(facts.candle_signals),
            )
        )
    return backgrounds


PersonaPlanStep = tuple[str, PersonaType, int, bool]


def build_persona_plan(workflow: WorkflowConfig) -> list[PersonaPlanStep]:
    plan: list[PersonaPlanStep] = []
    if "technical" in workflow.core_steps:
        plan.append(("technical", "Technical", 1, False))
    if "sentiment" in workflow.core_steps:
        plan.append(("sentiment", "Sentiment", 1, False))
    if "debate" in workflow.core_steps:
        rounds = workflow.debate_rounds
        assert 1 <= rounds <= 3
        for r in range(1, rounds + 1):
            if r == 1:
                plan.append((f"long_round_{r}", "Long", r, False))
                plan.append((f"short_round_{r}", "Short", r, False))
            else:
                plan.append((f"long_rebuttal_round_{r}", "Long", r, True))
                plan.append((f"short_rebuttal_round_{r}", "Short", r, True))
            if "judge" in workflow.core_steps:
                plan.append((f"judge_round_{r}", "Judge", r, False))
    return plan


def group_persona_waves(plan: list[PersonaPlanStep]) -> list[list[PersonaPlanStep]]:
    """将无依赖的同轮阶段（Technical ∥ Sentiment、各轮双盲 Long ∥ Short）组合成并发执行波。"""
    waves: list[list[PersonaPlanStep]] = []
    index = 0
    while index < len(plan):
        current = plan[index]
        if index + 1 < len(plan):
            nxt = plan[index + 1]
            pair = (current[1], nxt[1])
            if (pair == ("Technical", "Sentiment") and current[2] == 1 and nxt[2] == 1) or (
                pair == ("Long", "Short") and current[2] == nxt[2] and current[3] == nxt[3]
            ):
                waves.append([current, nxt])
                index += 2
                continue
        waves.append([current])
        index += 1
    return waves


def filter_prior_summaries(
    current_persona: str,
    prior_summaries: list[PriorPersonaSummary],
) -> list[PriorPersonaSummary]:
    if not prior_summaries:
        return []

    if current_persona == "Evaluator":
        return list(prior_summaries)

    allowed = _VISIBLE_PRIOR_PERSONAS.get(current_persona, frozenset())
    if not allowed:
        return []
    return [s for s in prior_summaries if s.persona in allowed]


def fill_final_report_slots(context: AnalysisExecutionContext, report: AnalysisReport) -> None:
    """将已装配报告的终稿槽位写入执行上下文，供 Evaluator 审计。"""
    context.final_report_summary = report.summary
    context.final_report_digest = report.digest
    context.final_report_structured_levels = report.structured_levels
    context.final_position_result = report.position_result


def stage_index(stage_specs: list[str], stage_id: str) -> int:
    try:
        return stage_specs.index(stage_id) + 1
    except ValueError:
        return 0


def record_stage_started(
    task_service: TaskServiceProtocol,
    task_id: str,
    stage_id: str,
    current_index: int,
    total_stages: int,
    current_note: str | None = None,
    *,
    concurrent: bool = False,
) -> None:
    task_service.record_stage_event(
        task_id,
        stage_id,
        "stage_started",
        {"stage_id": stage_id},
        total_stages=total_stages,
        current_index=current_index,
        current_label=stage_id,
        current_note=current_note,
        concurrent=concurrent,
    )


def record_stage_completed(
    task_service: TaskServiceProtocol,
    task_id: str,
    stage_id: str,
    completed_stages: int,
    total_stages: int,
    payload: dict[str, Any],
    current_note: str | None = None,
) -> None:
    task_service.record_stage_event(
        task_id,
        stage_id,
        "stage_completed",
        {"stage_id": stage_id, **payload},
        completed_stages=completed_stages,
        total_stages=total_stages,
        current_index=completed_stages,
        current_label=stage_id,
        current_note=current_note,
    )


def note_prompt_size(
    log_service: LogService | None,
    *,
    stage_id: str,
    persona: str,
    prompt: PromptBuildResult,
) -> None:
    """超预算就在日志里点名最大的几层。"""
    if log_service is None or not exceeds_budget(prompt.full_prompt):
        return
    biggest = "、".join(f"{name} {size}" for name, size in largest_layers(prompt.full_prompt))
    log_service.warning(
        "gateway.orchestrator",
        f"stage={stage_id} 提示词超过体积预算：{len(prompt.full_prompt)} 字符 "
        f"> {PROMPT_SIZE_BUDGET_CHARS}；最大几层：{biggest}。",
        persona=persona,
    )
