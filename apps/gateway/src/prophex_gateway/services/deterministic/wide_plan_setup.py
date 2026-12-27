"""宽目标方案族的输入提取、顺势体制核验与主目标择优纯函数。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from prophex_gateway.contracts.generated import (
    PlanSetup,
    PlanTriggerState,
    TradeDirection,
)
from prophex_gateway.models.prompting import (
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import ExecutionPlan
from prophex_gateway.models.technical import (
    MarketSnapshotCandle,
    MultiWindowStructure,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.constants import (
    RETEST_RUNAWAY_ATR,
    RETEST_RUNAWAY_PCT,
)
from prophex_gateway.services.deterministic.plan_ladder import LadderEntry
from prophex_gateway.services.deterministic.plans import (
    entry_price_from_zone,
    plan_atr,
    primary_window,
    targets_above,
    targets_below,
)
from prophex_gateway.services.deterministic.values import rr_meets_min, to_float
from prophex_gateway.services.deterministic.wide_targets import TargetCandidate


@dataclass(frozen=True)
class PlanInputs:
    primary: MultiWindowStructure
    entry_zone: str
    entry: float
    buffer: float | None
    atr: float | None


@dataclass(frozen=True)
class BreakoutSetup:
    direction: TradeDirection
    plan_id: str
    edge: float
    prior_lower: float | None
    prior_upper: float | None
    trigger: float
    trigger_price: str
    trigger_state: PlanTriggerState | None
    buffer: float
    near: float | None
    wide: list[TargetCandidate]
    primary: TargetCandidate
    near_note: str
    technical_facts: TechnicalFacts
    technical_assessment: TechnicalAssessmentBlock
    sentiment_assessment: SentimentAssessmentBlock
    current_price: float | None
    forming_bar: MarketSnapshotCandle | None
    output_language: str


@dataclass(frozen=True)
class FailureSetup:
    direction: TradeDirection
    plan_id: str
    edge: float
    trigger: float
    trigger_price: str
    trigger_state: PlanTriggerState | None
    candidates: list[LadderEntry]
    buffer: float
    effective_forming: MarketSnapshotCandle | None
    technical_facts: TechnicalFacts
    technical_assessment: TechnicalAssessmentBlock
    sentiment_assessment: SentimentAssessmentBlock
    current_price: float | None
    output_language: str


def retest_trigger_state(
    *,
    direction: TradeDirection,
    trigger_state: PlanTriggerState | None,
    edge: float,
    primary: TargetCandidate,
    atr: float,
    current_price: float | None,
    technical_facts: TechnicalFacts,
) -> PlanTriggerState | None:
    if trigger_state != "awaiting_retest":
        return trigger_state
    ref_now = current_price if current_price is not None else to_float(technical_facts.price)
    if ref_now is None:
        return trigger_state
    runaway_limit = max(RETEST_RUNAWAY_ATR * atr, edge * RETEST_RUNAWAY_PCT)
    ran_away = (
        (ref_now >= primary.price or ref_now - edge > runaway_limit)
        if direction == "long"
        else (ref_now <= primary.price or edge - ref_now > runaway_limit)
    )
    return "missed" if ran_away else trigger_state


def extract_plan_inputs(
    direction: TradeDirection, technical_facts: TechnicalFacts
) -> PlanInputs | None:
    """提取主结构窗口入场区间、参考入场价与波动率缓冲；现价复核走快照冻结价。"""
    price = to_float(technical_facts.price)
    primary = primary_window(technical_facts.multi_window_structure)
    if price is None or primary is None:
        return None
    entry_zone = (
        f"{primary.support_zone.lower} - {primary.support_zone.upper}"
        if direction == "long"
        else f"{primary.resistance_zone.lower} - {primary.resistance_zone.upper}"
    )
    entry = entry_price_from_zone(
        direction=direction,
        support_upper=to_float(primary.support_zone.upper),
        resistance_lower=to_float(primary.resistance_zone.lower),
        fallback_price=price,
    )
    atr = plan_atr(technical_facts)
    return PlanInputs(
        primary=primary,
        entry_zone=entry_zone,
        entry=entry,
        buffer=to_float(primary.volatility_buffer),
        atr=atr,
    )


def make_watch_plan(
    *,
    direction: TradeDirection,
    plan_id: str,
    setup: PlanSetup,
    reason: str,
    trigger_price: str | None = None,
    trigger_state: PlanTriggerState | None = None,
) -> ExecutionPlan:
    return ExecutionPlan(
        direction=direction,
        plan_id=plan_id,
        setup=setup,
        grade="watch",
        status="watch_only",
        watch_only_reason=reason,
        trigger_price=trigger_price,
        trigger_state=trigger_state,
        rationale=f"No executable plan: {reason}.",
    )


def calc_risk(entry: float, stop: float, direction: TradeDirection) -> float | None:
    risk = entry - stop if direction == "long" else stop - entry
    return risk if risk > 0 else None


def near_structure_target(
    direction: TradeDirection, entry: float, primary: MultiWindowStructure
) -> float | None:
    targets = (
        targets_above(entry, primary) if direction == "long" else targets_below(entry, primary)
    )
    return targets[0] if targets else None


def primary_wide_target(
    wide: Sequence[TargetCandidate],
    *,
    direction: TradeDirection,
    entry: float,
    risk: float,
) -> tuple[TargetCandidate | None, float]:
    """宽目标里的趋势主目标：紧凑 50 根横盘箱体量度与真实宽结构/参考优先，其余量度与整数关靠后。"""

    def priority(target: TargetCandidate) -> tuple[int, float]:
        if target.source == "measured_move" and (target.note or "").startswith("50-bar"):
            rank = 0
        elif target.source in {"wide_structure", "reference_timeframe"}:
            rank = 1
        elif target.source == "measured_move":
            rank = 2
        else:
            rank = 3
        return rank, abs(target.price - entry)

    for target in sorted(wide, key=priority):
        reward = target.price - entry if direction == "long" else entry - target.price
        rr = reward / risk if risk > 0 else 0.0
        if rr_meets_min(rr):
            return target, rr
    return None, 0.0


def opposes_established_trend(
    direction: TradeDirection,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
) -> bool:
    """在非震荡体制且主周期趋势偏置明确反向时，逆势方向不激活为『趋势承接』。"""
    state_code = getattr(getattr(technical_facts, "structure_context", None), "state_code", None)
    in_range = state_code in {"range", "compression"} or (
        getattr(technical_assessment, "breakout_validity", None) == "range_bound"
    )
    if in_range:
        return False
    if direction == "long":
        return technical_assessment.trend_bias == "bearish"
    return technical_assessment.trend_bias == "bullish"
