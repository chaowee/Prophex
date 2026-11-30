from __future__ import annotations

import pytest
from _canvas_prompt_sample import _deterministic, _technical_facts

from prophex_gateway.models.reports import ExecutionPlan
from prophex_gateway.services.deterministic.plans import _with_current_pricing


def _plan() -> ExecutionPlan:
    return ExecutionPlan(
        direction="long",
        entry_zone="95 - 100",
        entry_price_hint="100",
        stop_loss="90",
        invalidation_level="90",
        targets=["120"],
        rr="2.00",
        grade="A",
        status="actionable",
    )


def _price(current: float) -> ExecutionPlan:
    facts = _technical_facts()
    deterministic = _deterministic()
    return _with_current_pricing(
        _plan(),
        price=current,
        technical_facts=facts,
        technical_assessment=deterministic.technical_assessment,
        sentiment_assessment=deterministic.sentiment_assessment,
        windows=facts.multi_window_structure,
    )


def test_current_pricing_keeps_reference_grade_and_adds_current_grade() -> None:
    priced = _price(105)

    assert priced.grade == "A"
    assert priced.rr == "2.00"
    assert priced.current_price == "105.0000"
    assert priced.current_rr == "1.00"
    assert priced.current_grade == "watch"


def test_current_price_outside_risk_band_has_no_invented_rr() -> None:
    priced = _price(130)

    assert priced.current_price == "130.0000"
    assert priced.current_rr is None
    assert priced.current_grade is None


def test_missing_live_price_leaves_the_current_fields_empty() -> None:
    """现价取不到就原样返回：现价三格保持空，不拿参考价冒充现价。"""
    facts = _technical_facts()
    deterministic = _deterministic()
    priced = _with_current_pricing(
        _plan(),
        price=None,
        technical_facts=facts,
        technical_assessment=deterministic.technical_assessment,
        sentiment_assessment=deterministic.sentiment_assessment,
        windows=facts.multi_window_structure,
    )

    assert priced.current_price is None
    assert priced.current_rr is None
    assert priced.current_grade is None


def test_non_actionable_plan_keeps_current_fields_empty() -> None:
    plan = _plan().model_copy(update={"status": "watch_only"})
    facts = _technical_facts()
    deterministic = _deterministic()
    priced = _with_current_pricing(
        plan,
        price=105,
        technical_facts=facts,
        technical_assessment=deterministic.technical_assessment,
        sentiment_assessment=deterministic.sentiment_assessment,
        windows=facts.multi_window_structure,
    )

    assert priced.current_price is None
    assert priced.current_grade is None


@pytest.mark.parametrize(("current", "expected"), [(105, "1.00"), (130, None)])
def test_prices_are_rendered_at_four_decimals(current: float, expected: str | None) -> None:
    priced = _price(current)
    assert priced.current_price == f"{current:.4f}"
    assert priced.current_rr == expected
