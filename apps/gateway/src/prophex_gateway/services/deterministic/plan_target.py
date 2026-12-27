"""系统执行目标：把目标地图的 TP1 落到方案上。

执行目标由 `plan_map` 按结构确定，Judge 不参与选目标。这里只做一件事：把那一档写进
`selected_target`，并按它重算 rr/评级——入场与止损不动。条件单尚未确认成交时
只记录目标，不按一个还没发生的成交重算。

目标不是"另编一个价位"：调用方只传 `plan_map.tp1`，它来自管理周期的结构窗口。
"""

from __future__ import annotations

from prophex_gateway.contracts.generated import (
    MIN_PLAN_RR,
    ExecutionPlanStatus,
)
from prophex_gateway.models.prompting import (
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import ExecutionPlan
from prophex_gateway.models.technical import MarketSnapshotCandle, TechnicalFacts
from prophex_gateway.services.deterministic.plans import (
    _with_current_pricing,
    apply_structure_penalty,
    grade_plan,
    plan_awaits_trigger,
    plan_stop_price,
    plan_structure_penalty_for,
)
from prophex_gateway.services.deterministic.values import fmt_price, fmt_rr, rr_meets_min, to_float


def with_execution_target(
    plan: ExecutionPlan,
    target: str,
    *,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    current_price: float | None = None,
    forming_bar: MarketSnapshotCandle | None = None,
    output_language: str = "zh-CN",
) -> ExecutionPlan:
    """把系统执行目标（TP1）写到方案上，并按它重算 rr/评级。

    目标不构成这一单（落在入场另一侧、或与入场同价）时原样返回，不写
    `selected_target`；条件单未触发时只记录，不改 rr/评级（通常是 watch）。
    `current_price` 是按下分析那一刻冻结的实时价（快照 `live_price`），只喂
    现价复核那一格；取不到时现价三格保持空。
    """
    target_value = to_float(target)
    if target_value is None:
        return plan
    canonical = fmt_price(target_value)
    # 条件单（不管有没有评估过）只要不是 triggered，就只是"还没成交"：
    # 记下目标可以，按它重算 rr/评级不行。
    if plan_awaits_trigger(plan):
        return plan.model_copy(
            update={
                "selected_target": canonical,
                "current_price": None,
                "current_rr": None,
                "current_grade": None,
                "current_pricing_state": None,
            }
        )
    entry = to_float(plan.entry_price_hint or "")
    stop = plan_stop_price(plan)
    if entry is None or stop is None:
        return plan
    if plan.direction == "long":
        risk, reward = entry - stop, target_value - entry
    else:
        risk, reward = stop - entry, entry - target_value
    if risk <= 0 or reward <= 0:
        return plan
    rr = reward / risk
    # 与建方案那一侧同规：评级读印出来的那个数。
    printed_rr = float(fmt_rr(rr))
    grade = grade_plan(
        direction=plan.direction,
        rr=printed_rr,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        windows=technical_facts.multi_window_structure,
    )
    status: ExecutionPlanStatus = "actionable" if grade != "watch" else "watch_only"
    watch_only_reason = (
        None
        if status == "actionable"
        else f"RR below {MIN_PLAN_RR}"
        if not rr_meets_min(rr)
        else "grade downgraded to watch"
    )
    # 方案在生成时已经写过一次结构扣分；重算会再写一次，先把旧那句去掉，
    # 否则同一档降级会在 rationale 里出现两遍。
    base = (plan.rationale or "").split(" Structure downgrade", 1)[0]
    rationale = (
        f"System execution target {canonical} (TP1) from the structural target map; "
        f"rr and grade are recomputed at that target. {base}"
    ).strip()
    updated = plan.model_copy(
        update={
            "selected_target": canonical,
            "rr": fmt_rr(rr),
            "grade": grade,
            "status": status,
            "watch_only_reason": watch_only_reason,
            "rationale": rationale,
            "current_price": None,
            "current_rr": None,
            "current_grade": None,
            "current_pricing_state": None,
        }
    )
    if status != "actionable":
        return updated
    updated = apply_structure_penalty(
        updated,
        plan_structure_penalty_for(
            plan=updated,
            technical_facts=technical_facts,
            output_language=output_language,
        ),
    )
    return _with_current_pricing(
        updated,
        price=current_price,
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        windows=technical_facts.multi_window_structure,
        forming_bar=forming_bar,
    )
