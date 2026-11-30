"""评级与触发条件的**对账**：把方案自述的触发价代进同一组止损/目标，看评级还站不站得住。

实测的那一跑：长方案的评级是在参考价 81233.94（观察区上沿）上算出来的（rr 2.7531 → A），
而同一份报告的触发条件是「日线收盘重新站回 82282.80 上方」——按触发价成交，同一组止损与目标
只有 rr 1.3814 → C；而 C 与 C 之间按 rr 择优时**空方案会胜出**（1.8755 > 1.3814）。
也就是说标题里那个方向建立在一个方案自己的确认规则禁止成交的价位上。

另有一条近亲：`grade_for_rr` 与 `grade_plan` 必须用**同一组阈值**（2.0 / 1.5 / MIN_PLAN_RR），
否则就会出现"报告说 A、复核说 C"而没人知道哪个对。
"""

from __future__ import annotations

from typing import Literal, Sequence

from prophex_gateway.models.prompting import (
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import ExecutionPlan
from prophex_gateway.models.technical import MultiWindowStructure
from prophex_gateway.services.deterministic.constants import MIN_PLAN_RR
from prophex_gateway.services.deterministic.plans import (
    execution_plan_trigger_gap,
    grade_for_rr,
    plan_alignment_flags,
)

_LONG = ExecutionPlan(
    direction="long",
    entry_zone="80095.90 - 81233.94",
    entry_price_hint="81233.9427",
    stop_loss="79413.0744",
    invalidation_level="79413.0744",
    targets=["86247.0573"],
    rr="2.75",
    grade="A",
    status="actionable",
)


def test_the_observed_plan_loses_its_grade_at_its_own_trigger_price() -> None:
    """把那一跑的真实数字代进去：A 掉到 C。

    数字逐字取自报告（`execution_plans.long_plan` 与 `chart_suggestions[condition]`）。
    """
    gap = execution_plan_trigger_gap(
        _LONG,
        trigger_price=82282.80,
        directional_alignment=True,
        opposite_flow=False,
        crowding_high=False,
        structure_penalty_steps=0,
    )

    assert gap is not None
    assert gap.reference_grade == "A"
    assert gap.trigger_grade == "C"
    assert gap.downgraded is True
    # 参考价那一侧取的是**方案自己声明的** rr（字符串 "2.75"），不是这里重算的 2.7531：
    # 评级当初读的就是那个数，对账要对着同一个数看。
    assert gap.reference_rr == 2.75
    # 触发价那一侧也按**印出来的精度**（`fmt_rr` 两位小数）：重建方案那一侧已同规，
    # 否则会出现"印 1.38 而评级按 1.3814 判"这种读者复核不出来的账。
    assert gap.trigger_rr == 1.38


def _plan(
    *,
    direction: Literal["long", "short"],
    stop: str,
    target: str,
    entry: str,
    rr: str = "2.75",
) -> ExecutionPlan:
    """一个最小方案：只有这条账要读的五个字段。"""
    return ExecutionPlan(
        direction=direction,
        entry_zone=f"{entry} - {entry}",
        entry_price_hint=entry,
        stop_loss=stop,
        invalidation_level=stop,
        targets=[target],
        rr=rr,
        grade="A",
        status="actionable",
    )


def test_a_trigger_beyond_the_invalidation_level_is_not_a_fill() -> None:
    """空方案：触发价已越过失效位（本该"这一单不存在"）——**不许**算出一个漂亮的 rr。

    修账前的实测形状：`abs(90000 − 88000) = 2000`、`abs(70000 − 90000) = 20000` ⇒ rr 10.0、
    评级 A、`downgraded=False`，整条账哑掉。
    """
    plan = _plan(direction="short", stop="88000", target="70000", entry="86000")

    assert (
        execution_plan_trigger_gap(
            plan,
            trigger_price=90000.0,
            directional_alignment=True,
            opposite_flow=False,
            crowding_high=False,
            structure_penalty_steps=0,
        )
        is None
    )


def test_a_long_trigger_below_its_own_stop_is_not_a_fill() -> None:
    """长方案：触发价落在止损之外——不许把一个不存在的成交印成"盈亏比 1.73（评级 B）"。"""
    plan = _plan(direction="long", stop="79413", target="86247", entry="81233")

    assert (
        execution_plan_trigger_gap(
            plan,
            trigger_price=70000.0,
            directional_alignment=True,
            opposite_flow=False,
            crowding_high=False,
            structure_penalty_steps=0,
        )
        is None
    )


def test_a_trigger_inside_the_risk_band_is_still_a_fill() -> None:
    """落在带内的触发价照旧算出账——这条判据不该把正常方案也挡掉。"""
    plan = _plan(direction="long", stop="88", target="110", entry="92", rr="4.50")

    gap = execution_plan_trigger_gap(
        plan,
        trigger_price=96.0,
        directional_alignment=True,
        opposite_flow=False,
        crowding_high=False,
        structure_penalty_steps=0,
    )

    assert gap is not None
    # 风险 8、回报 14 ⇒ rr 1.75，按 2.0/1.5 两条线落 B。
    assert gap.trigger_rr == 1.75
    assert gap.trigger_grade == "B"


def test_a_trigger_at_the_reference_price_is_not_a_downgrade() -> None:
    """触发价就是参考价时两次数一致——这条对账不该对"本来就一致"的方案报警。"""
    gap = execution_plan_trigger_gap(
        _LONG,
        trigger_price=81233.9427,
        directional_alignment=True,
        opposite_flow=False,
        crowding_high=False,
        structure_penalty_steps=0,
    )

    assert gap is not None
    assert gap.downgraded is False


def test_a_missing_trigger_price_is_not_a_guess() -> None:
    """取不到触发价、取不到止损或目标、价格关系不成立时**返回 None**——不猜一个触发价。"""
    assert (
        execution_plan_trigger_gap(
            _LONG,
            trigger_price=None,
            directional_alignment=True,
            opposite_flow=False,
            crowding_high=False,
            structure_penalty_steps=0,
        )
        is None
    )
    stopless = _LONG.model_copy(update={"stop_loss": None, "invalidation_level": None})
    assert (
        execution_plan_trigger_gap(
            stopless,
            trigger_price=82000.0,
            directional_alignment=True,
            opposite_flow=False,
            crowding_high=False,
            structure_penalty_steps=0,
        )
        is None
    )
    targetless = _LONG.model_copy(update={"targets": []})
    assert (
        execution_plan_trigger_gap(
            targetless,
            trigger_price=82000.0,
            directional_alignment=True,
            opposite_flow=False,
            crowding_high=False,
            structure_penalty_steps=0,
        )
        is None
    )
    # 触发价与止损同价 ⇒ 风险为零：那不是"盈亏比无穷大"，是一笔没有风险距离的单子。
    assert (
        execution_plan_trigger_gap(
            _LONG,
            trigger_price=79413.0744,
            directional_alignment=True,
            opposite_flow=False,
            crowding_high=False,
            structure_penalty_steps=0,
        )
        is None
    )


def test_grade_for_rr_is_the_same_thresholds_the_plan_was_graded_with() -> None:
    """复核与评级共用同一组阈值。这条钉的是"改一处、另一处跟着变"。"""
    common = {
        "directional_alignment": True,
        "opposite_flow": False,
        "crowding_high": False,
    }

    assert grade_for_rr(rr=2.75, **common) == "A"
    assert grade_for_rr(rr=1.99, **common) == "B"
    assert grade_for_rr(rr=1.5, **common) == "B"
    assert grade_for_rr(rr=1.49, **common) == "C"
    assert grade_for_rr(rr=MIN_PLAN_RR, **common) == "C"
    assert grade_for_rr(rr=MIN_PLAN_RR - 0.01, **common) == "watch"
    # 三个开关各自能把评级压下来，而**复核读的就是它们**。
    assert grade_for_rr(rr=3.0, **{**common, "directional_alignment": False}) == "B"
    assert grade_for_rr(rr=3.0, **{**common, "opposite_flow": True}) == "C"
    assert grade_for_rr(rr=3.0, **{**common, "crowding_high": True}) == "B"
    assert grade_for_rr(rr=3.0, **{**common, "data_quality_low": True}) == "watch"


def test_alignment_flags_read_the_same_facts_the_grader_did() -> None:
    """`plan_alignment_flags` 是评级与复核共用的那三个开关——只有一个来源。"""
    technical = TechnicalAssessmentBlock.model_construct(
        trend_bias="neutral", momentum_bias="bullish", data_quality="high"
    )
    sentiment = SentimentAssessmentBlock.model_construct(
        flow_confirmation="confirmed_buying",
        crowding_longs_risk="unknown",
        crowding_shorts_risk="unknown",
    )
    windows: Sequence[MultiWindowStructure] = [
        MultiWindowStructure.model_construct(window=50, breakout_state="inside_range")
    ]

    assert plan_alignment_flags(
        direction="long",
        technical_assessment=technical,
        sentiment_assessment=sentiment,
        windows=windows,
    ) == (True, False, False)
    # 空头方向下，"主动买入"这条流就是逆向流：同一个字段、相反的结论。
    assert (
        plan_alignment_flags(
            direction="short",
            technical_assessment=technical,
            sentiment_assessment=sentiment,
            windows=windows,
        )[1]
        is True
    )
