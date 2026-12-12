"""确定性层的结构读数与情绪读取：EMA 排列解析、市场状态摘要、关键位、情绪/持仓/资金流读数。

方案那一族（建多空方案、评级、结构扣分、触发价复核）住 `plans.py`；数值读法住 `values.py`。
"""

from __future__ import annotations

from typing import Any, Literal

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.prompting import DeterministicAnalysisBundle
from prophex_gateway.models.reports import ExecutionPlan, ExecutionPlans, StructuredLevels
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    SentimentDirection,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic import price_volume as _price_volume
from prophex_gateway.services.deterministic.constants import GRADE_RANK
from prophex_gateway.services.deterministic.plans import (
    plan_awaits_trigger,
    plan_stop_level,
)
from prophex_gateway.services.deterministic.values import to_float
from prophex_gateway.services.market.market_sentiment import FLOW_HIGH_PCT, FLOW_LOW_PCT

build_price_action = _price_volume.build_price_action
build_volume_profile = _price_volume.build_volume_profile
taker_flow_reading = _price_volume.taker_flow_reading
avg_trade_size_reading = _price_volume.avg_trade_size_reading


def ema_stack_topology(ema_stack: str) -> Literal["bullish", "bearish", "mixed"]:
    """把均线排列描述串收敛为语义枚举。"""
    lowered = ema_stack.lower()
    if "多头排列" in ema_stack or "stacked_up" in lowered or "bullish" in lowered:
        return "bullish"
    if "空头排列" in ema_stack or "stacked_down" in lowered or "bearish" in lowered:
        return "bearish"
    return "mixed"


def facts_trend_topology(facts: TechnicalFacts) -> Literal["bullish", "bearish", "mixed"]:
    """从本次激活的趋势指标读数推导趋势拓扑；若处于裸 K 或长均线预热不足，回退至价格摆动结构。"""
    bullish_votes = 0
    bearish_votes = 0
    has_trend_reading = False

    for reading in facts.indicator_readings:
        if not reading.available:
            continue
        if reading.type in {"ema", "ma"}:
            has_trend_reading = True
            if reading.fan is not None and reading.fan.available:
                if reading.fan.order == "stacked_up":
                    bullish_votes += 2
                    continue
                if reading.fan.order == "stacked_down":
                    bearish_votes += 2
                    continue
                # 多均线簇中仅最快线短暂回踩，中慢速主干仍严格同向排列时保留主干方向票
                if len(reading.lines) >= 3:
                    backbone = [to_float(line.value) for line in reading.lines[1:]]
                    if all(v is not None for v in backbone):
                        vals = [float(v) for v in backbone if v is not None]
                        slowest_side = reading.lines[-1].price_vs_line
                        if (
                            all(vals[i] > vals[i + 1] for i in range(len(vals) - 1))
                            and slowest_side == "above"
                        ):
                            bullish_votes += 1
                            continue
                        if (
                            all(vals[i] < vals[i + 1] for i in range(len(vals) - 1))
                            and slowest_side == "below"
                        ):
                            bearish_votes += 1
                            continue
                continue
            stack_vote = ema_stack_topology(reading.summary)
            if stack_vote == "bullish" or reading.bias == "bullish":
                bullish_votes += 1
            elif stack_vote == "bearish" or reading.bias == "bearish":
                bearish_votes += 1
        elif reading.type in {"superTrend", "sar", "ichimoku", "vwap", "bbi", "sma", "trix", "dma"}:
            has_trend_reading = True
            if reading.bias == "bullish":
                bullish_votes += 1
            elif reading.bias == "bearish":
                bearish_votes += 1
        elif reading.type == "dmi" and reading.adx_strength_state in {"strong", "very_strong"}:
            has_trend_reading = True
            if reading.bias == "bullish":
                bullish_votes += 1
            elif reading.bias == "bearish":
                bearish_votes += 1

    if has_trend_reading:
        if bullish_votes > bearish_votes:
            return "bullish"
        if bearish_votes > bullish_votes:
            return "bearish"
        return "mixed"

    state_code = facts.structure_context.state_code
    if state_code in {"rising_structure", "breakout_attempt"}:
        return "bullish"
    if state_code in {"falling_structure", "breakdown_attempt"}:
        return "bearish"
    return "mixed"


def build_market_regime_summary(analysis: DeterministicAnalysisBundle) -> dict[str, Any]:
    technical = analysis.technical_assessment
    sentiment = analysis.sentiment_assessment
    trend_momentum_aligned = (
        technical.trend_bias in ("bullish", "bearish")
        and technical.momentum_bias == technical.trend_bias
    )
    regime = (
        "trending"
        if trend_momentum_aligned
        else "extreme"
        if technical.volatility_regime == "expanded"
        else "ranging"
    )
    return {
        "trend_regime": technical.trend_bias,
        "momentum_regime": technical.momentum_bias,
        "structure_state": technical.structure_state,
        "volatility_regime": technical.volatility_regime,
        "breakout_validity": technical.breakout_validity,
        # 分侧读数：没有参考的那一侧给 null——它不是一次读数。
        "higher_timeframe_alignment": technical.timeframe_alignment.higher.alignment
        if technical.timeframe_alignment.higher.detail
        else None,
        "lower_timeframe_alignment": technical.timeframe_alignment.lower.alignment
        if technical.timeframe_alignment.lower.detail
        else None,
        "sentiment_direction": sentiment.sentiment_bias,
        # 拥挤两格并列：多头拥挤与空头拥挤各说各的——同一个自分位，
        # "p≤5 与 p=50 同报 low"那种塌陷从此不存在。
        "crowding_longs_risk": sentiment.crowding_longs_risk,
        "crowding_shorts_risk": sentiment.crowding_shorts_risk,
        "flow_confirmation": sentiment.flow_confirmation,
        "data_quality": {
            "technical": technical.data_quality,
            "sentiment": sentiment.data_quality,
        },
        "regime_classification": regime,
    }


def structured_levels(
    technical_facts: TechnicalFacts,
    execution_plans: ExecutionPlans | None = None,
    *,
    trend_bias: str = "neutral",
    output_language: str = "zh-CN",
) -> StructuredLevels:
    selected_plan = selected_execution_plan(execution_plans)
    if selected_plan is not None:
        return structured_levels_for_plan(technical_facts, selected_plan)
    structure = technical_facts.structure_context
    english = normalize_output_language(output_language) == "en-US"
    # 无方案时的兜底**按方向取**：恒取 `support.lower` 当失效位、`resistance.lower`
    # 当目标——对多头对、对空头完全反（空头的失效在上方、目标在下方）。同一份提示词里
    # 技术评估那一段按方向取，"关键价位"这一格必须与它同向——各取各的会给出两个相反的失效位。
    target_level: str | None
    target_basis: str | None
    if trend_bias == "bearish":
        observation_zone = f"{structure.resistance_zone.lower} - {structure.resistance_zone.upper}"
        invalidation_level = structure.resistance_zone.upper
        target_level = structure.support_zone.upper
        if english:
            observation_basis = "Resistance zone from structure_context.resistance_zone"
            observation_role = (
                "Resistance zone (watch for confirmation signals as price approaches)"
            )
            invalidation_basis = "Invalidation level from structure.resistance_zone.upper (bearish: reclaimed above invalidates)"
            invalidation_role = "A close above this level invalidates the current bearish structure"
            target_basis = (
                "Target level from structure.support_zone.upper (bearish: near support edge)"
            )
        else:
            observation_basis = "阻力区来自结构分析中的 resistance_zone 范围"
            observation_role = "阻力区（价格接近此处时观察是否出现确认信号）"
            invalidation_basis = "失效位来自 structure.resistance_zone.upper（空头：站上即作废）"
            invalidation_role = "如果价格站上此位，则当前分析结构失效"
            target_basis = "目标位来自 structure.support_zone.upper（空头：下方支撑近沿）"
    else:
        observation_zone = f"{structure.support_zone.lower} - {structure.support_zone.upper}"
        invalidation_level = structure.support_zone.lower
        target_level = structure.resistance_zone.lower
        if english:
            observation_basis = "Support zone from structure_context.support_zone"
            observation_role = "Support zone (watch for confirmation signals as price approaches)"
            invalidation_basis = "Invalidation level from structure.support_zone.lower"
            invalidation_role = "A break below this level invalidates the current structure"
            target_basis = "Target level from structure.resistance_zone.lower"
        else:
            observation_basis = "支撑区来自结构分析中的 support_zone 范围"
            observation_role = "支撑区（价格接近此处时观察是否出现确认信号）"
            invalidation_basis = "失效位来自 structure.support_zone.lower"
            invalidation_role = "如果价格跌破此位，则当前分析结构失效"
            target_basis = "目标位来自 structure.resistance_zone.lower"
    close_price = to_float(technical_facts.price)
    target_val = to_float(target_level or "")
    if close_price is not None and target_val is not None:
        crossed_target = (
            close_price <= target_val if trend_bias == "bearish" else close_price >= target_val
        )
        if crossed_target:
            target_level = None
            target_basis = None
    return StructuredLevels(
        observation_zone=observation_zone,
        invalidation_level=invalidation_level,
        target_level=target_level,
        entry_hint=None,
        observation_zone_basis=observation_basis,
        observation_zone_role=observation_role,
        invalidation_level_basis=invalidation_basis,
        invalidation_level_role=invalidation_role,
        target_level_basis=target_basis,
        target_level_role=(
            None
            if target_level is None
            else (
                "Zone price may reach if the trend continues"
                if english
                else "如果趋势延续，价格有望到达此区域"
            )
        ),
        entry_hint_basis=None,
        entry_hint_role=None,
    )


#: 结构价位与**选定方案同源**的 basis 哨兵：前端 `report-plan-block.tsx` 按**串相等**
#: 识别"这一格来自方案派生"，从而隐藏与方案块重复的行。改名前先同步前端那两个比较——
#: `gate:contract` 的对账测试两侧都看着（单源声明在这里，前端那份只是镜像）。
OBSERVATION_ZONE_PLAN_BASIS = "execution_plan.entry_zone"
INVALIDATION_LEVEL_PLAN_BASIS = "execution_plan.invalidation_level"


def structured_levels_for_plan(
    technical_facts: TechnicalFacts,
    plan: ExecutionPlan,
) -> StructuredLevels:
    """把一张**指定的**方案翻成结构化价位。

    Judge 选中趋势/回抽/失败反转后，4 个价位必须来自**那一张**，而不是再按"最佳可执行"
    重选一遍——否则报告卡片写趋势目标，结构化价位还停在区间方案上。
    """
    setup = plan.setup or "range_reversion"
    awaiting_trigger = plan_awaits_trigger(plan)
    # 目标地图的 TP1 落到 `selected_target` 之后，结构化价位必须跟着**那一档**走；
    # 读不到才退第一目标。
    selected_target = plan.selected_target
    target_level = selected_target or (plan.targets[0] if plan.targets else None)
    if awaiting_trigger:
        # 没有成交价：这些价位是条件单的观察/结构读数，不是一笔已成立交易的入场/止损/目标。
        observation_role = f"{plan.direction} conditional observation zone ({setup})"
        invalidation_role = (
            "provisional setup invalidation; the trade stop is set from the "
            "retest/failure extreme after trigger"
        )
        target_role = "first structural target of the conditional setup (not an execution fill)"
        entry_role = (
            "conditional observation price; no risk/reward is computed before the "
            "trigger is confirmed"
        )
    else:
        observation_role = f"{plan.direction} entry observation zone ({setup})"
        invalidation_role = "current setup is invalid after this level breaks"
        target_role = (
            "first structural target (TP1)"
            if selected_target
            else "first target of the selected plan"
        )
        entry_role = "reference price used for risk/reward calculation"
    return StructuredLevels(
        observation_zone=plan.entry_zone,
        invalidation_level=plan_stop_level(plan),
        target_level=target_level,
        entry_hint=plan.entry_price_hint,
        observation_zone_basis=OBSERVATION_ZONE_PLAN_BASIS,
        observation_zone_role=observation_role,
        invalidation_level_basis=INVALIDATION_LEVEL_PLAN_BASIS,
        invalidation_level_role=invalidation_role,
        target_level_basis=(
            "execution_plan.selected_target (plan_map.tp1)"
            if selected_target
            else f"execution_plan.targets[0] ({setup})"
        ),
        target_level_role=target_role,
        entry_hint_basis="execution_plan.entry_price_hint",
        entry_hint_role=entry_role,
    )


def selected_execution_plan(execution_plans: ExecutionPlans | None) -> ExecutionPlan | None:
    """报告此刻读哪一张激活方案：Judge 选了按 id 取，方向为中性时无激活方案。"""
    if execution_plans is None:
        return None
    if execution_plans.selected_plan:
        for slot in (execution_plans.long_plan, execution_plans.short_plan):
            if slot is not None and slot.plan_id == execution_plans.selected_plan:
                return slot
        return next(
            (
                plan
                for plan in execution_plans.candidates
                if plan.plan_id == execution_plans.selected_plan
            ),
            None,
        )
    if execution_plans.selected_direction == "neutral":
        return None
    chosen = {
        "long": execution_plans.long_plan,
        "short": execution_plans.short_plan,
    }.get(execution_plans.selected_direction)
    if chosen is not None and chosen.status == "actionable":
        return chosen
    actionable = [
        plan
        for plan in (execution_plans.long_plan, execution_plans.short_plan)
        if plan is not None and plan.status == "actionable"
    ]
    if not actionable:
        return None
    return sorted(
        actionable,
        key=lambda plan: (GRADE_RANK.get(plan.grade, 99), -(float(plan.rr or 0))),
    )[0]


# ── 输入可用性与时效**已拆档**：`data_profile.py` ──
# `list_{available,missing}_{tech,sentiment}_sources`、`calc_freshness`、`calc_coverage_end`、
# `calc_context_freshness` 与 `_snapshot_coverage_boundary` 住在那份模块里。


# ── price_action + volume_profile (Layer 0-3 fact extraction) ──


def sentiment_bias(context: DerivativeMarketContext) -> SentimentDirection:
    # 直接透传 snapshot.sentiment_direction，不做 Python 层方向投票判定
    # 方向判定应由 LLM 基于 sentiment_context 独立完成
    #
    # 这里原先还有一句 `if context.sentiment_direction in ("bullish", "bearish", "neutral")`：
    # `DerivativeMarketContext` 是 `extra="forbid"` 而这一格本来就被校验成 `SentimentDirection`，
    # 于是那个判据**永真**、兜底那支**永不到达**，还把返回值擦成 `str`、逼调用方用 `cast` 要回类型。
    return context.sentiment_direction


def price_oi_state(context: DerivativeMarketContext) -> str:
    """确定性层**不做**价格×持仓的四象限判定——这一格恒为 honest 的 `insufficient`。

    判定归 Sentiment 角色的 LLM：它看见 `sentiment_context.price_oi_interaction`
    里逐窗口配对的价格与 OI 变化，判定结果经 `pop_normalizer` 的枚举校验与证据交叉核对后
    随报告落库。确定性评估跑在角色之前，手里没有（也不该有）判定结果。
    """
    del context  # 答案与输入无关，但签名要跟 assessments 的调用点对齐。
    return "insufficient"


def flow_confirmation(context: DerivativeMarketContext) -> str:
    """资金流确认优先读 taker(1h) 自身分位（≥30 根）；短历史新币回退固定阈值。"""
    pct_value = to_float(context.taker_buy_sell_ratio_1h_window_percentile)
    if pct_value is not None:
        if pct_value >= FLOW_HIGH_PCT:
            return "confirmed_buying"
        if pct_value <= FLOW_LOW_PCT:
            return "confirmed_selling"
        return "mixed"
    if context.crowding_basis == "fixed_threshold_fallback":
        ratio = to_float(context.taker_buy_sell_ratio_1h)
        if ratio is not None:
            if ratio >= 1.25:
                return "confirmed_buying"
            if ratio <= 0.80:
                return "confirmed_selling"
            return "mixed"
    return "unavailable"
