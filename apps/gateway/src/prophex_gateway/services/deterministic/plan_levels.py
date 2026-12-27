from __future__ import annotations

from prophex_gateway.contracts.generated import (
    INVALIDATION_LEVEL_PLAN_BASIS,
    OBSERVATION_ZONE_PLAN_BASIS,
)
from prophex_gateway.localization import localize
from prophex_gateway.models.reports import ExecutionPlan, ExecutionPlans, StructuredLevels
from prophex_gateway.models.technical import TechnicalFacts
from prophex_gateway.services.deterministic.constants import GRADE_RANK
from prophex_gateway.services.deterministic.plans import (
    plan_awaits_trigger,
    plan_stop_level,
)
from prophex_gateway.services.deterministic.values import to_float


def structured_levels(
    technical_facts: TechnicalFacts,
    execution_plans: ExecutionPlans | None = None,
    *,
    trend_bias: str = "neutral",
    output_language: str = "zh-CN",
) -> StructuredLevels:
    selected_plan = selected_execution_plan(execution_plans)
    if selected_plan is not None:
        return structured_levels_for_plan(
            technical_facts, selected_plan, output_language=output_language
        )
    structure = technical_facts.structure_context
    # 无方案时的兜底**按方向取**：恒取 `support.lower` 当失效位、`resistance.lower`
    # 当目标——对多头对、对空头完全反（空头的失效在上方、目标在下方）。同一份提示词里
    # 技术评估那一段按方向取，"关键价位"这一格必须与它同向——各取各的会给出两个相反的失效位。
    target_level: str | None
    target_basis: str | None
    branch = "bearish" if trend_bias == "bearish" else "support"
    if trend_bias == "bearish":
        observation_zone = f"{structure.resistance_zone.lower} - {structure.resistance_zone.upper}"
        invalidation_level = structure.resistance_zone.upper
        target_level = structure.support_zone.upper
    else:
        observation_zone = f"{structure.support_zone.lower} - {structure.support_zone.upper}"
        invalidation_level = structure.support_zone.lower
        target_level = structure.resistance_zone.lower
    observation_basis = localize(
        f"deterministic.levels.{branch}.observation_basis", output_language
    )
    observation_role = localize(f"deterministic.levels.{branch}.observation_role", output_language)
    invalidation_basis = localize(
        f"deterministic.levels.{branch}.invalidation_basis", output_language
    )
    invalidation_role = localize(
        f"deterministic.levels.{branch}.invalidation_role", output_language
    )
    target_basis = localize(f"deterministic.levels.{branch}.target_basis", output_language)
    close_price = to_float(technical_facts.price)
    target_val = to_float(target_level or "")
    if close_price is not None and target_val is not None:
        crossed_target = (
            close_price <= target_val if trend_bias == "bearish" else close_price >= target_val
        )
        if crossed_target:
            target_level = None
            target_basis = None
    target_role = (
        None
        if target_level is None
        else localize("deterministic.levels.target_role", output_language)
    )
    return StructuredLevels(
        observation_zone=observation_zone,
        invalidation_level=invalidation_level,
        target_level=target_level,
        entry_hint=None,
        observation_zone_basis=observation_basis,
        observation_zone_role=observation_role,
        invalidation_level_basis=invalidation_basis,
        invalidation_level_role=invalidation_role,
        target_level_basis=target_basis,
        target_level_role=target_role,
        entry_hint_basis=None,
        entry_hint_role=None,
    )


def structured_levels_for_plan(
    technical_facts: TechnicalFacts,
    plan: ExecutionPlan,
    *,
    output_language: str = "zh-CN",
) -> StructuredLevels:
    """把一张**指定的**方案翻成结构化价位。

    Judge 选中趋势/回抽/失败反转后，4 个价位必须来自**那一张**，而不是再按"最佳可执行"
    重选一遍——否则报告卡片写趋势目标，结构化价位还停在区间方案上。
    """
    setup = plan.setup or "range_reversion"
    awaiting_trigger = plan_awaits_trigger(plan)
    # 目标地图的 TP1 落到 `selected_target` 之后，结构化价位必须跟着**那一档**走；
    # 读不到才退第一目标。
    selected_target = plan.selected_target
    target_level = selected_target or (plan.targets[0] if plan.targets else None)
    if awaiting_trigger:
        # 没有成交价：这些价位是条件单的观察/结构读数，不是一笔已成立交易的入场/止损/目标。
        observation_role = localize(
            "deterministic.plan_levels.observation_role.awaiting",
            output_language,
            direction=plan.direction,
            setup=setup,
        )
        invalidation_role = localize(
            "deterministic.plan_levels.invalidation_role.awaiting", output_language
        )
        target_role = localize("deterministic.plan_levels.target_role.awaiting", output_language)
        entry_role = localize("deterministic.plan_levels.entry_role.awaiting", output_language)
    else:
        observation_role = localize(
            "deterministic.plan_levels.observation_role.entry",
            output_language,
            direction=plan.direction,
            setup=setup,
        )
        invalidation_role = localize(
            "deterministic.plan_levels.invalidation_role.entry", output_language
        )
        target_role = localize(
            "deterministic.plan_levels.target_role.selected"
            if selected_target
            else "deterministic.plan_levels.target_role.default",
            output_language,
        )
        entry_role = localize("deterministic.plan_levels.entry_role.entry", output_language)
    target_basis = localize(
        "deterministic.plan_levels.target_basis.selected"
        if selected_target
        else "deterministic.plan_levels.target_basis.default",
        output_language,
        setup=setup,
    )
    return StructuredLevels(
        observation_zone=plan.entry_zone,
        invalidation_level=plan_stop_level(plan),
        target_level=target_level,
        entry_hint=plan.entry_price_hint,
        observation_zone_basis=OBSERVATION_ZONE_PLAN_BASIS,
        observation_zone_role=observation_role,
        invalidation_level_basis=INVALIDATION_LEVEL_PLAN_BASIS,
        invalidation_level_role=invalidation_role,
        target_level_basis=target_basis,
        target_level_role=target_role,
        entry_hint_basis="execution_plan.entry_price_hint",
        entry_hint_role=entry_role,
    )


def selected_execution_plan(execution_plans: ExecutionPlans | None) -> ExecutionPlan | None:
    """报告此刻读哪一张激活方案：Judge 选了按 id 取，方向为中性时无激活方案。"""
    if execution_plans is None:
        return None
    if execution_plans.selected_plan:
        for slot in (execution_plans.long_plan, execution_plans.short_plan):
            if slot is not None and slot.plan_id == execution_plans.selected_plan:
                return slot
        return next(
            (
                plan
                for plan in execution_plans.candidates
                if plan.plan_id == execution_plans.selected_plan
            ),
            None,
        )
    if execution_plans.selected_direction == "neutral":
        return None
    chosen = {
        "long": execution_plans.long_plan,
        "short": execution_plans.short_plan,
    }.get(execution_plans.selected_direction)
    if chosen is not None and chosen.status == "actionable":
        return chosen
    actionable = [
        plan
        for plan in (execution_plans.long_plan, execution_plans.short_plan)
        if plan is not None and plan.status == "actionable"
    ]
    if not actionable:
        return None
    return sorted(
        actionable,
        key=lambda plan: (GRADE_RANK.get(plan.grade, 99), -(float(plan.rr or 0))),
    )[0]
