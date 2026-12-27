"""Judge 裁决与执行方案三态同步。

方案菜单由确定性层生成，Judge 从 `execution_plans.candidates` 中裁定激活 `plan_id` 或置空否决：
- 当 Judge 选中合法 `plan_id` 且胜出方向非中性时，更新对应方向槽位、`selected_direction`、`selected_plan` 与 `plan_map`，
  按是否待触发将 `ruling_state` 定为 `actionable_selected` 或 `resting_watch`；
- 当 Judge 明确裁定 `winner == "neutral"` 或 `selected_plan is None` 时，强制清空激活方案（`selected_direction = "neutral"`、
  `selected_plan = None`、`plan_map = None`），绝不保留跑前默认槽位；同时从候选池挑选最优右侧挂单预案填入
  `resting_plan_id` / `resting_plan_map`（`ruling_state = "resting_watch"`，无合格预案则为 `"standby"`），
  并将 `structured_levels` 回退至中立的窗口支撑/阻力观察带。
"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.models.prompting import (
    AnalysisExecutionContext,
    PersonaExecutionResult,
    PersonaPop,
    PostJudgeRulingBlock,
)
from prophex_gateway.models.reports import ExecutionPlan, ExecutionPlans
from prophex_gateway.services.deterministic.constants import (
    GRADE_RANK,
    RETEST_RUNAWAY_ATR,
    RETEST_RUNAWAY_PCT,
)
from prophex_gateway.services.deterministic.plan_levels import (
    selected_execution_plan,
    structured_levels,
    structured_levels_for_plan,
)
from prophex_gateway.services.deterministic.plan_map import build_plan_map, plan_map_ladder
from prophex_gateway.services.deterministic.plan_quality import STOP_DISTANCE_ATR_BAND
from prophex_gateway.services.deterministic.plan_target import with_execution_target
from prophex_gateway.services.deterministic.plans import (
    plan_atr,
    plan_awaits_trigger,
    plan_stop_level,
    plan_structure_penalty_for,
    plan_target_price,
)
from prophex_gateway.services.deterministic.values import to_float


def _last_judge_pop(results: Sequence[PersonaExecutionResult]) -> PersonaPop | None:
    for result in reversed(results):
        pop = result.validation.pop
        if pop.persona == "Judge":
            return pop
    return None


def judge_plan_selection(results: Sequence[PersonaExecutionResult]) -> str | None:
    """最后一轮 Judge 的 `selected_plan`；无 Judge、置空或裁定中性时返回 `None`。"""
    pop = _last_judge_pop(results)
    if pop is None or getattr(pop, "winner", None) == "neutral":
        return None
    return pop.selected_plan


def _has_complete_levels(plan: ExecutionPlan) -> bool:
    return bool(
        (plan.entry_zone or plan.entry_price_hint)
        and plan_stop_level(plan)
        and plan.targets
        and plan.trigger_state not in {"failed", "missed"}
    )


def apply_plan_selection(
    context: AnalysisExecutionContext,
    plan_id: str | None,
) -> bool:
    """把选中候选写进上下文，并按它重算目标地图、三态裁决与结构化价位；非法 id 时保持原状。"""
    if not plan_id:
        return False
    plans = context.deterministic_analysis.execution_plans
    candidate = next((item for item in plans.candidates if item.plan_id == plan_id), None)
    if candidate is None or not _has_complete_levels(candidate):
        return False
    selected = candidate.model_copy(deep=True)
    ladder = plan_map_ladder(
        snapshot=context.snapshot,
        technical_facts=context.technical_facts,
        reference_snapshots=context.reference_snapshots,
        objective_snapshot=context.objective_snapshot,
        recognized_structures=getattr(context, "recognized_structures", ()),
    )
    plan_map = build_plan_map(
        plan=selected,
        technical_facts=context.technical_facts,
        ladder=ladder,
        objective_timeframe=context.task.objective_timeframe,
        objective_technical_facts=context.objective_technical_facts,
    )
    plans.plan_map = plan_map
    plans.resting_plan_id = None
    plans.resting_plan = None
    plans.resting_plan_map = None
    tp1 = plan_map.target_for("tp1")
    if tp1 is not None:
        selected = with_execution_target(
            selected,
            tp1.price,
            technical_facts=context.technical_facts,
            technical_assessment=context.deterministic_analysis.technical_assessment,
            sentiment_assessment=context.deterministic_analysis.sentiment_assessment,
            current_price=(
                to_float(context.snapshot.live_price) if context.snapshot.live_price else None
            ),
            forming_bar=context.snapshot.forming_bar_candle,
            output_language=context.output_language,
        )
    if selected.direction == "long":
        plans.long_plan = selected
        plans.short_plan = _counter_plan(plans, plans.short_plan)
    else:
        plans.short_plan = selected
        plans.long_plan = _counter_plan(plans, plans.long_plan)
    plans.selected_direction = selected.direction
    plans.selected_plan = plan_id
    plans.ruling_state = (
        "resting_watch"
        if plan_awaits_trigger(selected) or selected.status != "actionable"
        else "actionable_selected"
    )
    context.deterministic_analysis.structured_levels = structured_levels_for_plan(
        context.technical_facts, selected
    )
    _append_penalty_reasons(context, selected)
    return True


def apply_judge_neutral_ruling(context: AnalysisExecutionContext) -> None:
    """终审明确置空或判中性：清除跑前默认激活方案，挂载最优右侧挂单观察预案并按 TP1 重算口径。"""
    plans = context.deterministic_analysis.execution_plans
    plans.long_plan = _counter_plan(plans, plans.long_plan)
    plans.short_plan = _counter_plan(plans, plans.short_plan)
    plans.selected_direction = "neutral"
    plans.selected_plan = None
    plans.plan_map = None

    live_price = to_float(context.snapshot.live_price) if context.snapshot.live_price else None
    ref_price = live_price or to_float(context.technical_facts.price)
    atr = plan_atr(context.technical_facts)
    resting = _best_resting_candidate(
        plans,
        trend_bias=context.deterministic_analysis.technical_assessment.trend_bias,
        reference_price=ref_price,
        atr=atr,
    )
    if resting is not None and resting.plan_id:
        resting_copy = resting.model_copy(deep=True)
        ladder = plan_map_ladder(
            snapshot=context.snapshot,
            technical_facts=context.technical_facts,
            reference_snapshots=context.reference_snapshots,
            objective_snapshot=context.objective_snapshot,
            recognized_structures=getattr(context, "recognized_structures", ()),
        )
        resting_map = build_plan_map(
            plan=resting_copy,
            technical_facts=context.technical_facts,
            ladder=ladder,
            objective_timeframe=context.task.objective_timeframe,
            objective_technical_facts=context.objective_technical_facts,
        )
        tp1 = resting_map.target_for("tp1")
        if tp1 is not None:
            resting_copy = with_execution_target(
                resting_copy,
                tp1.price,
                technical_facts=context.technical_facts,
                technical_assessment=context.deterministic_analysis.technical_assessment,
                sentiment_assessment=context.deterministic_analysis.sentiment_assessment,
                current_price=live_price,
                forming_bar=context.snapshot.forming_bar_candle,
                output_language=context.output_language,
            )
        plans.resting_plan_id = resting.plan_id
        plans.resting_plan = resting_copy
        plans.resting_plan_map = resting_map
        plans.ruling_state = "resting_watch"
    else:
        plans.resting_plan_id = None
        plans.resting_plan = None
        plans.resting_plan_map = None
        plans.ruling_state = "standby"

    context.deterministic_analysis.structured_levels = structured_levels(
        context.technical_facts,
        plans,
        trend_bias=context.deterministic_analysis.technical_assessment.trend_bias,
        output_language=context.output_language,
    )


def sync_judge_plan_selection(
    context: AnalysisExecutionContext,
    results: Sequence[PersonaExecutionResult],
) -> None:
    """将最后一轮 Judge 裁决同步至上下文，并产出独立尾缀块 `post_judge_ruling` 保持共享前缀不变。"""
    judge_pop = _last_judge_pop(results)
    if judge_pop is None:
        return
    prior_contradictions = list(context.deterministic_analysis.technical_assessment.contradictions)
    selected_id = judge_plan_selection(results)
    if selected_id is None or not apply_plan_selection(context, selected_id):
        apply_judge_neutral_ruling(context)
    plans = context.deterministic_analysis.execution_plans
    added_contradictions = [
        item
        for item in context.deterministic_analysis.technical_assessment.contradictions
        if item not in prior_contradictions
    ]
    context.post_judge_ruling = PostJudgeRulingBlock(
        ruling_state=plans.ruling_state,
        selected_direction=plans.selected_direction,
        selected_plan=plans.selected_plan,
        long_plan=plans.long_plan.model_copy(deep=True) if plans.long_plan is not None else None,
        short_plan=plans.short_plan.model_copy(deep=True) if plans.short_plan is not None else None,
        plan_map=plans.plan_map.model_copy(deep=True) if plans.plan_map is not None else None,
        resting_plan_id=plans.resting_plan_id,
        resting_plan=plans.resting_plan.model_copy(deep=True)
        if plans.resting_plan is not None
        else None,
        resting_plan_map=plans.resting_plan_map.model_copy(deep=True)
        if plans.resting_plan_map is not None
        else None,
        structured_levels=context.deterministic_analysis.structured_levels.model_copy(deep=True),
        ruling_contradictions=added_contradictions,
    )


def selected_plan_waits_for_trigger(plans: ExecutionPlans) -> bool:
    """选中的条件单尚未确认成交，或终审裁定中性置空时，仓位阶段不产出立即建仓换算。"""
    if plans.selected_direction == "neutral" and not plans.selected_plan:
        return True
    selected = selected_execution_plan(plans)
    if selected is None:
        return False
    return plan_awaits_trigger(selected)


def _is_stale_or_invalid_at_price(
    plan: ExecutionPlan,
    *,
    reference_price: float | None,
    atr: float | None,
) -> bool:
    """过滤现价已破止损、已越目标、追单跑飞、或暂定止损畸宽的过期/不合格候选。"""
    if reference_price is None or reference_price <= 0:
        return False
    stop = to_float(plan_stop_level(plan) or "")
    if stop is not None:
        if plan.direction == "long" and reference_price <= stop:
            return True
        if plan.direction == "short" and reference_price >= stop:
            return True
    target = plan_target_price(plan)
    if target is not None:
        if plan.direction == "long" and reference_price >= target:
            return True
        if plan.direction == "short" and reference_price <= target:
            return True
    entry = to_float(plan.entry_price_hint or "")
    if plan.trigger_state == "triggered" and entry is not None:
        chase_limit = max((atr or 0.0) * 0.5, entry * 0.015)
        if plan.direction == "long" and reference_price - entry > chase_limit:
            return True
        if plan.direction == "short" and entry - reference_price > chase_limit:
            return True
    if plan.trigger_state == "awaiting_retest" and entry is not None:
        runaway_limit = max((atr or 0.0) * RETEST_RUNAWAY_ATR, entry * RETEST_RUNAWAY_PCT)
        if plan.direction == "long" and reference_price - entry > runaway_limit:
            return True
        if plan.direction == "short" and entry - reference_price > runaway_limit:
            return True
    if plan_awaits_trigger(plan) and entry is not None and stop is not None and atr and atr > 0:
        if abs(entry - stop) / atr > STOP_DISTANCE_ATR_BAND[1]:
            return True
    return False


def _distance_bucket(plan: ExecutionPlan, reference_price: float | None) -> int:
    """同方向挂单预案优先选近端可触达观察带（<=15%），远古高悬区间退居次席。"""
    if reference_price is None or reference_price <= 0:
        return 0
    entry = to_float(plan.entry_price_hint or "")
    if entry is None or entry <= 0:
        return 1
    rel_dist = abs(entry - reference_price) / reference_price
    return 0 if rel_dist <= 0.15 else 1


def _best_resting_candidate(
    plans: ExecutionPlans,
    *,
    trend_bias: str | None = None,
    reference_price: float | None = None,
    atr: float | None = None,
) -> ExecutionPlan | None:
    raw_eligible = [
        item for item in plans.candidates if _has_complete_levels(item) and item.plan_id
    ]
    if not raw_eligible:
        return None
    fresh = [
        item
        for item in raw_eligible
        if not _is_stale_or_invalid_at_price(item, reference_price=reference_price, atr=atr)
    ]
    if not fresh:
        return None
    eligible = fresh
    aligned_side = (
        "long" if trend_bias == "bullish" else "short" if trend_bias == "bearish" else None
    )
    return sorted(
        eligible,
        key=lambda item: (
            0 if aligned_side is None or item.direction == aligned_side else 1,
            0 if (not plan_awaits_trigger(item) and item.status == "actionable") else 1,
            0 if item.current_pricing_state != "intrabar_stop_breached" else 1,
            _distance_bucket(item, reference_price),
            GRADE_RANK.get(item.grade, 99),
            -min(to_float(item.rr or "") or 0.0, 8.0),
        ),
    )[0]


def _counter_plan(
    plans: ExecutionPlans,
    plan: ExecutionPlan | None,
) -> ExecutionPlan | None:
    """将非激活槽位还原为候选菜单里的原始方案，清除不属于当前执行的 `selected_target`。"""
    if plan is None:
        return None
    original = next((item for item in plans.candidates if item.plan_id == plan.plan_id), None)
    if original is not None:
        return original.model_copy(deep=True)
    if plan.selected_target is None:
        return plan
    return plan.model_copy(update={"selected_target": None})


def _append_penalty_reasons(context: AnalysisExecutionContext, plan: ExecutionPlan) -> None:
    """把选中方案的结构扣分理由补进所有角色共享的 `contradictions` 通道（去重）。"""
    contradictions = context.deterministic_analysis.technical_assessment.contradictions
    for reason in plan_structure_penalty_for(
        plan=plan,
        technical_facts=context.technical_facts,
        output_language=context.output_language,
    ).reasons:
        if reason not in contradictions:
            contradictions.append(reason)
