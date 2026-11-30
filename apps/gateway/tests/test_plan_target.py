from __future__ import annotations

from test_plan_candidates import _assessments, _facts, _plans

from prophex_gateway.models.prompting import (
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import ExecutionPlan
from prophex_gateway.services.deterministic.plan_target import with_execution_target
from prophex_gateway.services.deterministic.values import rr_meets_min


def _target_inputs() -> tuple[TechnicalAssessmentBlock, SentimentAssessmentBlock]:
    technical, sentiment = _assessments()
    return technical, sentiment


def test_rr_gate_reads_the_printed_two_decimals() -> None:
    assert rr_meets_min(1.196)
    assert not rr_meets_min(1.194)


def test_the_system_target_recomputes_rr_and_grade_at_that_target() -> None:
    plans = _plans()
    trend = next(plan for plan in plans.candidates if plan.plan_id == "long_trend")
    technical, sentiment = _target_inputs()

    updated = with_execution_target(
        trend,
        "120.0000",
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
    )

    assert updated.selected_target == "120.0000"
    assert updated.rr is not None and updated.rr != trend.rr
    assert updated.grade in {"A", "B", "C", "watch"}
    # 入场与止损不因目标而改变：这一档只换目标。
    assert updated.entry_price_hint == trend.entry_price_hint
    assert updated.stop_loss == trend.stop_loss


def test_the_system_target_does_not_have_to_be_in_the_plan_ladder() -> None:
    # TP1 来自管理周期的结构窗口，可能不在趋势方案自己的宽阶梯里（宽阶梯只装远端目标）。
    # 这不是"编造价位"：调用方只传 plan_map.tp1。这里把这条边界钉住。
    trend = next(plan for plan in _plans().candidates if plan.plan_id == "long_trend")
    technical, sentiment = _target_inputs()
    assert "125.0000" not in trend.targets

    updated = with_execution_target(
        trend,
        "125.0000",
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
    )

    assert updated.selected_target == "125.0000"


def test_a_target_that_does_not_complete_the_trade_is_ignored() -> None:
    trend = next(plan for plan in _plans().candidates if plan.plan_id == "long_trend")
    technical, sentiment = _target_inputs()

    updated = with_execution_target(
        trend,
        "50.0000",
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
    )

    assert updated is trend
    assert updated.selected_target is None


def test_a_target_below_the_rr_threshold_is_reported_as_watch_only() -> None:
    # 合成一张"目标就在入场上方一点"的方案：真实阶梯里没有这么近的目标，
    # 而"TP1 赔率不够就如实降为仅观察"这条判据必须能单独测。
    plan = ExecutionPlan(
        direction="long",
        plan_id="synthetic_trend",
        setup="trend_continuation",
        entry_price_hint="101.0000",
        stop_loss="99.4000",
        invalidation_level="99.4000",
        targets=["102.0000"],
        rr="24.38",
        grade="A",
        status="actionable",
    )
    technical, sentiment = _target_inputs()

    updated = with_execution_target(
        plan,
        "102.0000",
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
    )

    assert updated.selected_target == "102.0000"
    assert updated.status == "watch_only"
    assert updated.watch_only_reason == "RR below 1.2"
    assert updated.grade == "watch"


def test_an_unevaluated_conditional_only_records_the_target() -> None:
    breakout = next(plan for plan in _plans().candidates if plan.plan_id == "long_breakout_retest")
    unevaluated = breakout.model_copy(update={"trigger_state": None})
    technical, sentiment = _target_inputs()
    chosen = unevaluated.targets[0]

    updated = with_execution_target(
        unevaluated,
        chosen,
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
    )

    # 没有触发状态 = 没确认成交：只能记下系统给的 TP1，不能按它重算成可执行。
    assert updated.selected_target == chosen
    assert updated.status == "watch_only"
    assert updated.rr is None


def test_an_untriggered_conditional_keeps_its_status_but_records_the_target() -> None:
    breakout = next(plan for plan in _plans().candidates if plan.plan_id == "long_breakout_retest")
    technical, sentiment = _target_inputs()
    chosen = breakout.targets[0]

    updated = with_execution_target(
        breakout,
        chosen,
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
    )

    assert updated.selected_target == chosen
    assert updated.status == breakout.status == "watch_only"
    assert updated.rr is None
