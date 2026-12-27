"""宽目标方案族：趋势承接、突破回抽、失败反转。

与 `plans.py` 的区间方案分开住：这一册只消费 `wide_targets` 的阶梯，不重新定义近端结构的
判据；评级、结构扣分、现价复核仍复用 `plans.py` 的那一组函数，避免两套阈值。`plans.py`
只在 `execution_plans` 里延迟导入本册，所以两边不形成模块级循环。
"""

from __future__ import annotations

from typing import Sequence

from prophex_gateway.contracts.generated import (
    MIN_PLAN_RR,
    ExecutionPlanGrade,
    ExecutionPlanStatus,
    PlanTriggerState,
    TradeDirection,
)
from prophex_gateway.models.prompting import (
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import ExecutionPlan
from prophex_gateway.models.technical import (
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.constants import (
    BREAKOUT_CONFIRMATION_ATR,
    FAILURE_MAX_BARS,
    RETEST_MAX_BARS,
    WIDE_TARGET_LADDER_LIMIT,
)
from prophex_gateway.services.deterministic.plan_ladder import (
    failure_reversal_entries,
    target_entries,
    target_refs,
    target_strings,
)
from prophex_gateway.services.deterministic.plan_triggers import (
    evaluate_breakout_retest,
    evaluate_failure_reversal,
)
from prophex_gateway.services.deterministic.plans import (
    finalize_actionable_plan,
    grade_plan,
)
from prophex_gateway.services.deterministic.prior_box import prior_reference_box
from prophex_gateway.services.deterministic.values import fmt_price, fmt_rr, to_float
from prophex_gateway.services.deterministic.wide_plan_setup import (
    BreakoutSetup,
    FailureSetup,
    opposes_established_trend,
    retest_trigger_state,
)
from prophex_gateway.services.deterministic.wide_plan_setup import (
    calc_risk as _risk,
)
from prophex_gateway.services.deterministic.wide_plan_setup import (
    extract_plan_inputs as _plan_inputs,
)
from prophex_gateway.services.deterministic.wide_plan_setup import (
    make_watch_plan as _watch_plan,
)
from prophex_gateway.services.deterministic.wide_plan_setup import (
    near_structure_target as _near_target,
)
from prophex_gateway.services.deterministic.wide_plan_setup import (
    primary_wide_target as _primary_wide_target,
)
from prophex_gateway.services.deterministic.wide_targets import (
    TargetCandidate,
    invalidation_candidates,
    wide_targets,
)


def build_trend_plan(
    *,
    direction: TradeDirection,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    ladder: Sequence[TargetCandidate],
    atr: float | None,
    current_price: float | None = None,
    forming_bar: MarketSnapshotCandle | None = None,
    output_language: str = "zh-CN",
) -> ExecutionPlan:
    """区间边缘承接、宽目标；`current_price` 仅用于冻结现价复核。"""
    plan_id = f"{direction}_trend"
    inputs = _plan_inputs(direction, technical_facts)
    if inputs is None:
        return _watch_plan(
            direction=direction,
            plan_id=plan_id,
            setup="trend_continuation",
            reason="insufficient price or structure window",
        )
    atr = atr or inputs.atr
    if atr is None or atr <= 0 or not ladder:
        return _watch_plan(
            direction=direction,
            plan_id=plan_id,
            setup="trend_continuation",
            reason="no wide target data",
        )
    outer_raw = (
        inputs.primary.support_zone.lower
        if direction == "long"
        else inputs.primary.resistance_zone.upper
    )
    stops = invalidation_candidates(
        ladder,
        direction=direction,
        entry=inputs.entry,
        atr=atr,
        buffer=inputs.buffer,
        zone_outer=to_float(outer_raw),
    )
    if not stops:
        return _watch_plan(
            direction=direction,
            plan_id=plan_id,
            setup="trend_continuation",
            reason="no structural invalidation within the ATR band",
        )
    stop_candidate = stops[0]
    stop = (
        stop_candidate.price - (inputs.buffer or 0.0)
        if direction == "long"
        else stop_candidate.price + (inputs.buffer or 0.0)
    )
    risk = _risk(inputs.entry, stop, direction)
    if risk is None:
        return _watch_plan(
            direction=direction,
            plan_id=plan_id,
            setup="trend_continuation",
            reason="invalid stop distance",
        )
    near = _near_target(direction, inputs.entry, inputs.primary)
    near_distance = abs(near - inputs.entry) if near is not None else None
    wide = wide_targets(
        ladder,
        direction=direction,
        entry=inputs.entry,
        atr=atr,
        near_distance=near_distance,
    )
    if not wide:
        return _watch_plan(
            direction=direction,
            plan_id=plan_id,
            setup="trend_continuation",
            reason="no wide target beyond the near range",
        )
    primary, rr = _primary_wide_target(wide, direction=direction, entry=inputs.entry, risk=risk)
    if primary is None:
        return _watch_plan(
            direction=direction,
            plan_id=plan_id,
            setup="trend_continuation",
            reason=f"RR below {MIN_PLAN_RR}",
        )
    printed_rr = float(fmt_rr(rr))
    grade: ExecutionPlanGrade = (
        "watch"
        if opposes_established_trend(direction, technical_facts, technical_assessment)
        else grade_plan(
            direction=direction,
            rr=printed_rr,
            technical_assessment=technical_assessment,
            sentiment_assessment=sentiment_assessment,
            windows=technical_facts.multi_window_structure,
        )
    )
    status: ExecutionPlanStatus = "actionable" if grade != "watch" else "watch_only"
    entries = target_entries(
        primary,
        wide,
        near,
        timeframe=technical_facts.timeframe,
        near_note=f"{inputs.primary.window}-bar structure",
    )
    plan = ExecutionPlan(
        direction=direction,
        plan_id=plan_id,
        setup="trend_continuation",
        entry_zone=inputs.entry_zone,
        entry_price_hint=fmt_price(inputs.entry),
        stop_loss=fmt_price(stop),
        invalidation_level=fmt_price(stop),
        targets=target_strings(entries),
        target_refs=target_refs(entries),
        rr=fmt_rr(rr),
        grade=grade,
        status=status,
        watch_only_reason=None if status == "actionable" else "grade downgraded to watch",
        rationale=(
            f"{direction} wide-target plan uses {inputs.primary.window}-bar structure; "
            f"primary target {fmt_price(primary.price)} from {primary.source}"
            f" ({primary.timeframe})"
            + (f", {primary.note}" if primary.note else "")
            + f"; invalidation {fmt_price(stop)} from {stop_candidate.source}"
            + f"; regime {technical_facts.structure_context.state_code}."
        ),
    )
    return finalize_actionable_plan(
        plan,
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        current_price=current_price,
        forming_bar=forming_bar,
        output_language=output_language,
    )


def _breakout_watch_plan(
    direction: TradeDirection,
    plan_id: str,
    reason: str,
    *,
    trigger_price: str | None = None,
    trigger_state: PlanTriggerState | None = None,
) -> ExecutionPlan:
    return _watch_plan(
        direction=direction,
        plan_id=plan_id,
        setup="breakout_retest",
        reason=reason,
        trigger_price=trigger_price,
        trigger_state=trigger_state,
    )


def _triggered_breakout_plan(setup: BreakoutSetup, *, extreme: float) -> ExecutionPlan:
    # 触发后用**真实回抽极值**做止损，而不是区间另一侧那个远得不会被触及的数字。
    direction = setup.direction
    buffer = setup.buffer
    stop = extreme - buffer if direction == "long" else extreme + buffer
    risk = _risk(setup.edge, stop, direction)
    selected, rr = (
        _primary_wide_target(setup.wide, direction=direction, entry=setup.edge, risk=risk)
        if risk is not None
        else (None, 0.0)
    )
    if risk is None or selected is None:
        return _breakout_watch_plan(
            direction,
            setup.plan_id,
            "invalid stop distance" if risk is None else f"RR below {MIN_PLAN_RR}",
            trigger_price=setup.trigger_price,
            trigger_state="triggered",
        )
    primary = selected
    printed_rr = float(fmt_rr(rr))
    grade = grade_plan(
        direction=direction,
        rr=printed_rr,
        technical_assessment=setup.technical_assessment,
        sentiment_assessment=setup.sentiment_assessment,
        windows=setup.technical_facts.multi_window_structure,
    )
    status: ExecutionPlanStatus = "actionable" if grade != "watch" else "watch_only"
    entries = target_entries(
        primary,
        setup.wide,
        setup.near,
        timeframe=setup.technical_facts.timeframe,
        near_note=setup.near_note,
    )
    plan = ExecutionPlan(
        direction=direction,
        plan_id=setup.plan_id,
        setup="breakout_retest",
        entry_zone=fmt_price(setup.edge),
        entry_price_hint=fmt_price(setup.edge),
        stop_loss=fmt_price(stop),
        invalidation_level=fmt_price(stop),
        targets=target_strings(entries),
        target_refs=target_refs(entries),
        rr=fmt_rr(rr),
        grade=grade,
        status=status,
        watch_only_reason=(None if status == "actionable" else "grade downgraded to watch"),
        trigger_price=setup.trigger_price,
        trigger_state="triggered",
        rationale=(
            f"{direction} breakout-retest plan triggered on a retest that held; "
            f"invalidation at the retest extreme {fmt_price(stop)}; "
            f"target {fmt_price(primary.price)} from {primary.source}."
        ),
    )
    return finalize_actionable_plan(
        plan,
        technical_facts=setup.technical_facts,
        technical_assessment=setup.technical_assessment,
        sentiment_assessment=setup.sentiment_assessment,
        current_price=setup.current_price,
        forming_bar=setup.forming_bar,
        output_language=setup.output_language,
    )


def _open_breakout_plan(setup: BreakoutSetup) -> ExecutionPlan:
    # 未触发：止损仍是"突破失败、回到区间另一侧"的暂定失效位；触发后会用真实回抽极值重算。
    direction = setup.direction
    if direction == "long":
        range_low = setup.prior_lower
        if range_low is None:
            return _breakout_watch_plan(
                direction,
                setup.plan_id,
                "no range invalidation",
                trigger_price=setup.trigger_price,
                trigger_state=setup.trigger_state,
            )
        stop = range_low - setup.buffer
    else:
        range_high = setup.prior_upper
        if range_high is None:
            return _breakout_watch_plan(
                direction,
                setup.plan_id,
                "no range invalidation",
                trigger_price=setup.trigger_price,
                trigger_state=setup.trigger_state,
            )
        stop = range_high + setup.buffer
    entries = target_entries(
        setup.primary,
        setup.wide,
        setup.near,
        timeframe=setup.technical_facts.timeframe,
        near_note=setup.near_note,
    )
    return ExecutionPlan(
        direction=direction,
        plan_id=setup.plan_id,
        setup="breakout_retest",
        entry_zone=fmt_price(setup.edge),
        entry_price_hint=fmt_price(setup.edge),
        stop_loss=fmt_price(stop),
        invalidation_level=fmt_price(stop),
        targets=target_strings(entries),
        target_refs=target_refs(entries),
        # 条件单不预设 rr：触发前没有真实成交价，印一个数就是假精度。
        rr=None,
        grade="watch",
        status="watch_only",
        watch_only_reason=_breakout_watch_reason(setup.trigger_state),
        trigger_price=setup.trigger_price,
        trigger_state=setup.trigger_state,
        rationale=(
            f"{direction} breakout-retest plan; wait for a close beyond {fmt_price(setup.trigger)} "
            f"and a retest of {fmt_price(setup.edge)} that holds within {RETEST_MAX_BARS} bars; "
            f"state {setup.trigger_state or 'not evaluated'}; provisional invalidation at "
            f"{fmt_price(stop)}; target {fmt_price(setup.primary.price)} from {setup.primary.source}."
        ),
    )


def build_breakout_retest_plan(
    *,
    direction: TradeDirection,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    ladder: Sequence[TargetCandidate],
    atr: float | None,
    snapshot: MarketAnalysisSnapshot | None = None,
    current_price: float | None = None,
    forming_bar: MarketSnapshotCandle | None = None,
    output_language: str = "zh-CN",
) -> ExecutionPlan:
    """收盘越过边界后回抽不收回；`current_price` 仅用于冻结现价复核。"""
    plan_id = f"{direction}_breakout_retest"
    inputs = _plan_inputs(direction, technical_facts)
    if inputs is None:
        return _breakout_watch_plan(direction, plan_id, "insufficient price or structure window")
    atr = atr or inputs.atr
    if atr is None or atr <= 0 or not ladder:
        return _breakout_watch_plan(direction, plan_id, "no wide target data")
    prior_lower, prior_upper = prior_reference_box(
        snapshot.candles if snapshot is not None else (),
        primary_lower=to_float(inputs.primary.support_zone.lower),
        primary_upper=to_float(inputs.primary.resistance_zone.upper),
        window=inputs.primary.window,
        lookback_bars=RETEST_MAX_BARS + 1,
    )
    edge = prior_upper if direction == "long" else prior_lower
    if edge is None:
        return _breakout_watch_plan(direction, plan_id, "no range edge")
    evaluation = (
        evaluate_breakout_retest(snapshot.candles, direction=direction, edge=edge, atr=atr)
        if snapshot is not None and snapshot.candles
        else None
    )
    trigger_state = evaluation.state if evaluation is not None else None
    trigger = (
        evaluation.trigger_price
        if evaluation is not None
        else edge + BREAKOUT_CONFIRMATION_ATR * atr * (1 if direction == "long" else -1)
    )
    trigger_price = fmt_price(trigger)
    near = _near_target(direction, edge, inputs.primary)
    wide = wide_targets(ladder, direction=direction, entry=edge, atr=atr, near_distance=None)
    if not wide:
        return _breakout_watch_plan(
            direction,
            plan_id,
            "no wide target beyond the near range",
            trigger_price=trigger_price,
            trigger_state=trigger_state,
        )
    primary = wide[0]
    effective_forming = forming_bar or (
        snapshot.forming_bar_candle if snapshot is not None else None
    )
    trigger_state = retest_trigger_state(
        direction=direction,
        trigger_state=trigger_state,
        edge=edge,
        primary=primary,
        atr=atr,
        current_price=current_price,
        technical_facts=technical_facts,
    )
    setup = BreakoutSetup(
        direction=direction,
        plan_id=plan_id,
        edge=edge,
        prior_lower=prior_lower,
        prior_upper=prior_upper,
        trigger=trigger,
        trigger_price=trigger_price,
        trigger_state=trigger_state,
        buffer=inputs.buffer or 0.0,
        near=near,
        wide=wide,
        primary=primary,
        near_note=f"{inputs.primary.window}-bar structure",
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        current_price=current_price,
        forming_bar=effective_forming,
        output_language=output_language,
    )
    if (
        evaluation is not None
        and evaluation.state == "triggered"
        and evaluation.extreme is not None
    ):
        return _triggered_breakout_plan(setup, extreme=evaluation.extreme)
    return _open_breakout_plan(setup)


def _breakout_watch_reason(state: PlanTriggerState | None) -> str:
    """未触发时的原因码；`None` 是"没评估"，不是"在等待"。"""
    return {
        "waiting": "await_breakout_retest",
        "awaiting_retest": "await_retest_hold",
        "failed": "breakout_retest_failed",
        "missed": "breakout_retest_missed",
        # 只有"确认极值读不出来"才会走到这里（评估器说 triggered 却给不出止损）；
        # 它不是评级降档，别用那句文案。
        "triggered": "invalid stop distance",
        None: "trigger_state_unavailable",
    }[state]


def _failure_watch_plan(
    direction: TradeDirection,
    plan_id: str,
    reason: str,
    *,
    trigger_price: str | None = None,
    trigger_state: PlanTriggerState | None = None,
) -> ExecutionPlan:
    return _watch_plan(
        direction=direction,
        plan_id=plan_id,
        setup="failure_reversal",
        reason=reason,
        trigger_price=trigger_price,
        trigger_state=trigger_state,
    )


def _triggered_failure_reversal_plan(setup: FailureSetup, *, extreme: float) -> ExecutionPlan:
    # 触发后用**真实失败极值**做止损：跌破那一根的低点才是"这次离开失败"的边界。
    direction = setup.direction
    edge = setup.edge
    buffer = setup.buffer
    stop = extreme - buffer if direction == "long" else extreme + buffer
    risk = _risk(edge, stop, direction)
    scored = [
        (
            entry_item,
            (entry_item.price - edge if direction == "long" else edge - entry_item.price) / risk,
        )
        for entry_item in setup.candidates
        if risk is not None
        and (entry_item.price - edge if direction == "long" else edge - entry_item.price) > 0
    ]
    if risk is None or not scored:
        return _failure_watch_plan(
            direction,
            setup.plan_id,
            "invalid stop distance",
            trigger_price=setup.trigger_price,
            trigger_state="triggered",
        )
    accepted = [
        (entry_item, rr_val)
        for entry_item, rr_val in scored
        if float(fmt_rr(rr_val)) >= MIN_PLAN_RR
    ]
    chosen_entry, rr = accepted[0] if accepted else max(scored, key=lambda pair: pair[1])
    ordered = [
        chosen_entry,
        *[
            item
            for item in setup.candidates
            if fmt_price(item.price) != fmt_price(chosen_entry.price)
        ],
    ][:WIDE_TARGET_LADDER_LIMIT]
    printed_rr = float(fmt_rr(rr))
    grade = (
        grade_plan(
            direction=direction,
            rr=printed_rr,
            technical_assessment=setup.technical_assessment,
            sentiment_assessment=setup.sentiment_assessment,
            windows=setup.technical_facts.multi_window_structure,
        )
        if accepted
        else "watch"
    )
    status: ExecutionPlanStatus = "actionable" if grade != "watch" else "watch_only"
    watch_only_reason = (
        None
        if status == "actionable"
        else f"RR below {MIN_PLAN_RR}"
        if printed_rr < MIN_PLAN_RR
        else "grade downgraded to watch"
    )
    plan = ExecutionPlan(
        direction=direction,
        plan_id=setup.plan_id,
        setup="failure_reversal",
        entry_zone=fmt_price(edge),
        entry_price_hint=fmt_price(edge),
        stop_loss=fmt_price(stop),
        invalidation_level=fmt_price(stop),
        targets=target_strings(ordered),
        target_refs=target_refs(ordered),
        rr=fmt_rr(rr),
        grade=grade,
        status=status,
        watch_only_reason=watch_only_reason,
        trigger_price=setup.trigger_price,
        trigger_state="triggered",
        rationale=(
            f"{direction} failure-reversal plan triggered on a reclaim of "
            f"{fmt_price(edge)}; invalidation at the failed extreme {fmt_price(stop)}; "
            f"target the opposite edge {fmt_price(chosen_entry.price)}."
        ),
    )
    return finalize_actionable_plan(
        plan,
        technical_facts=setup.technical_facts,
        technical_assessment=setup.technical_assessment,
        sentiment_assessment=setup.sentiment_assessment,
        current_price=setup.current_price,
        forming_bar=setup.effective_forming,
        output_language=setup.output_language,
    )


def _open_failure_reversal_plan(setup: FailureSetup) -> ExecutionPlan:
    direction = setup.direction
    edge = setup.edge
    stop = setup.trigger - setup.buffer if direction == "long" else setup.trigger + setup.buffer
    if _risk(edge, stop, direction) is None:
        return _failure_watch_plan(
            direction,
            setup.plan_id,
            "invalid stop distance",
            trigger_price=setup.trigger_price,
            trigger_state=setup.trigger_state,
        )
    provisional_entries = setup.candidates[:WIDE_TARGET_LADDER_LIMIT]
    return ExecutionPlan(
        direction=direction,
        plan_id=setup.plan_id,
        setup="failure_reversal",
        entry_zone=fmt_price(edge),
        entry_price_hint=fmt_price(edge),
        stop_loss=fmt_price(stop),
        invalidation_level=fmt_price(stop),
        targets=target_strings(provisional_entries),
        target_refs=target_refs(provisional_entries),
        # 条件单不预设 rr：触发前没有真实成交价。
        rr=None,
        grade="watch",
        status="watch_only",
        watch_only_reason=_failure_watch_reason(setup.trigger_state),
        trigger_price=setup.trigger_price,
        trigger_state=setup.trigger_state,
        rationale=(
            f"{direction} failure-reversal plan; wait for a move beyond "
            f"{fmt_price(setup.trigger)} that closes back inside {fmt_price(edge)} within "
            f"{FAILURE_MAX_BARS} bars; state {setup.trigger_state or 'not evaluated'}; "
            f"target the opposite edge {fmt_price(provisional_entries[0].price)}."
        ),
    )


def build_failure_reversal_plan(
    *,
    direction: TradeDirection,
    technical_facts: TechnicalFacts,
    technical_assessment: TechnicalAssessmentBlock,
    sentiment_assessment: SentimentAssessmentBlock,
    atr: float | None,
    ladder: Sequence[TargetCandidate] = (),
    snapshot: MarketAnalysisSnapshot | None = None,
    current_price: float | None = None,
    forming_bar: MarketSnapshotCandle | None = None,
    output_language: str = "zh-CN",
) -> ExecutionPlan:
    """离开失败、收回区间后的反转；`current_price` 仅用于冻结现价复核。"""
    plan_id = f"{direction}_failure_reversal"
    inputs = _plan_inputs(direction, technical_facts)
    if inputs is None:
        return _failure_watch_plan(direction, plan_id, "insufficient price or structure window")
    atr = atr or inputs.atr
    if atr is None or atr <= 0:
        return _failure_watch_plan(direction, plan_id, "ATR unavailable")
    # 多头 = 向下跌破失败后收回支撑；空头 = 向上突破失败后跌回阻力。
    prior_lower, prior_upper = prior_reference_box(
        snapshot.candles if snapshot is not None else (),
        primary_lower=to_float(inputs.primary.support_zone.lower),
        primary_upper=to_float(inputs.primary.resistance_zone.upper),
        window=inputs.primary.window,
        lookback_bars=FAILURE_MAX_BARS + 1,
    )
    edge = prior_lower if direction == "long" else prior_upper
    if edge is None:
        return _failure_watch_plan(direction, plan_id, "no range edge")
    evaluation = (
        evaluate_failure_reversal(snapshot.candles, direction=direction, edge=edge, atr=atr)
        if snapshot is not None and snapshot.candles
        else None
    )
    trigger_state = evaluation.state if evaluation is not None else None
    trigger = (
        evaluation.trigger_price
        if evaluation is not None
        else edge - BREAKOUT_CONFIRMATION_ATR * atr * (1 if direction == "long" else -1)
    )
    trigger_price = fmt_price(trigger)
    buffer = inputs.buffer or 0.0
    candidates = failure_reversal_entries(
        direction=direction,
        edge=edge,
        primary=inputs.primary,
        prior_lower=prior_lower,
        prior_upper=prior_upper,
        ladder=ladder,
        atr=atr,
        timeframe=technical_facts.timeframe,
    )
    if not candidates:
        return _failure_watch_plan(
            direction,
            plan_id,
            "no opposite range edge",
            trigger_price=trigger_price,
            trigger_state=trigger_state,
        )
    setup = FailureSetup(
        direction=direction,
        plan_id=plan_id,
        edge=edge,
        trigger=trigger,
        trigger_price=trigger_price,
        trigger_state=trigger_state,
        candidates=candidates,
        buffer=buffer,
        effective_forming=forming_bar
        or (snapshot.forming_bar_candle if snapshot is not None else None),
        technical_facts=technical_facts,
        technical_assessment=technical_assessment,
        sentiment_assessment=sentiment_assessment,
        current_price=current_price,
        output_language=output_language,
    )
    if (
        evaluation is not None
        and evaluation.state == "triggered"
        and evaluation.extreme is not None
    ):
        return _triggered_failure_reversal_plan(setup, extreme=evaluation.extreme)
    return _open_failure_reversal_plan(setup)


def _failure_watch_reason(state: PlanTriggerState | None) -> str:
    """未触发时的原因码；`failed` 是"离开没有失败"，不是"还在等"。"""
    return {
        "waiting": "await_failure_reversal",
        "awaiting_retest": "await_failure_reversal",
        "failed": "failure_reversal_invalidated",
        "missed": "failure_reversal_invalidated",
        # 同上：这是防御路径，不是评级降档。
        "triggered": "invalid stop distance",
        None: "trigger_state_unavailable",
    }[state]
