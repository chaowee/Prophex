"""Signal basis copy in the task's output language.

The Chinese strings are the existing production wording; the English strings are the
same readings for en-US reports. Keeping them in one module avoids scattering language
branches through the signal builders.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.technical import IndicatorReading

_CJK_RE = re.compile(r"[\u3400-\u9fff]")


def _english(language: str) -> bool:
    return normalize_output_language(language) == "en-US"


def ema_stack_basis(
    language: str,
    topology: str,
    fallback: str,
    *,
    label: str | None = None,
    params: Sequence[int | float] | None = None,
) -> str:
    if not _english(language):
        return fallback
    name = label or "EMA"
    ordered = sorted(int(val) for val in params) if params else []
    if topology == "bullish":
        order_part = f" ({'>'.join(str(p) for p in ordered)})" if len(ordered) >= 2 else ""
        return (
            f"{name} bullish stack{order_part}. Key: longer averages serve as dynamic support "
            "references on pullbacks; widening spacing signals trend acceleration, narrowing signals deceleration"
        )
    if topology == "bearish":
        order_part = f" ({'<'.join(str(p) for p in ordered)})" if len(ordered) >= 2 else ""
        return (
            f"{name} bearish stack{order_part}. Key: longer averages serve as dynamic resistance "
            "references on rebounds; widening spacing signals trend acceleration, narrowing signals deceleration"
        )
    return (
        f"{name} mixed stack; averages are crossing or tangled. Key: a mixed stack means "
        "the trend structure is unclear; watch for a clean stack to return"
    )


def ema_stack_unavailable(language: str) -> str:
    if not _english(language):
        return "EMA 数据不足，未计算排列结构。关键提醒：不由此推断趋势状态"
    return (
        "Insufficient EMA data; the stack was not calculated. Key: do not infer a "
        "trend state from this"
    )


def structure_basis(language: str, state_code: str, fallback: str) -> str:
    if not _english(language):
        return fallback
    labels = {
        "breakout_attempt": "Breakout attempt",
        "breakdown_attempt": "Breakdown attempt",
        "compression": "Compression",
        "rising_structure": "Rising structure",
        "falling_structure": "Falling structure",
        "transition": "Transition",
        "range": "Range",
        "unknown": "Structure state unknown",
    }
    return labels.get(state_code, "Structure state unknown")


def deterministic_judgement(language: str) -> str:
    return "Deterministic system judgement" if _english(language) else "系统确定性判断"


def price_vs_ema_basis(language: str, position: str, anchor_label: str = "EMA200") -> str:
    if not _english(language):
        return f"{anchor_label} { {'above': '上方', 'below': '下方', 'at': '贴合'}[position] }"
    return f"Price { {'above': 'above', 'below': 'below', 'at': 'at'}[position] } {anchor_label}"


def macd_cross_basis(language: str, cross: str, *, counter_zero_axis: bool = False) -> str:
    if _english(language):
        if counter_zero_axis:
            return (
                "Sub-zero rebound golden cross (weak counter-trend)"
                if cross == "bullish_cross"
                else "Above-zero pullback death cross (weak counter-trend)"
            )
        return "Golden cross" if cross == "bullish_cross" else "Death cross"
    if counter_zero_axis:
        return "零轴下方弱反抽金叉" if cross == "bullish_cross" else "零轴上方回调死叉"
    return "金叉" if cross == "bullish_cross" else "死叉"


def macd_histogram_basis(language: str, positive: bool) -> str:
    if _english(language):
        return "Histogram positive" if positive else "Histogram negative"
    return "柱为正" if positive else "柱为负"


def adx_basis(language: str, very_strong: bool, bullish: bool) -> str:
    if _english(language):
        return (
            f"Trend strength {'high' if very_strong else 'moderate'}, "
            f"direction {'bullish' if bullish else 'bearish'}"
        )
    return f"趋势强度{'高' if very_strong else '中等'}，方向{'多头' if bullish else '空头'}"


def adx_weak_basis(language: str) -> str:
    return "Trend strength insufficient" if _english(language) else "趋势强度不足"


def rsi_zone_basis(language: str, zone: str) -> str:
    if _english(language):
        return {
            "overbought": "Overbought in range or with divergence: watch for mean reversion",
            "overbought_trend": "Overbought in uptrend: strong momentum continuation (avoid chasing highs)",
            "oversold": "Oversold in range or with divergence: watch for rebound",
            "oversold_trend": "Oversold in downtrend: strong bearish momentum (avoid premature bottom-fishing)",
            "upper_neutral": "Neutral, upper half",
            "lower_neutral": "Neutral, lower half",
            "mid_neutral": "Neutral range",
        }[zone]
    return {
        "overbought": "超买（震荡或伴背离，关注回归）",
        "overbought_trend": "超买区顺势强动量（勿追涨，防回踩）",
        "oversold": "超卖（震荡或伴背离，关注反弹）",
        "oversold_trend": "超卖区顺势强空头动量（勿盲目抄底）",
        "upper_neutral": "中性偏强",
        "lower_neutral": "中性偏弱",
        "mid_neutral": "中性区间",
    }[zone]


def indicator_reading_basis(language: str, zh_summary: str, en_summary: str) -> str:
    return en_summary if _english(language) else zh_summary


def trailing_trend_signal_basis(language: str, reading: IndicatorReading) -> str:
    if not _english(language):
        return reading.summary
    if reading.summary and not _CJK_RE.search(reading.summary):
        return reading.summary
    state_labels = {
        "bullish_trend": "bullish trailing support below price",
        "bearish_trend": "bearish trailing resistance above price",
        "above_cloud": "price above cloud",
        "below_cloud": "price below cloud",
        "inside_cloud": "price inside cloud",
    }
    desc = state_labels.get(reading.state, f"{reading.bias} trend")
    if reading.bars_since_event is not None:
        unit = "bar" if reading.bars_since_event == 1 else "bars"
        return f"{reading.label}: {desc} ({reading.bars_since_event} {unit})"
    return f"{reading.label}: {desc}"


def cvd_signal_basis(language: str, reading: IndicatorReading, ratio_value: str | None) -> str:
    if not _english(language):
        return reading.summary
    if reading.summary and not _CJK_RE.search(reading.summary):
        return reading.summary
    state_labels = {
        "aggressive_buying": "aggressive buying",
        "aggressive_selling": "aggressive selling",
        "bullish_absorption": "bullish passive absorption",
        "bearish_absorption": "bearish passive absorption",
        "balanced": "balanced flow",
    }
    desc = state_labels.get(reading.state, reading.bias)
    if ratio_value:
        return f"CVD net flow ratio {ratio_value}: {desc}"
    return f"CVD net flow: {desc}"


def kdj_basis(language: str, relation: str) -> str:
    if _english(language):
        return {
            "above": "K/D: K above D",
            "below": "K/D: K below D",
            "equal": "K/D: K=D",
        }[relation]
    return {
        "above": "K/D 关系：K 高于 D",
        "below": "K/D 关系：K 低于 D",
        "equal": "K/D 关系：K=D",
    }[relation]


def cci_basis(language: str, zone: str) -> str:
    if _english(language):
        return {
            "above": "Above +100 (bullish zone)",
            "below": "Below -100 (bearish zone)",
            "inside": "Inside the ±100 band",
        }[zone]
    return {
        "above": "高于 +100（看涨区）",
        "below": "低于 -100（看跌区）",
        "inside": "±100 区间内",
    }[zone]


def range_position_basis(language: str, count: int, position: str) -> str:
    if _english(language):
        return (
            f"Full sample of {count} bars: "
            + {
                "high": "price is in the upper range, near resistance",
                "high_trend": "price sits in the upper percentile within an active trend (spatial coordinate only)",
                "low": "price is in the lower range, near support",
                "low_trend": "price sits in the lower percentile within an active trend (not a bottom-fishing signal)",
                "middle": "price is in the middle of the range",
            }[position]
        )
    return (
        f"全样本 {count} 根："
        + {
            "high": "价格处于区间高位，贴近阻力",
            "high_trend": "单边趋势中处于样本高位分位（仅作空间坐标）",
            "low": "价格处于区间低位，贴近支撑",
            "low_trend": "单边趋势中处于样本低位分位（不作逆势抄底信号）",
            "middle": "价格处于区间中部",
        }[position]
    )


def obv_basis(language: str, rising: bool) -> str:
    if _english(language):
        return "Rising versus the previous value" if rising else "Falling versus the previous value"
    return f"较前值{'上行' if rising else '下行'}"


def volume_confirmation_basis(language: str, bullish: bool) -> str:
    if _english(language):
        return f"Aligned with the {'bullish' if bullish else 'bearish'} direction"
    return f"与{'多头' if bullish else '空头'}方向一致"


def funding_basis(language: str, positive: bool) -> str:
    if _english(language):
        return (
            "Longs pay (absolute reading, no self percentile)"
            if positive
            else ("Shorts pay (absolute reading, no self percentile)")
        )
    return "多头付费（绝对读数，无自身分位）" if positive else "空头付费（绝对读数，无自身分位）"


def flow_basis(language: str, percentile: float, bullish: bool) -> str:
    side = (
        "taker buying dominates (near the crowded high)"
        if bullish
        else "taker selling pressure (near the crowded low)"
    )
    if _english(language):
        return f"Taker buy/sell ratio (1h) self percentile p{percentile:.0f}: {side}"
    side_zh = "主动买盘占优（接近拥挤高点）" if bullish else "主动卖压（接近拥挤低点）"
    return f"主动买卖比(1h)自身分位 p{percentile:.0f}：{side_zh}"


def crowding_basis(
    language: str,
    ratio: str | None,
    percentile: float | None,
    high: float,
    low: float,
    regime: str,
    crowded_longs: bool,
) -> str:
    percentile_text = "?" if percentile is None else f"{percentile:.0f}"
    if _english(language):
        regime_text = {
            "high": "high volatility",
            "normal": "normal volatility",
            "low": "low volatility",
        }.get(regime, "volatility undetermined")
        side = (
            "longs crowded, watch for reversal"
            if crowded_longs
            else ("shorts crowded, watch for reversal")
        )
        return (
            f"Market-wide long/short ratio {ratio} "
            f"(self percentile p{percentile_text}; {regime_text} thresholds p{high}/p{low}): {side}"
        )
    regime_zh = {"high": "高波动", "normal": "常态波动", "low": "低波动"}.get(regime, "波动未定")
    crowded_zh = "多头拥挤，注意反向" if crowded_longs else "空头拥挤，注意反向"
    return (
        f"全市场多空比 {ratio}"
        f"（自身分位 p{percentile_text}；{regime_zh}阈值 p{high}/p{low}）：{crowded_zh}"
    )


def direction_label(language: str, direction: str) -> str:
    if _english(language):
        return {"bullish": "bullish", "bearish": "bearish", "neutral": "neutral"}.get(
            direction, direction
        )
    return {"bullish": "多头", "bearish": "空头", "neutral": "中性"}.get(direction, direction)


def sentiment_direction_basis(language: str, direction: str, capped: bool) -> str:
    if _english(language):
        suffix = " (crowding reversal cap)" if capped else ""
        return f"Overall sentiment direction: {direction_label(language, direction)}{suffix}"
    suffix = "（拥挤反向约束）" if capped else ""
    return f"综合情绪方向：{direction_label(language, direction)}{suffix}"


def coin_oi_regime_basis(
    language: str, state: str, horizon: str, price_chg: float, coin_chg: float
) -> str:
    if _english(language):
        label = {
            "long_buildup": "fresh long buildup",
            "short_buildup": "fresh short buildup",
            "short_covering": "short covering",
            "long_liquidation": "long liquidation",
        }.get(state, state)
        return (
            f"Coin-denominated OI ({horizon}) {coin_chg:+.2f}% vs price {price_chg:+.2f}%: {label}"
        )
    label_zh = {
        "long_buildup": "多头主动建仓",
        "short_buildup": "空头主动建仓",
        "short_covering": "空头止损回补",
        "long_liquidation": "多头被动出清",
    }.get(state, state)
    return f"币本位持仓({horizon}) {coin_chg:+.2f}% 配对价格 {price_chg:+.2f}%：{label_zh}"


def spot_perp_flow_basis(
    language: str,
    state: str,
    spot_ratio: str | None,
    perp_ratio: str | None,
    vol_ratio: str | None,
) -> str:
    vol_note_en = f", spot/perp vol {vol_ratio}" if vol_ratio else ""
    vol_note_zh = f"，现/期量比 {vol_ratio}" if vol_ratio else ""
    if _english(language):
        desc = {
            "spot_leading_buy": "spot taker buying leads perp (genuine accumulation)",
            "aligned_buy": "spot and perp taker buying aligned",
            "spot_leading_sell": "spot taker selling leads perp (spot distribution)",
            "aligned_sell": "spot and perp taker selling aligned",
            "perp_leverage_buy": "perp-only aggressive buying without spot follow-through",
            "perp_leverage_sell": "perp-only aggressive selling while spot holds steady",
        }.get(state, state)
        return (
            f"Spot buy share {spot_ratio or '--'} vs perp {perp_ratio or '--'}{vol_note_en}: {desc}"
        )
    desc_zh = {
        "spot_leading_buy": "现货主动买盘领跑永续（真现货吸筹）",
        "aligned_buy": "期现主动买盘同向共振",
        "spot_leading_sell": "现货主动卖盘领跑永续（现货派发）",
        "aligned_sell": "期现主动卖盘同向共振",
        "perp_leverage_buy": "永续单边追多而现货未跟进（合约杠杆虚火）",
        "perp_leverage_sell": "永续单边砸盘而现货承接平稳",
    }.get(state, state)
    return (
        f"现货主动买占比 {spot_ratio or '--'} vs 永续 {perp_ratio or '--'}{vol_note_zh}：{desc_zh}"
    )
