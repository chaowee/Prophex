from __future__ import annotations

from typing import Any

from prophex_gateway.contracts.generated import DirectionalBias, EmaTopology
from prophex_gateway.models.prompting import DeterministicAnalysisBundle
from prophex_gateway.models.technical import DerivativeMarketContext, TechnicalFacts
from prophex_gateway.services.deterministic.values import to_float
from prophex_gateway.services.market.market_sentiment import FLOW_HIGH_PCT, FLOW_LOW_PCT


def ema_stack_topology(ema_stack: str) -> EmaTopology:
    """把均线排列描述串收敛为语义枚举。"""
    lowered = ema_stack.lower()
    if "多头排列" in ema_stack or "stacked_up" in lowered or "bullish" in lowered:
        return "bullish"
    if "空头排列" in ema_stack or "stacked_down" in lowered or "bearish" in lowered:
        return "bearish"
    return "mixed"


def facts_trend_topology(facts: TechnicalFacts) -> EmaTopology:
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


def sentiment_bias(context: DerivativeMarketContext) -> DirectionalBias:
    # 直接透传 snapshot.sentiment_direction，不做 Python 层方向投票判定；
    # 方向判定由 LLM 基于 sentiment_context 独立完成。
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
