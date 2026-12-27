from __future__ import annotations

from test_plan_candidates import _assessments, _facts, _plans, _snapshot, _window

from prophex_gateway.contracts.generated import (
    PlanTriggerState,
    PriceVsAverage,
)
from prophex_gateway.models.reports import (
    ExecutionPlan,
    PlanTargetRef,
)
from prophex_gateway.models.technical import (
    IndicatorLineReading,
    IndicatorReading,
    MaFan,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.plan_map import (
    attach_default_plan_map,
    build_plan_map,
)
from prophex_gateway.services.deterministic.wide_targets import TargetCandidate


def _objective_facts(
    *,
    topology: str = "bullish",
    support: tuple[str, str] = ("90", "91"),
    resistance: tuple[str, str] = ("120", "121"),
) -> TechnicalFacts:
    bearish = topology != "bullish"
    side: PriceVsAverage = "below" if bearish else "above"
    ema_reading = IndicatorReading(
        type="ema",
        params=[20, 200],
        label="EMA(20,200)",
        group="trend",
        pane="main",
        available=True,
        state="stacked_down" if bearish else "stacked_up",
        bias="bearish" if bearish else "bullish",
        lines=[
            IndicatorLineReading(name="ema20", value="104", price_vs_line=side),
            IndicatorLineReading(name="ema200", value="100", price_vs_line=side),
        ],
        fan=MaFan(order="stacked_down" if bearish else "stacked_up", available=True),
    )
    return _facts().model_copy(
        update={
            "timeframe": "1w",
            "price": "105",
            "indicator_readings": [ema_reading],
            "multi_window_structure": [_window(20, support, resistance)],
        }
    )


def _ladder() -> list[TargetCandidate]:
    return [
        TargetCandidate(120.0, "reference_timeframe", "high", "1w"),
        TargetCandidate(140.0, "wide_structure", "high", "1d"),
        TargetCandidate(90.0, "reference_timeframe", "low", "1w"),
        TargetCandidate(80.0, "wide_structure", "low", "1d"),
    ]


def _conditional_plan(*, trigger_state: PlanTriggerState = "waiting") -> ExecutionPlan:
    return ExecutionPlan(
        direction="long",
        plan_id="long_breakout_retest",
        setup="breakout_retest",
        entry_price_hint="110.0000",
        stop_loss="100.0000",
        invalidation_level="100.0000",
        targets=["115.0000", "120.0000", "130.0000"],
        target_refs=[
            PlanTargetRef(price="115.0000", source="round_number"),
            PlanTargetRef(price="120.0000", source="measured_move", timeframe="1d"),
            PlanTargetRef(price="130.0000", source="wide_structure", timeframe="1d"),
        ],
        trigger_price="108.0000",
        trigger_state=trigger_state,
        grade="watch",
        status="watch_only",
        watch_only_reason="await_breakout_retest",
    )


def test_a_long_plan_maps_tp1_tp2_and_runner_from_structure() -> None:
    trend = next(plan for plan in _plans().candidates if plan.plan_id == "long_trend")

    plan_map = build_plan_map(
        plan=trend,
        technical_facts=_facts(),
        ladder=_ladder(),
        objective_timeframe="1w",
        objective_technical_facts=_objective_facts(),
    )

    assert [(item.role, item.price) for item in plan_map.targets] == [
        ("tp1", "109.0000"),
        ("tp2", "120.0000"),
        ("runner", "140.0000"),
    ]
    assert plan_map.alignment == "aligned"
    assert plan_map.objective_timeframe == "1w"
    assert plan_map.notes == []
    # 每档各算自己的 RR，没有加权后的组合值。
    assert [item.rr for item in plan_map.targets] == ["5.00", "11.88", "24.38"]


def test_a_short_plan_mirrors_the_roles() -> None:
    # 这份夹具里的 short_trend 没有 ATR 带内的失效位（watch、无入场/止损），
    # 用一个同形状的可执行空方案测角色映射。
    plan = ExecutionPlan(
        direction="short",
        plan_id="short_trend",
        setup="trend_continuation",
        entry_price_hint="109.0000",
        stop_loss="110.6000",
        invalidation_level="110.6000",
        targets=["80.0000"],
        rr="18.13",
        grade="A",
        status="actionable",
    )

    plan_map = build_plan_map(
        plan=plan,
        technical_facts=_facts(),
        ladder=_ladder(),
        objective_timeframe="1w",
        objective_technical_facts=_objective_facts(
            topology="bearish", support=("80", "81"), resistance=("120", "121")
        ),
    )

    assert [(item.role, item.price) for item in plan_map.targets] == [
        ("tp1", "101.0000"),
        ("tp2", "90.0000"),
        ("runner", "80.0000"),
    ]
    assert plan_map.alignment == "aligned"


def test_a_conflicting_objective_still_gives_tp2_and_marks_it() -> None:
    trend = next(plan for plan in _plans().candidates if plan.plan_id == "long_trend")

    plan_map = build_plan_map(
        plan=trend,
        technical_facts=_facts(),
        ladder=_ladder(),
        objective_timeframe="1w",
        objective_technical_facts=_objective_facts(topology="bearish"),
    )

    assert plan_map.target_for("tp2") is not None
    assert plan_map.alignment == "conflicted"
    assert "objective_opposes_plan_direction" in plan_map.notes


def test_without_objective_facts_only_tp1_is_given_and_the_reason_is_recorded() -> None:
    trend = next(plan for plan in _plans().candidates if plan.plan_id == "long_trend")

    plan_map = build_plan_map(
        plan=trend,
        technical_facts=_facts(),
        ladder=_ladder(),
        objective_timeframe="1w",
        objective_technical_facts=None,
    )

    assert [item.role for item in plan_map.targets] == ["tp1", "runner"]
    assert plan_map.alignment == "unknown"
    assert "objective_timeframe_unavailable" in plan_map.notes


def test_without_a_higher_timeframe_the_map_says_so() -> None:
    trend = next(plan for plan in _plans().candidates if plan.plan_id == "long_trend")

    plan_map = build_plan_map(
        plan=trend,
        technical_facts=_facts(),
        ladder=_ladder(),
        objective_timeframe=None,
        objective_technical_facts=None,
    )

    assert plan_map.objective_timeframe is None
    assert "no_objective_timeframe" in plan_map.notes
    assert plan_map.target_for("tp2") is None


def test_objective_facts_without_an_objective_timeframe_cannot_create_alignment() -> None:
    trend = next(plan for plan in _plans().candidates if plan.plan_id == "long_trend")

    plan_map = build_plan_map(
        plan=trend,
        technical_facts=_facts(),
        ladder=_ladder(),
        objective_timeframe=None,
        objective_technical_facts=_objective_facts(),
    )

    assert plan_map.alignment == "unknown"
    assert plan_map.target_for("tp2") is None
    assert "no_objective_timeframe" in plan_map.notes


def test_a_breakout_plan_does_not_use_the_broken_edge_as_tp1() -> None:
    # 突破回抽的入场就在被突破的带沿上：若仍从管理周期阻力带取 TP1，109/110 会被当成
    # "第一止盈"，其实那是刚突破的那条边。方案自己的宽目标才是第一档。
    breakout = next(plan for plan in _plans().candidates if plan.plan_id == "long_breakout_retest")
    assert breakout.targets

    plan_map = build_plan_map(
        plan=breakout,
        technical_facts=_facts(),
        ladder=_ladder(),
        objective_timeframe="1w",
        objective_technical_facts=_objective_facts(),
    )

    tp1 = plan_map.target_for("tp1")
    assert tp1 is not None
    # 最近的一档是 120（20 根箱体量度），不是刚突破的 110 带沿；
    # 也不是方案阶梯的第一格 130（那是宽结构主目标，不是最近目标）。
    assert tp1.price == "120.0000"
    assert tp1.price != "110.0000"


def test_an_awaiting_conditional_has_no_target_rr_and_prefers_a_structural_tp1() -> None:
    plan_map = build_plan_map(
        plan=_conditional_plan(),
        technical_facts=_facts(),
        ladder=_ladder(),
        objective_timeframe="1w",
        objective_technical_facts=_objective_facts(),
    )

    tp1 = plan_map.target_for("tp1")
    assert tp1 is not None
    # 115 是更近的整数关；TP1 取最近的结构位 120，与方案自己的目标阶梯一致。
    assert tp1.price == "120.0000"
    assert all(item.rr is None for item in plan_map.targets)
    assert "conditional_not_triggered" in plan_map.notes


def test_a_triggered_conditional_still_gets_target_rr() -> None:
    plan_map = build_plan_map(
        plan=_conditional_plan(trigger_state="triggered"),
        technical_facts=_facts(),
        ladder=_ladder(),
        objective_timeframe="1w",
        objective_technical_facts=_objective_facts(),
    )

    tp1 = plan_map.target_for("tp1")
    assert tp1 is not None
    assert tp1.rr is not None
    assert "conditional_not_triggered" not in plan_map.notes


def test_a_plan_without_entry_returns_an_empty_map_with_a_reason() -> None:
    plan = ExecutionPlan(direction="long", plan_id="empty", status="watch_only")

    plan_map = build_plan_map(
        plan=plan,
        technical_facts=_facts(),
        ladder=_ladder(),
        objective_timeframe="1w",
        objective_technical_facts=_objective_facts(),
    )

    assert plan_map.targets == []
    assert "insufficient_plan_levels" in plan_map.notes


def test_the_default_plan_gets_the_map_and_tp1_as_its_execution_target() -> None:
    technical, sentiment = _assessments()
    plans = _plans()

    updated = attach_default_plan_map(
        plans,
        snapshot=_snapshot(),
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        objective_timeframe="1w",
        objective_technical_facts=_objective_facts(),
    )

    assert updated.plan_map is not None
    assert updated.plan_map.plan_id == "long_range"
    tp1 = updated.plan_map.target_for("tp1")
    assert tp1 is not None
    assert updated.long_plan is not None
    assert updated.long_plan.selected_target == tp1.price
    assert updated.selected_direction == "long"
    # 区间方案的主目标是 TP1；runner 必须从宽阶梯上另取一档，而不是把 TP1 重复一遍。
    runner = updated.plan_map.target_for("runner")
    assert runner is not None
    assert float(runner.price) > float(tp1.price)


def test_awaiting_conditional_rejects_sub_one_atr_noise_target_as_tp1() -> None:
    noisy_breakout = ExecutionPlan(
        direction="short",
        plan_id="short_breakout_retest",
        setup="breakout_retest",
        entry_zone="1549.08",
        entry_price_hint="1549.08",
        stop_loss="2756.66",
        invalidation_level="2756.66",
        targets=["1477.28", "878.04"],
        rr=None,
        grade="watch",
        status="watch_only",
        trigger_state="waiting",
    )
    facts = _facts().model_copy(
        update={
            "price": "1431.57",
            "atr": _facts().atr.model_copy(update={"value": "292.0"}),
        }
    )
    plan_map = build_plan_map(
        plan=noisy_breakout,
        technical_facts=facts,
        ladder=[],
        objective_timeframe=None,
        objective_technical_facts=None,
    )
    tp1 = plan_map.target_for("tp1")
    assert tp1 is not None
    assert tp1.price == "878.0400"
    assert tp1.rr is None
