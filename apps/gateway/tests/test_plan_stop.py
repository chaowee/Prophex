from __future__ import annotations

from test_plan_candidates import _assessments, _facts

from prophex_gateway.models.reports import ExecutionPlan
from prophex_gateway.services.deterministic.plan_levels import structured_levels_for_plan
from prophex_gateway.services.deterministic.plan_map import build_plan_map
from prophex_gateway.services.deterministic.plan_target import with_execution_target
from prophex_gateway.services.deterministic.plans import plan_stop_level, plan_stop_price


def test_invalidation_level_wins_over_stop_loss_for_every_reader() -> None:
    """失效位是结构读数，stop_loss 是它的计算副本；两者不同时一律读失效位。

    目标地图的 RR、执行目标的 RR/现价复核、结构化价位与选方案的准入都走同一个
    `plan_stop_level` / `plan_stop_price`。这条用两个不同价把"某处仍按 stop_loss 算"
    暴露出来：按 90 算，执行目标 RR 是 0.82（会被降为 watch），目标地图 RR 是 0.73；
    按失效位 95 算，两者分别是 1.50 与 1.33。
    """
    plan = ExecutionPlan(
        direction="long",
        plan_id="long_trend",
        setup="trend_continuation",
        entry_zone="100 - 101",
        entry_price_hint="101.0000",
        stop_loss="90.0000",
        invalidation_level="95.0000",
        targets=["110.0000"],
        rr="2.00",
        grade="B",
        status="actionable",
    )
    technical, sentiment = _assessments()

    assert plan_stop_level(plan) == "95.0000"
    assert plan_stop_price(plan) == 95.0

    updated = with_execution_target(
        plan,
        "110.0000",
        technical_facts=_facts(),
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        current_price=105.0,
    )
    assert updated.rr == "1.50"
    # 现价复核按冻结现价（105）与同一止损算：risk 10 / reward 5。
    assert updated.current_rr == "0.50"

    levels = structured_levels_for_plan(_facts(), plan)
    assert levels.invalidation_level == "95.0000"

    plan_map = build_plan_map(
        plan=plan,
        technical_facts=_facts(),
        ladder=[],
        objective_timeframe=None,
        objective_technical_facts=None,
    )
    assert plan_map.stop_loss == "95.0000"
    tp1 = plan_map.target_for("tp1")
    assert tp1 is not None
    assert tp1.price == "109.0000"
    assert tp1.rr == "1.33"
