from __future__ import annotations

from test_plan_candidates import _plans

from prophex_gateway.models.reports import ExecutionPlan

_WIDE_SOURCES = {"wide_structure", "reference_timeframe", "measured_move", "round_number"}


def test_every_candidate_keeps_targets_and_refs_aligned() -> None:
    plans = _plans()

    for plan in plans.candidates:
        assert len(plan.target_refs) == len(plan.targets), plan.plan_id
        assert [ref.price for ref in plan.target_refs] == plan.targets, plan.plan_id


def test_range_and_failure_candidates_name_their_structure_source() -> None:
    plans = _plans()

    for plan_id in ("long_range", "short_range"):
        plan = next(item for item in plans.candidates if item.plan_id == plan_id)
        if not plan.targets:
            continue
        assert {ref.source for ref in plan.target_refs} == {"range_structure"}, plan_id
        assert all(ref.note for ref in plan.target_refs), plan_id

    for plan_id in ("long_failure_reversal", "short_failure_reversal"):
        plan = next(item for item in plans.candidates if item.plan_id == plan_id)
        if not plan.targets:
            continue
        assert plan.target_refs[0].source == "range_structure", plan_id
        assert plan.target_refs[0].note, plan_id
        assert {ref.source for ref in plan.target_refs} <= _WIDE_SOURCES | {"range_structure"}


def test_wide_candidates_carry_the_ladder_source_for_each_target() -> None:
    plans = _plans()

    for plan_id in ("long_trend", "short_trend", "long_breakout_retest", "short_breakout_retest"):
        plan = next(item for item in plans.candidates if item.plan_id == plan_id)
        if not plan.targets:
            assert plan.target_refs == [], plan_id
            continue
        assert plan.target_refs, plan_id
        assert {ref.source for ref in plan.target_refs} <= _WIDE_SOURCES | {"range_structure"}


def test_old_payloads_without_refs_still_read() -> None:
    plan = ExecutionPlan(direction="long", targets=["100.0000"])

    assert plan.target_refs == []
