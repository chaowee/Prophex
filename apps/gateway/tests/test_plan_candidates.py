from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from prophex_gateway.contracts.generated import (
    StructureRole,
)
from prophex_gateway.models.prompting import (
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import ExecutionPlan, ExecutionPlans
from prophex_gateway.models.technical import (
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    MultiWindowStructure,
    NumericIndicator,
    RangeZone,
    StructureContext,
    SwingPoint,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.plan_family import execution_plans
from prophex_gateway.services.deterministic.plans import build_direction_plan
from prophex_gateway.services.deterministic.wide_plans import build_trend_plan
from prophex_gateway.services.deterministic.wide_targets import TargetCandidate


def _snapshot(timeframe: str = "1d", *, length: int = 600) -> MarketAnalysisSnapshot:
    start = datetime(2024, 1, 1, tzinfo=UTC)
    candles: list[MarketSnapshotCandle] = []
    for index in range(length):
        high = 100.0 + index * 0.01
        low = 99.0 + index * 0.01
        if index == 500:
            high = 130.0
        if index == 550:
            high = 200.0
        if index == 520:
            low = 50.0
        if index == 560:
            low = 100.0
        candles.append(
            MarketSnapshotCandle(
                ts=start + timedelta(days=index),
                open="105",
                high=str(high),
                low=str(low),
                close="105",
                volume="1",
            )
        )
    return MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe=timeframe, candles=candles)


def _window(
    window: int, support: tuple[str, str], resistance: tuple[str, str]
) -> MultiWindowStructure:
    role: StructureRole = "near" if window == 20 else "mid"
    return MultiWindowStructure(
        window=window,
        role=role,
        support_zone=RangeZone(lower=support[0], upper=support[1]),
        resistance_zone=RangeZone(lower=resistance[0], upper=resistance[1]),
        range_position_pct="50.00",
        atr="2.0",
        volatility_buffer="0.6",
        breakout_state="inside_range",
        swing_highs=[SwingPoint(price=resistance[1], index_offset=1)],
        swing_lows=[SwingPoint(price=support[0], index_offset=1)],
    )


def _facts() -> TechnicalFacts:
    return TechnicalFacts.model_construct(
        symbol="BTCUSDT",
        timeframe="1d",
        generated_at=datetime(2026, 1, 1, tzinfo=UTC),
        price="105",
        atr=NumericIndicator.model_construct(
            value="2", previous="2", direction="flat", available=True
        ),
        atr_pct=NumericIndicator.model_construct(
            value="0.019", previous="0.019", direction="flat", available=True
        ),
        structure_context=StructureContext.model_construct(
            state_code="transition",
            support_zone=RangeZone(lower="100", upper="101"),
            resistance_zone=RangeZone(lower="109", upper="110"),
        ),
        multi_window_structure=[
            _window(20, ("100", "101"), ("109", "110")),
            _window(50, ("90", "95"), ("110", "115")),
        ],
        indicator_readings=[],
        divergence_readings=[],
        candle_signals=[],
    )


def _assessments() -> tuple[TechnicalAssessmentBlock, SentimentAssessmentBlock]:
    technical = TechnicalAssessmentBlock.model_construct(
        trend_bias="bullish",
        momentum_bias="bullish",
        data_quality="ok",
        contradictions=[],
    )
    sentiment = SentimentAssessmentBlock.model_construct(
        flow_confirmation="neutral",
        crowding_longs_risk="low",
        crowding_shorts_risk="low",
        data_quality="ok",
    )
    return technical, sentiment


def _plans() -> ExecutionPlans:
    technical, sentiment = _assessments()
    return execution_plans(
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        snapshot=_snapshot(),
    )


def test_the_menu_has_all_eight_candidates_and_keeps_the_range_default() -> None:
    plans = _plans()

    assert [plan.plan_id for plan in plans.candidates] == [
        "long_range",
        "short_range",
        "long_trend",
        "short_trend",
        "long_breakout_retest",
        "short_breakout_retest",
        "long_failure_reversal",
        "short_failure_reversal",
    ]
    assert {plan.setup for plan in plans.candidates} == {
        "range_reversion",
        "trend_continuation",
        "breakout_retest",
        "failure_reversal",
    }
    assert plans.selected_plan is None
    assert plans.long_plan is not None and plans.long_plan.plan_id == "long_range"
    assert plans.short_plan is not None and plans.short_plan.plan_id == "short_range"


def test_the_range_candidate_is_still_the_old_builder() -> None:
    technical, sentiment = _assessments()
    facts = _facts()

    old = build_direction_plan(
        direction="long",
        technical_facts=facts,
        technical_assessment=technical,
        sentiment_assessment=sentiment,
    )
    plans = _plans()
    current = next(plan for plan in plans.candidates if plan.plan_id == "long_range")

    assert (current.entry_price_hint, current.stop_loss, current.targets, current.rr) == (
        old.entry_price_hint,
        old.stop_loss,
        old.targets,
        old.rr,
    )


def test_current_pricing_uses_the_snapshot_frozen_live_price() -> None:
    """现价复核以快照冻结价（110）为基准，不是末根收盘价（105）；快照没给现价就不记。"""
    technical, sentiment = _assessments()
    priced = execution_plans(
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        snapshot=_snapshot().model_copy(update={"live_price": "110"}),
    )
    actionable = [plan for plan in priced.candidates if plan.status == "actionable"]
    assert actionable
    for plan in actionable:
        assert plan.current_price == "110.0000"

    unpriced = execution_plans(
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        snapshot=_snapshot(),
    )
    for plan in unpriced.candidates:
        assert plan.current_price is None
        assert plan.current_rr is None
        assert plan.current_grade is None


def test_a_trend_candidate_carries_targets_beyond_the_near_range() -> None:
    plans = _plans()
    trend = next(plan for plan in plans.candidates if plan.plan_id == "long_trend")
    range_plan = next(plan for plan in plans.candidates if plan.plan_id == "long_range")

    assert trend.setup == "trend_continuation"
    assert trend.targets
    assert trend.targets[0] != range_plan.targets[0]
    # 50 根箱体 (110..115 / 90..95) 量度 = 140；趋势主目标优先取它。
    assert trend.targets[0] == "140.0000"
    assert float(trend.targets[0]) > float(range_plan.targets[0])
    assert trend.status == "actionable"
    stop = float(trend.stop_loss or 0)
    entry = float(trend.entry_price_hint or 0)
    assert 0.3 * 2.0 <= entry - stop <= 3.0 * 2.0


def test_conditional_candidates_are_watch_only_without_a_fake_rr() -> None:
    plans = _plans()

    for plan_id in (
        "long_breakout_retest",
        "short_breakout_retest",
        "long_failure_reversal",
        "short_failure_reversal",
    ):
        plan = next(item for item in plans.candidates if item.plan_id == plan_id)
        assert plan.status == "watch_only"
        assert plan.grade == "watch"
        assert plan.rr is None
        assert plan.watch_only_reason in {
            "await_breakout_retest",
            "await_failure_reversal",
        }


def test_the_near_target_survives_a_full_wide_ladder() -> None:
    technical, sentiment = _assessments()
    ladder = [TargetCandidate(100.0, "wide_structure", "low", "1d")]
    ladder.extend(
        TargetCandidate(price, "wide_structure", "high", "1d")
        for price in (115.0, 116.0, 117.0, 118.0, 119.0, 120.0, 121.0)
    )

    plan = build_trend_plan(
        direction="long",
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        ladder=ladder,
        atr=2.0,
    )

    # 近端目标（20 根阻力下沿 109）排在最后，但不能被 6 格上限截掉。
    assert "109.0000" in plan.targets
    assert len(plan.targets) == 6


def test_the_plan_contract_reads_old_payloads_and_rejects_unknown_keys() -> None:
    old = ExecutionPlan(direction="long", targets=["100.0000"])

    assert old.selected_target is None
    assert old.trigger_price is None
    assert old.trigger_state is None

    plans = ExecutionPlans()
    assert plans.selected_plan is None
    assert plans.candidates == []
    assert plans.plan_map is None

    # 及之前的报告：selected_target 是Judge 选的，且没有 plan_map。
    # 这条形状必须能原样读出来——否则升级后旧报告会整份 404。
    legacy = ExecutionPlans.model_validate(
        {
            "selected_direction": "long",
            "selected_plan": "long_range",
            "long_plan": {
                "direction": "long",
                "targets": ["110.0000"],
                "selected_target": "110.0000",
                "grade": "B",
                "status": "actionable",
            },
        }
    )
    assert legacy.plan_map is None
    assert legacy.long_plan is not None
    assert legacy.long_plan.selected_target == "110.0000"

    with pytest.raises(ValidationError):
        ExecutionPlan.model_validate({"direction": "long", "unknown_field": 1})
    with pytest.raises(ValidationError):
        ExecutionPlans.model_validate({"unknown_field": 1})


def test_without_a_snapshot_the_wide_candidates_stay_watch() -> None:
    technical, sentiment = _assessments()
    plans = execution_plans(
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
    )

    assert len(plans.candidates) == 8
    assert all(
        plan.status == "watch_only" for plan in plans.candidates if plan.setup != "range_reversion"
    )
