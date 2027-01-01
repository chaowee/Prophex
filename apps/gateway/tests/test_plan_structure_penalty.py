"""结构扣分的三条判据各自触发、且**只降档**。

判据表就这三条（`deterministic/plan_quality.py`）：失效位距离、目标是否落在带内、
最近一条背离是否反对这个方向。每一条都单独能触发，三条一起触发也只降两档——
因为梯子只有 A/B/C 三级，而底线是 C。

"只降档"在这份用例里落成两件事：**降档不改变 `status`**（可执行的那两个方案仍是可执行的，
方向择优读的正是它），**降档不改 `grade` 之外的东西**（价位、rr、目标一个字都不动）。

数值走的是真件：`build_direction_plan` 用建方案时的那条路算，`execution_plans` 用选方案时
那条路算，复核用 `execution_plan_trigger_gap`。三条路读的必须是同一份判据。
"""

from __future__ import annotations

from datetime import datetime, timezone

from prophex_gateway.contracts.generated import (
    DivergenceKind,
    TradeDirection,
)
from prophex_gateway.models.prompting import (
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import ExecutionPlan
from prophex_gateway.models.technical import (
    DivergenceReading,
    MultiWindowStructure,
    NumericIndicator,
    RangeZone,
    SwingPoint,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.constants import DIVERGENCE_OPPOSITION_MAX_AGE_BARS
from prophex_gateway.services.deterministic.plan_family import execution_plans
from prophex_gateway.services.deterministic.plan_quality import (
    STOP_DISTANCE_ATR_BAND,
    downgrade_grade,
    stop_distance_reason,
    target_inside_band_reason,
)
from prophex_gateway.services.deterministic.plans import (
    build_direction_plan,
    execution_plan_trigger_gap,
)
from prophex_gateway.services.technical.divergence import SWING_WINDOW

_BASE = datetime(2026, 5, 1, tzinfo=timezone.utc)

#: 干净的长方案几何：入场取支撑上沿 92、止损落在支撑下沿之外（90 − 2 = 88，风险 4），
#: 最近的候选目标是阻挡带下沿 110（rr 4.5）。ATR 取 5 ⇒ `|92−88| / 5 = 0.80`，
#: 正好是实测那一跑的数（0.80 倍 ATR，落在带内，不扣）。
_SUPPORT = ("90", "92")
_RESISTANCE = ("110", "112")
_ENTRY, _STOP, _TARGET = "92.0000", "88.0000", "110.0000"


def _window(
    *,
    atr: str | None = "5",
    support: tuple[str, str] = _SUPPORT,
    resistance: tuple[str, str] = _RESISTANCE,
    swing_highs: tuple[str, ...] = (),
) -> MultiWindowStructure:
    return MultiWindowStructure(
        window=20,
        role="near",
        support_zone=RangeZone(lower=support[0], upper=support[1]),
        resistance_zone=RangeZone(lower=resistance[0], upper=resistance[1]),
        range_position_pct="50",
        atr=atr,
        volatility_buffer="2",
        breakout_state="inside_range",
        swing_highs=[SwingPoint(index_offset=5, price=price) for price in swing_highs],
        swing_lows=[],
    )


def _facts(
    *,
    window: MultiWindowStructure | None = None,
    price: str = "100",
    divergences: tuple[DivergenceReading, ...] = (),
) -> TechnicalFacts:
    return TechnicalFacts.model_construct(
        symbol="BTCUSDT",
        timeframe="1h",
        generated_at=_BASE,
        price=price,
        atr=NumericIndicator(value="5", previous=None, direction="flat"),
        atr_pct=NumericIndicator(value="0.05", previous=None, direction="flat"),
        multi_window_structure=[window or _window()],
        indicator_readings=[],
        divergence_readings=list(divergences),
    )


def _technical_bias(direction: str) -> TechnicalAssessmentBlock:
    """对齐方向的锚：趋势与动量都指向同一边，于是 rr 够高时评级能到 A。"""
    aligned = "bullish" if direction == "long" else "bearish"
    return TechnicalAssessmentBlock.model_construct(
        trend_bias=aligned,
        momentum_bias=aligned,
        data_quality="high",
        contradictions=[],
    )


def _sentiment_quiet() -> SentimentAssessmentBlock:
    return SentimentAssessmentBlock.model_construct(
        flow_confirmation="mixed",
        crowding_longs_risk="unknown",
        crowding_shorts_risk="unknown",
    )


def _plan(
    direction: TradeDirection = "long", *, facts: TechnicalFacts | None = None
) -> ExecutionPlan:
    return build_direction_plan(
        direction=direction,
        technical_facts=facts or _facts(),
        technical_assessment=_technical_bias(direction),
        sentiment_assessment=_sentiment_quiet(),
    )


def _reading(
    kind: DivergenceKind = "bearish_regular", *, bars_since_right: int = 1
) -> DivergenceReading:
    return DivergenceReading(
        kind=kind,
        indicator="rsi",
        pairing_mode="adjacent",
        swing_window=SWING_WINDOW,
        left_index=5,
        right_index=10,
        left_time=_BASE,
        right_time=_BASE,
        left_price="1",
        right_price="2",
        left_indicator="1",
        right_indicator="0",
        bars_since_right=bars_since_right,
    )


# --- 判据一：失效位距离 --------------------------------------------------------


def test_the_stop_distance_band_is_read_from_the_window_atr() -> None:
    """0.8 倍 ATR 落在带内（实测那一跑就是 0.80）；太近与太远各自给出理由。"""
    low, high = STOP_DISTANCE_ATR_BAND

    assert stop_distance_reason(entry=92.0, stop=88.0, atr=5.0) is None  # 0.80
    assert stop_distance_reason(entry=92.0, stop=88.0, atr=4.0) is None  # 1.00，带内
    tight = stop_distance_reason(entry=92.0, stop=88.0, atr=20.0)  # 0.20
    wide = stop_distance_reason(entry=92.0, stop=88.0, atr=1.0)  # 4.00
    assert tight is not None and "too_tight" in tight
    assert wide is not None and "too_wide" in wide
    assert f"{low:.2f}" not in tight  # 理由里说的是**实测倍数**，不是阈值本身
    assert "0.20atr" in tight and "4.00atr" in wide
    assert high == 3.0


def test_a_missing_atr_is_not_judged() -> None:
    """没有振幅基准就不判——`None` 不是 0，编一个倍数出来比不判更糟。"""
    assert stop_distance_reason(entry=92.0, stop=88.0, atr=None) is None
    assert stop_distance_reason(entry=92.0, stop=88.0, atr=0.0) is None
    assert stop_distance_reason(entry=None, stop=None, atr=5.0) is None


def test_a_distant_stop_downgrades_an_otherwise_clean_plan() -> None:
    """同一个方案，只把 ATR 换成 1（距离 = 4 倍 ATR）就降一档：rr 是止损距离撑出来的。"""
    clean = _plan()
    wide_stop = _plan(facts=_facts(window=_window(atr="1")))

    assert clean.grade == "A" and clean.status == "actionable"
    assert wide_stop.grade == "B"
    assert wide_stop.status == "actionable"
    assert wide_stop.structure_penalty is not None
    assert wide_stop.structure_penalty.action == "downgrade"
    assert wide_stop.structure_penalty.from_grade == "A"
    assert wide_stop.structure_penalty.to_grade == "B"
    assert any(
        r.kind == "stop_distance" and r.side == "too_wide" and r.atr_multiple == "4.00"
        for r in wide_stop.structure_penalty.reasons
    )
    # 降档不改价位与 rr：这一档说的是"这个结构清不清楚"，不是"换个价位"。
    assert (wide_stop.entry_price_hint, wide_stop.stop_loss, wide_stop.rr) == (
        clean.entry_price_hint,
        clean.stop_loss,
        clean.rr,
    )


# --- 判据二：目标落在带内 ------------------------------------------------------


def test_a_target_strictly_inside_the_band_is_a_reason_and_the_edge_is_not() -> None:
    """带内扣、贴边不扣——"第一个结构目标"与"穿过抛压的目标"是两件事。"""
    assert (
        target_inside_band_reason(
            direction="long", target=110.0, band_lower=110.0, band_upper=112.0
        )
        is None
    ), "贴着带的下沿就是第一个结构目标（实测那一跑的形状）"
    assert (
        target_inside_band_reason(
            direction="long", target=112.0, band_lower=110.0, band_upper=112.0
        )
        is None
    )
    assert (
        target_inside_band_reason(
            direction="long", target=113.0, band_lower=110.0, band_upper=112.0
        )
        is None
    ), "带之上是穿过了整条带，不是带内"
    inside = target_inside_band_reason(
        direction="long", target=111.0, band_lower=110.0, band_upper=112.0
    )
    assert inside is not None and "target_inside_resistance_band" in inside
    short_side = target_inside_band_reason(
        direction="short", target=91.0, band_lower=90.0, band_upper=92.0
    )
    assert short_side is not None and "target_inside_support_band" in short_side
    micro_price = target_inside_band_reason(
        direction="long", target=0.00001234, band_lower=0.00001100, band_upper=0.00001400
    )
    assert micro_price is not None and "0.00001234" in micro_price


def test_a_target_inside_the_band_downgrades_the_plan_that_aims_at_it() -> None:
    """价格正处在一条宽阻挡带里时，最近的候选目标是带内的一个摆动高点——那种目标扣一档。

    几何：入场 92，阻挡带 88–120（价格在带内），带下沿 88 低于入场因此不是候选，
    于是最近的候选是带内的摆动高点 100（rr 2.0）。这是"带内目标"唯一能构成最近目标的形状。
    """
    facts = _facts(window=_window(resistance=("88", "120"), swing_highs=("100",)))
    plan = _plan(facts=facts)

    assert plan.targets == ["100.0000"]
    assert plan.grade == "B", "rr 2.0 本来能拿 A（实测这一格），带内目标降一档"
    assert plan.status == "actionable"
    assert plan.structure_penalty is not None
    assert any(
        r.kind == "target_inside_band" and r.side == "resistance"
        for r in plan.structure_penalty.reasons
    )


# --- 判据三：背离反对这个方向 ---------------------------------------------------


def test_an_opposing_divergence_inside_the_freshness_window_downgrades() -> None:
    """顶背离反对做多：时效内降一档，出时效只剩历史背景。"""
    fresh = _plan(
        facts=_facts(divergences=(_reading(bars_since_right=DIVERGENCE_OPPOSITION_MAX_AGE_BARS),))
    )
    stale = _plan(
        facts=_facts(
            divergences=(_reading(bars_since_right=DIVERGENCE_OPPOSITION_MAX_AGE_BARS + 1),)
        )
    )

    assert fresh.grade == "B"
    assert fresh.structure_penalty is not None
    assert any(
        r.kind == "divergence_opposes_direction"
        and r.divergence_kind == "bearish_regular"
        and r.indicator == "rsi"
        for r in fresh.structure_penalty.reasons
    )
    assert stale.grade == "A"
    assert stale.structure_penalty is None


def test_a_divergence_pointing_the_same_way_does_not_touch_the_other_plan() -> None:
    """顶背离只反对做多：那一刻的空方案一个字都不该动——判据按**方案自己的**方向读。"""
    facts = _facts(divergences=(_reading("bearish_regular"),))
    long_plan = _plan("long", facts=facts)
    short_plan = _plan("short", facts=facts)

    assert long_plan.grade == "B"
    assert "divergence" not in (short_plan.rationale or "")


# --- 只降档 -------------------------------------------------------------------


def test_the_ladder_stops_at_c_and_never_reaches_watch() -> None:
    """底线是 C：`watch` 是"这一跑没有可执行方案"这个结论，不是一次评级修正。"""
    assert downgrade_grade("A", 1) == "B"
    assert downgrade_grade("A", 2) == "C"
    assert downgrade_grade("A", 3) == "C"
    assert downgrade_grade("B", 1) == "C"
    assert downgrade_grade("C", 1) == "C"
    assert downgrade_grade("watch", 1) == "watch"
    assert downgrade_grade("A", 0) == "A"


def test_all_three_judges_fire_together_and_still_leave_a_candidate() -> None:
    """三条全中：A 降到底（C）仍是可执行方案——**候选集合不变**，方向择优照旧读得到它。"""
    facts = _facts(
        window=_window(
            atr="1",  # 4 倍 ATR：太远
            resistance=("88", "120"),
            swing_highs=("100",),  # 带内目标
        ),
        divergences=(_reading("bearish_regular"),),
    )
    plans = execution_plans(
        technical_facts=facts,
        technical_assessment=_technical_bias("long"),
        sentiment_assessment=_sentiment_quiet(),
    )

    long_plan = plans.long_plan
    assert long_plan is not None
    assert long_plan.grade == "C", "A 降两档即到底，第三条判据不把它踢出候选"
    assert long_plan.status == "actionable"
    assert plans.selected_direction == "long"
    # 理由三条都留了痕：降档是可复核的，不是"神秘地低了一档"。
    assert long_plan.structure_penalty is not None
    reason_kinds = {r.kind for r in long_plan.structure_penalty.reasons}
    assert {"stop_distance", "target_inside_band", "divergence_opposes_direction"} <= reason_kinds


def test_the_penalty_reaches_the_all_personas_channel_for_the_selected_plan_only() -> None:
    """扣分理由进 `contradictions`（所有角色都读的那层），但只记**被选中**的那个方案。"""
    facts = _facts(
        window=_window(atr="1"),
        divergences=(_reading("bearish_regular"),),
    )
    technical = _technical_bias("long")
    plans = execution_plans(
        technical_facts=facts,
        technical_assessment=technical,
        sentiment_assessment=_sentiment_quiet(),
    )

    assert plans.selected_direction == "long"
    assert any("too_wide" in item for item in technical.contradictions)
    assert any("divergence_opposes_plan_direction" in item for item in technical.contradictions)
    assert all("short" not in item for item in technical.contradictions)
    # 同一条只记一次：背离那句以前在 `compute` 里也记过一遍。
    assert len(technical.contradictions) == len(set(technical.contradictions))


# --- 与触发价复核共用同一个扣分 ------------------------------------------------


def test_the_trigger_reconciliation_carries_the_same_penalty_on_both_sides() -> None:
    """报告里印的是降档后的评级，复核读的必须是**那一个数**；而带扣分的那一侧真的低一档。

    夹具的触发价特意取在 **B 档**（风险 8.46、回报 13.54 ⇒ rr 1.60），这样才能看出那一档
    扣分：此前这条用例的触发价落在 watch 档，而 `downgrade_grade("watch", n) == "watch"`，
    于是末一条断言恒真——把 `structure_penalty_steps` 整套丢掉它也不会红。
    """
    plan = ExecutionPlan(
        direction="long",
        entry_zone="90.0000 - 92.0000",
        entry_price_hint="92.0000",
        stop_loss="88.0000",
        invalidation_level="88.0000",
        targets=["110.0000"],
        rr="4.50",
        grade="B",  # 已被结构扣分降过一档
        status="actionable",
    )
    common = {"directional_alignment": True, "opposite_flow": False, "crowding_high": False}

    penalized = execution_plan_trigger_gap(
        plan, trigger_price=96.46, structure_penalty_steps=1, **common
    )
    unpenalized = execution_plan_trigger_gap(
        plan, trigger_price=96.46, structure_penalty_steps=0, **common
    )

    assert penalized is not None and unpenalized is not None
    # 两侧的参考价评级都读**印着的那一档**（"B"），所以不带扣分时它并不等于"重算出来的 A"。
    assert penalized.reference_grade == "B" and unpenalized.reference_grade == "B"
    assert round(unpenalized.trigger_rr, 2) == 1.60
    assert unpenalized.trigger_grade == "B", "不带扣分：触发价上本来还能站住 B"
    assert penalized.trigger_grade == "C", "带一档扣分：同一个触发价掉到 C"
