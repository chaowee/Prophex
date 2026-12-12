from __future__ import annotations

from datetime import UTC, datetime, timedelta

from test_plan_candidates import _assessments, _facts

from prophex_gateway.models.technical import MarketAnalysisSnapshot, MarketSnapshotCandle
from prophex_gateway.services.deterministic.plan_triggers import (
    evaluate_breakout_retest,
    evaluate_failure_reversal,
)
from prophex_gateway.services.deterministic.wide_plans import (
    build_breakout_retest_plan,
    build_failure_reversal_plan,
)
from prophex_gateway.services.deterministic.wide_targets import TargetCandidate


def _candle(high: float, low: float, close: float, index: int = 0) -> MarketSnapshotCandle:
    return MarketSnapshotCandle(
        ts=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=index),
        open=str(close),
        high=str(high),
        low=str(low),
        close=str(close),
        volume="1",
    )


def _snapshot(candles: list[MarketSnapshotCandle]) -> MarketAnalysisSnapshot:
    return MarketAnalysisSnapshot(symbol="BTCUSDT", timeframe="1d", candles=candles)


def test_breakout_retest_waits_until_the_close_clears_the_trigger() -> None:
    candles = [_candle(100.2, 98.8, 99.0, index) for index in range(12)]

    result = evaluate_breakout_retest(candles, direction="long", edge=100.0, atr=2.0)

    assert result.state == "waiting"
    assert result.trigger_price == 100.6


def test_breakout_retest_triggers_only_when_the_retest_holds() -> None:
    candles = [
        _candle(101.2, 100.5, 101.0, 0),
        _candle(100.9, 99.9, 100.7, 1),
    ]

    result = evaluate_breakout_retest(candles, direction="long", edge=100.0, atr=2.0)

    assert result.state == "triggered"
    assert result.extreme == 99.9
    assert result.bars_since == 1


def test_breakout_retest_fails_when_a_close_falls_back_inside() -> None:
    candles = [
        _candle(101.2, 100.5, 101.0, 0),
        _candle(100.6, 99.5, 99.8, 1),
    ]

    result = evaluate_breakout_retest(candles, direction="long", edge=100.0, atr=2.0)

    assert result.state == "failed"
    assert result.bars_since == 1


def test_breakout_retest_is_missed_when_the_window_passes_without_a_touch() -> None:
    candles = [_candle(101.2, 100.5, 101.0, 0)] + [
        _candle(102.0, 100.4, 101.5, index) for index in range(1, 11)
    ]

    result = evaluate_breakout_retest(candles, direction="long", edge=100.0, atr=2.0)

    assert result.state == "missed"
    assert result.bars_since == 10


def test_breakout_retest_distinguishes_awaiting_retest_and_marks_runaway_missed() -> None:
    candles = [
        _candle(101.2, 100.5, 101.0, 0),
        _candle(102.0, 100.4, 101.5, 1),
    ]
    result = evaluate_breakout_retest(candles, direction="long", edge=100.0, atr=2.0)
    assert result.state == "awaiting_retest"
    assert result.bars_since == 1

    technical, sentiment = _assessments()
    facts = _facts()
    runaway_snapshot = _snapshot(
        [
            _candle(111.5, 110.2, 111.0, 0),
            _candle(115.0, 111.5, 114.2, 1),
        ]
    )
    plan = build_breakout_retest_plan(
        direction="long",
        technical_facts=facts,
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        ladder=[TargetCandidate(130.0, "wide_structure", "high", "1d")],
        atr=2.0,
        snapshot=runaway_snapshot,
        current_price=125.0,
    )
    assert plan.trigger_state == "missed"
    assert plan.watch_only_reason == "breakout_retest_missed"


def test_breakout_retest_is_mirrored_for_shorts() -> None:
    candles = [
        _candle(99.5, 98.8, 99.0, 0),
        _candle(100.1, 99.6, 99.8, 1),
    ]

    result = evaluate_breakout_retest(candles, direction="short", edge=100.0, atr=2.0)

    assert result.state == "triggered"
    assert result.extreme == 100.1


def test_failure_reversal_waits_for_both_the_break_and_the_reclaim() -> None:
    candles = [_candle(100.5, 99.5, 99.9, index) for index in range(6)]

    result = evaluate_failure_reversal(candles, direction="long", edge=100.0, atr=2.0)

    assert result.state == "waiting"
    assert result.trigger_price == 99.4


def test_failure_reversal_triggers_on_the_reclaim_and_keeps_the_failed_extreme() -> None:
    candles = [
        _candle(99.6, 98.9, 99.2, 0),
        _candle(100.6, 99.0, 100.3, 1),
    ]

    result = evaluate_failure_reversal(candles, direction="long", edge=100.0, atr=2.0)

    assert result.state == "triggered"
    assert result.extreme == 98.9
    assert result.bars_since == 1


def test_failure_reversal_fails_when_the_break_is_never_reclaimed() -> None:
    candles = [
        _candle(99.6, 98.9, 99.2, 0),
        _candle(99.6, 98.8, 99.1, 1),
        _candle(99.6, 98.7, 99.0, 2),
        _candle(99.6, 98.6, 99.0, 3),
        _candle(99.6, 98.6, 99.0, 4),
        _candle(99.6, 98.5, 99.0, 5),
    ]

    result = evaluate_failure_reversal(candles, direction="long", edge=100.0, atr=2.0)

    assert result.state == "failed"


def test_a_reclaim_with_a_wick_ends_the_breach_episode() -> None:
    candles = [
        _candle(99.6, 98.9, 99.2, 0),  # 跌破
        _candle(100.8, 99.0, 100.3, 1),  # 收回（影线仍在触发价下方）
        _candle(99.5, 98.8, 99.1, 2),  # 新的跌破：上一段已经结束
    ]

    result = evaluate_failure_reversal(candles, direction="long", edge=100.0, atr=2.0)

    assert result.state == "waiting"
    assert result.bars_since == 0


def test_a_triggered_breakout_plan_gets_a_real_rr_from_the_retest_low() -> None:
    technical, sentiment = _assessments()
    facts = _facts()
    snapshot = _snapshot(
        [
            # 收盘 111 越过 110 + 0.6；回抽到 110 附近但收盘守住。
            _candle(111.5, 110.2, 111.0, 0),
            _candle(111.0, 109.8, 110.4, 1),
        ]
    )

    plan = build_breakout_retest_plan(
        direction="long",
        technical_facts=facts,
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        ladder=[TargetCandidate(130.0, "wide_structure", "high", "1d")],
        atr=2.0,
        snapshot=snapshot,
    )

    assert plan.trigger_state == "triggered"
    assert plan.status == "actionable"
    assert plan.rr is not None
    assert float(plan.stop_loss or 0) < 109.8


def test_a_triggered_failure_reversal_plan_uses_the_failed_low_as_its_stop() -> None:
    technical, sentiment = _assessments()
    facts = _facts()
    snapshot = _snapshot(
        [
            # 跌破 100 - 0.6 后收回 100 上方。
            _candle(100.2, 98.9, 99.2, 0),
            _candle(101.0, 99.4, 100.8, 1),
        ]
    )

    plan = build_failure_reversal_plan(
        direction="long",
        technical_facts=facts,
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        atr=2.0,
        snapshot=snapshot,
    )

    assert plan.trigger_state == "triggered"
    assert plan.status == "actionable"
    assert float(plan.stop_loss or 0) < 98.9
