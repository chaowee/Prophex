"""全仓唯一的执行方案与右侧挂单观察预案解析器（与前端 `report-plan-box.ts` 保持 1:1 语义）。"""

from __future__ import annotations

from prophex_gateway.models.reports import ExecutionPlan, ExecutionPlans, PlanMap
from prophex_gateway.services.deterministic.constants import GRADE_RANK


def _all_plans(plans: ExecutionPlans) -> tuple[list[ExecutionPlan], list[ExecutionPlan]]:
    slots = [plan for plan in (plans.long_plan, plans.short_plan) if plan is not None]
    return slots, list(plans.candidates)


def _find_by_id(items: list[ExecutionPlan], plan_id: str | None) -> ExecutionPlan | None:
    if not plan_id:
        return None
    return next((item for item in items if item.plan_id == plan_id), None)


def _find_by_direction(
    items: list[ExecutionPlan], direction: str | None, *, actionable_only: bool = False
) -> ExecutionPlan | None:
    if direction not in ("long", "short"):
        return None
    for item in items:
        if item.direction != direction:
            continue
        if actionable_only and item.status != "actionable":
            continue
        return item
    return None


def resolve_plan_by_id(plans: ExecutionPlans | None, plan_id: str | None) -> ExecutionPlan | None:
    """按 `plan_id` 同时检索主槽位与候选列表。"""
    if plans is None or not plan_id:
        return None
    slots, candidates = _all_plans(plans)
    return _find_by_id(slots, plan_id) or _find_by_id(candidates, plan_id)


def resolve_selected_plan(
    plans: ExecutionPlans | None,
    *,
    allow_cross_side_fallback: bool = False,
) -> tuple[ExecutionPlan | None, PlanMap | None]:
    """解析报告中当前激活选定的执行方案及其目标地图。

    - 若 `ruling_state` 显式为 `resting_watch` / `standby`（或 `selected_direction == "neutral"`），
      且未指定 `selected_plan` / `plan_map`，绝不回退抓取主槽位冒充激活方案；
    - 检索顺序与前端一致：`plan_map.plan_id` → `selected_plan` → `plan_map.direction` →
      `selected_direction`（优先 `actionable`）；
    - `allow_cross_side_fallback=True` 仅用于终审前结构化价位兜底。
    """
    if plans is None:
        return None, None
    raw_map = plans.plan_map
    if not plans.selected_plan and raw_map is None:
        if plans.selected_direction == "neutral" or plans.ruling_state == "resting_watch":
            return None, None
        if not allow_cross_side_fallback and plans.ruling_state == "standby":
            return None, None

    slots, candidates = _all_plans(plans)
    combined = [*slots, *candidates]

    plan: ExecutionPlan | None = None
    if raw_map is not None and raw_map.plan_id:
        plan = _find_by_id(combined, raw_map.plan_id)
    if plan is None and plans.selected_plan:
        plan = _find_by_id(combined, plans.selected_plan)
    if plan is None and raw_map is not None:
        plan = _find_by_direction(combined, raw_map.direction, actionable_only=True) or (
            _find_by_direction(combined, raw_map.direction)
        )
    if plan is None and plans.selected_direction in ("long", "short"):
        plan = _find_by_direction(combined, plans.selected_direction, actionable_only=True)
        if plan is None and not allow_cross_side_fallback:
            plan = _find_by_direction(combined, plans.selected_direction)
    if plan is None and allow_cross_side_fallback:
        actionable = [item for item in slots if item.status == "actionable"]
        if actionable:
            plan = sorted(
                actionable,
                key=lambda item: (GRADE_RANK.get(item.grade, 99), -(float(item.rr or 0))),
            )[0]

    matched_map = (
        raw_map
        if raw_map is not None
        and (
            plan is None
            or not plan.plan_id
            or not raw_map.plan_id
            or raw_map.plan_id == plan.plan_id
        )
        else None
    )
    return plan, matched_map


def resolve_resting_plan(
    plans: ExecutionPlans | None,
) -> tuple[ExecutionPlan | None, PlanMap | None]:
    """解析终审置空立即执行后保留的右侧挂单观察预案（与激活执行方案严格分离）。"""
    if plans is None:
        return None, None
    resting_map = plans.resting_plan_map
    if plans.resting_plan is not None:
        matched_map = (
            resting_map
            if resting_map is not None
            and (
                not plans.resting_plan.plan_id
                or not resting_map.plan_id
                or resting_map.plan_id == plans.resting_plan.plan_id
            )
            else None
        )
        return plans.resting_plan, matched_map
    resting_id = plans.resting_plan_id or (resting_map.plan_id if resting_map else None)
    if not resting_id:
        return None, None
    slots, candidates = _all_plans(plans)
    plan = _find_by_id(candidates, resting_id) or _find_by_id(slots, resting_id)
    if plan is None:
        return None, None
    matched_map = (
        resting_map
        if resting_map is not None
        and (not plan.plan_id or not resting_map.plan_id or resting_map.plan_id == plan.plan_id)
        else None
    )
    return plan, matched_map
