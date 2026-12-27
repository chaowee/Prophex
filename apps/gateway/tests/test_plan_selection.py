from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from test_plan_candidates import _assessments, _facts, _plans, _snapshot, _window

from prophex_gateway.contracts.generated import (
    PriceVsAverage,
    TradeDirection,
)
from prophex_gateway.models.prompting import (
    AnalysisExecutionContext,
    DeterministicAnalysisBundle,
    PersonaExecutionResult,
)
from prophex_gateway.models.reports import ExecutionPlan
from prophex_gateway.models.technical import (
    IndicatorLineReading,
    IndicatorReading,
    MaFan,
    TechnicalFacts,
)
from prophex_gateway.services.analysis.plan_selection import (
    apply_judge_neutral_ruling,
    apply_plan_selection,
    judge_plan_selection,
    selected_plan_waits_for_trigger,
    sync_judge_plan_selection,
)
from prophex_gateway.services.deterministic.plan_levels import structured_levels
from prophex_gateway.services.prompt_builder.pop_normalizer import normalize_selected_plan


def _objective_facts(*, bearish: bool = False) -> TechnicalFacts:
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
            "multi_window_structure": [_window(20, ("100", "101"), ("120", "121"))],
        }
    )


def _context(objective: TechnicalFacts | None = None) -> AnalysisExecutionContext:
    technical, sentiment = _assessments()
    facts = _facts()
    plans = _plans()
    bundle = DeterministicAnalysisBundle(
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        structured_levels=structured_levels(facts, plans),
        execution_plans=plans,
    )
    return cast(
        AnalysisExecutionContext,
        SimpleNamespace(
            task=SimpleNamespace(objective_timeframe="1w"),
            output_language="zh-CN",
            snapshot=_snapshot(),
            technical_facts=facts,
            deterministic_analysis=bundle,
            reference_snapshots=[],
            objective_snapshot=None,
            objective_technical_facts=objective,
        ),
    )


def test_a_valid_judge_selection_moves_the_plan_and_structured_levels() -> None:
    context = _context()
    trend = next(
        plan
        for plan in context.deterministic_analysis.execution_plans.candidates
        if plan.plan_id == "long_trend"
    )

    assert apply_plan_selection(context, "long_trend") is True

    plans = context.deterministic_analysis.execution_plans
    assert plans.selected_plan == "long_trend"
    assert plans.selected_direction == "long"
    assert plans.long_plan is not None and plans.long_plan.plan_id == "long_trend"
    assert plans.plan_map is not None
    assert plans.plan_map.plan_id == "long_trend"
    tp1 = plans.plan_map.target_for("tp1")
    assert tp1 is not None
    assert plans.long_plan.selected_target == tp1.price
    assert context.deterministic_analysis.structured_levels.target_level == tp1.price
    assert context.deterministic_analysis.structured_levels.entry_hint == trend.entry_price_hint


def test_the_role_map_uses_management_structure_and_keeps_the_menu_original() -> None:
    context = _context()
    trend = next(
        plan
        for plan in context.deterministic_analysis.execution_plans.candidates
        if plan.plan_id == "long_trend"
    )

    assert apply_plan_selection(context, "long_trend") is True

    plans = context.deterministic_analysis.execution_plans
    assert plans.plan_map is not None
    roles = [(item.role, item.price) for item in plans.plan_map.targets]
    # 20 根阻力带下沿 109 是第一止盈；宽目标 140 是延伸目标。
    assert roles[0] == ("tp1", "109.0000")
    assert ("runner", "140.0000") in roles
    assert plans.long_plan is not None
    assert plans.long_plan.selected_target == "109.0000"
    # 菜单里那一张仍是原来的样子：TP1 只落在槽位的副本上。
    menu_plan = next(item for item in plans.candidates if item.plan_id == "long_trend")
    assert menu_plan.selected_target is None
    assert menu_plan.rr == trend.rr


def test_selecting_an_awaiting_conditional_keeps_levels_but_drops_target_rr() -> None:
    context = _context()

    assert apply_plan_selection(context, "long_breakout_retest") is True

    plans = context.deterministic_analysis.execution_plans
    plan_map = plans.plan_map
    assert plan_map is not None
    assert plan_map.plan_id == "long_breakout_retest"
    assert plan_map.targets
    assert all(item.rr is None for item in plan_map.targets)
    assert "conditional_not_triggered" in plan_map.notes
    levels = context.deterministic_analysis.structured_levels
    assert "conditional observation" in (levels.entry_hint_role or "")
    assert "provisional" in (levels.invalidation_level_role or "")
    assert "conditional setup" in (levels.target_level_role or "")


def test_the_objective_timeframe_supplies_tp2_and_its_alignment() -> None:
    context = _context(objective=_objective_facts())

    assert apply_plan_selection(context, "long_trend") is True

    plan_map = context.deterministic_analysis.execution_plans.plan_map
    assert plan_map is not None
    tp2 = plan_map.target_for("tp2")
    assert tp2 is not None
    assert tp2.price == "120.0000"
    assert tp2.timeframe == "1w"
    assert plan_map.alignment == "aligned"
    assert "objective_opposes_plan_direction" not in plan_map.notes


def test_a_conflicting_objective_timeframe_still_gives_tp2_and_marks_it() -> None:
    objective = _objective_facts(bearish=True)
    context = _context(objective=objective)

    assert apply_plan_selection(context, "long_trend") is True

    plan_map = context.deterministic_analysis.execution_plans.plan_map
    assert plan_map is not None
    assert plan_map.target_for("tp2") is not None
    assert plan_map.alignment == "conflicted"
    assert "objective_opposes_plan_direction" in plan_map.notes


def test_selecting_a_direction_restores_the_other_direction_to_the_menu_plan() -> None:
    context = _context()
    plans = context.deterministic_analysis.execution_plans
    original_short = next(item for item in plans.candidates if item.plan_id == "short_range")
    assert plans.short_plan is not None
    plans.short_plan = plans.short_plan.model_copy(
        update={"selected_target": "100.0000", "rr": "99.00"}
    )

    assert apply_plan_selection(context, "long_trend") is True

    assert plans.long_plan is not None and plans.long_plan.selected_target is not None
    # 反向槽位不只是擦掉目标：它必须回到菜单原方案的 rr/评级，避免"rr 按 TP1、
    # 目标显示 targets[0]"的两套账。
    assert plans.short_plan is not None
    assert plans.short_plan.selected_target is None
    assert plans.short_plan.rr == original_short.rr


def test_an_unknown_selection_leaves_the_default_untouched() -> None:
    context = _context()
    before = context.deterministic_analysis.execution_plans.long_plan

    assert apply_plan_selection(context, "does_not_exist") is False
    assert context.deterministic_analysis.execution_plans.long_plan is before
    assert context.deterministic_analysis.execution_plans.selected_plan is None


def test_a_candidate_without_levels_does_not_wipe_the_report() -> None:
    context = _context()
    plans = context.deterministic_analysis.execution_plans
    plans.candidates.append(
        ExecutionPlan(direction="long", plan_id="empty_trend", status="watch_only")
    )

    assert apply_plan_selection(context, "empty_trend") is False
    assert plans.selected_plan is None
    assert context.deterministic_analysis.structured_levels.observation_zone is not None


def test_a_waiting_conditional_blocks_the_position_stage() -> None:
    context = _context()
    plans = context.deterministic_analysis.execution_plans
    assert selected_plan_waits_for_trigger(plans) is False

    waiting = next(item for item in plans.candidates if item.plan_id == "long_breakout_retest")
    plans.selected_plan = "long_breakout_retest"
    plans.selected_direction = "long"
    plans.long_plan = waiting
    assert selected_plan_waits_for_trigger(plans) is True

    triggered = waiting.model_copy(update={"trigger_state": "triggered"})
    plans.long_plan = triggered
    assert selected_plan_waits_for_trigger(plans) is False

    # 条件单没有快照可评估（trigger_state=None）仍然是"没确认成交"，不能放行仓位。
    plans.long_plan = waiting.model_copy(update={"trigger_state": None})
    assert selected_plan_waits_for_trigger(plans) is True


def test_the_judge_selection_is_read_from_the_last_judge_result() -> None:
    results = [
        SimpleNamespace(
            validation=SimpleNamespace(
                pop=SimpleNamespace(
                    persona="Judge", selected_plan="long_range", selected_target="110.0000"
                )
            )
        ),
        SimpleNamespace(
            validation=SimpleNamespace(
                pop=SimpleNamespace(
                    persona="FinalReporter", selected_plan="short_trend", selected_target="90.0000"
                )
            )
        ),
        SimpleNamespace(
            validation=SimpleNamespace(
                pop=SimpleNamespace(
                    persona="Judge", selected_plan="long_trend", selected_target="140.0000"
                )
            )
        ),
    ]

    # 目标不再从 Judge 读：旧 POP 里那格仍在，但不参与选择。
    assert judge_plan_selection(cast(list[PersonaExecutionResult], results)) == "long_trend"
    assert judge_plan_selection([]) is None


def _candidate(plan_id: str, direction: TradeDirection) -> ExecutionPlan:
    return ExecutionPlan(
        direction=direction,
        plan_id=plan_id,
        entry_zone="100 - 102",
        entry_price_hint="101",
        stop_loss="95" if direction == "long" else "107",
        invalidation_level="95" if direction == "long" else "107",
        targets=["115" if direction == "long" else "88"],
    )


def test_selected_plan_must_exist_and_match_the_ruling_direction() -> None:
    failed_candidate = _candidate("long_failed", "long").model_copy(
        update={"trigger_state": "failed"}
    )
    incomplete_candidate = ExecutionPlan(direction="long", plan_id="long_empty")
    candidates = [
        _candidate("long_trend", "long"),
        _candidate("short_trend", "short"),
        failed_candidate,
        incomplete_candidate,
    ]
    degraded: list[str] = []

    assert (
        normalize_selected_plan("long_trend", "Judge", candidates, "long", degraded, winner="long")
        == "long_trend"
    )
    assert degraded == []

    assert normalize_selected_plan("missing", "Judge", candidates, "long", degraded) is None
    assert "selected_plan_unknown" in degraded

    degraded.clear()
    assert normalize_selected_plan("short_trend", "Judge", candidates, "long", degraded) is None
    assert "selected_plan_direction_mismatch" in degraded

    degraded.clear()
    assert (
        normalize_selected_plan("long_trend", "Judge", candidates, "long", degraded, winner="short")
        is None
    )
    assert "selected_plan_winner_mismatch" in degraded

    degraded.clear()
    assert (
        normalize_selected_plan("long_failed", "Judge", candidates, "long", degraded, winner="long")
        is None
    )
    assert "selected_plan_unusable" in degraded

    degraded.clear()
    assert (
        normalize_selected_plan("long_empty", "Judge", candidates, "long", degraded, winner="long")
        is None
    )
    assert "selected_plan_unusable" in degraded

    degraded.clear()
    assert (
        normalize_selected_plan("long_trend", "FinalReporter", candidates, "long", degraded) is None
    )
    assert degraded == []


def test_judge_neutral_ruling_clears_selected_plan_and_records_resting_watch() -> None:
    context = _context(objective=_objective_facts())
    apply_plan_selection(context, "long_trend")
    assert context.deterministic_analysis.execution_plans.selected_plan == "long_trend"

    apply_judge_neutral_ruling(context)

    plans = context.deterministic_analysis.execution_plans
    assert plans.selected_direction == "neutral"
    assert plans.selected_plan is None
    assert plans.plan_map is None
    assert plans.ruling_state == "resting_watch"
    assert plans.resting_plan_id is not None
    assert plans.resting_plan_map is not None
    assert context.deterministic_analysis.structured_levels.observation_zone is not None


def test_neutral_ruling_resting_watch_prefers_trend_bias_over_inflated_counter_trend_rr() -> None:
    context = _context(objective=_objective_facts(bearish=True))
    context.snapshot = context.snapshot.model_copy(update={"live_price": "65000.00"})
    context.deterministic_analysis.technical_assessment.trend_bias = "bearish"
    context.deterministic_analysis.execution_plans.candidates = [
        ExecutionPlan(
            direction="long",
            plan_id="long_trend",
            setup="trend_continuation",
            entry_zone="55126.70 - 58915.00",
            entry_price_hint="58915.00",
            stop_loss="54220.00",
            invalidation_level="54220.00",
            targets=["114623.70"],
            rr="31.79",
            grade="C",
            status="actionable",
        ),
        ExecutionPlan(
            direction="short",
            plan_id="short_range",
            setup="range_reversion",
            entry_zone="73012.49 - 76168.80",
            entry_price_hint="73012.49",
            stop_loss="77074.82",
            invalidation_level="77074.82",
            targets=["61956.30"],
            rr="2.74",
            grade="C",
            status="actionable",
        ),
    ]

    apply_judge_neutral_ruling(context)

    plans = context.deterministic_analysis.execution_plans
    assert plans.ruling_state == "resting_watch"
    assert plans.resting_plan_id == "short_range"


def test_neutral_ruling_filters_target_reached_and_oversized_provisional_stops_and_clears_neutral_entry_hint() -> (
    None
):
    context = _context(objective=_objective_facts(bearish=True))
    context.snapshot = context.snapshot.model_copy(update={"live_price": "1444.51"})
    context.technical_facts = context.technical_facts.model_copy(
        update={
            "price": "1431.57",
            "atr": context.technical_facts.atr.model_copy(update={"value": "292.0"}),
        }
    )
    context.deterministic_analysis.technical_assessment.trend_bias = "bearish"
    context.deterministic_analysis.execution_plans.candidates = [
        ExecutionPlan(
            direction="short",
            plan_id="short_range",
            setup="range_reversion",
            entry_zone="1800.00 - 2000.00",
            entry_price_hint="1800.00",
            stop_loss="2150.00",
            invalidation_level="2150.00",
            targets=["1477.28"],
            rr="1.60",
            grade="B",
            status="actionable",
        ),
        ExecutionPlan(
            direction="short",
            plan_id="short_breakout_retest",
            setup="breakout_retest",
            entry_zone="1549.08",
            entry_price_hint="1549.08",
            stop_loss="2756.66",
            invalidation_level="2756.66",
            targets=["878.04"],
            rr=None,
            grade="watch",
            status="watch_only",
            trigger_state="waiting",
        ),
    ]

    apply_judge_neutral_ruling(context)

    plans = context.deterministic_analysis.execution_plans
    assert plans.ruling_state == "standby"
    assert plans.resting_plan_id is None
    assert context.deterministic_analysis.structured_levels.entry_hint is None


def test_sync_judge_plan_selection_falls_back_to_neutral_when_apply_fails() -> None:
    """若 Judge 传入无法应用的 plan_id，必须回退中性裁决并通过 post_judge_ruling 下发而不破坏共享前缀缓存。"""
    context = _context(objective=_objective_facts())
    frozen_bundle = cast(Any, object())
    context.prompt_input_bundle = frozen_bundle
    results = [
        SimpleNamespace(
            validation=SimpleNamespace(
                pop=SimpleNamespace(persona="Judge", selected_plan="non_existent_plan_id")
            )
        )
    ]

    sync_judge_plan_selection(context, cast(list[PersonaExecutionResult], results))

    plans = context.deterministic_analysis.execution_plans
    assert plans.selected_direction == "neutral"
    assert plans.selected_plan is None
    assert context.prompt_input_bundle is frozen_bundle
    assert context.post_judge_ruling is not None
    assert context.post_judge_ruling.selected_direction == "neutral"
    assert context.post_judge_ruling.selected_plan is None
