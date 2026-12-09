"""技术结构与指标读数的中英双语文案。

中文分支逐字保持既定口径，英文分支提供等义买方表述，使 `en-US` 运行下
`TechnicalFacts` 与 `technical_appendix` 全程无中文残留。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from prophex_gateway.localization import normalize_output_language


def _english(output_language: str) -> bool:
    return normalize_output_language(output_language) == "en-US"


def structure_insufficient_copy(output_language: str = "zh-CN") -> str:
    return "Insufficient data" if _english(output_language) else "数据不足"


def structure_state_copy(
    kind: str,
    *,
    swing_window: int = 5,
    output_language: str = "zh-CN",
) -> str:
    if _english(output_language):
        span = f"{swing_window} bars on each side"
        return {
            "breakout_attempt": (
                "Price broke above the 20-bar high. Key: watch volume confirmation and "
                "follow-through closes; a drop back below the prior high invalidates the breakout."
            ),
            "breakdown_attempt": (
                "Price broke below the 20-bar low. Key: watch volume confirmation and "
                "follow-through closes; a reclaim above the prior low invalidates the breakdown."
            ),
            "compression": (
                "Market compression with very low volatility. Key: low volatility often precedes "
                "a directional expansion; avoid pre-betting direction and watch ADX turning up."
            ),
            "rising_swings": (
                f"Swing highs and lows are rising together ({span}). Key: watch whether pullback "
                "lows keep holding higher; a lower low weakens the structure."
            ),
            "falling_swings": (
                f"Swing highs and lows are falling together ({span}). Key: lower rebound highs "
                "and new lower lows confirm the bearish structure remains intact."
            ),
            "transition_swings": (
                f"Swing highs and lows diverge ({span}), structure in transition. Key: wait for "
                "the next aligned swing before taking a side."
            ),
            "rising_close_fallback": (
                "Insufficient swing points; falling back to closing bias: 20-bar closing center "
                "is rising. Key: not a confirmed swing structure, and a lower low still invalidates it."
            ),
            "range_fallback": (
                "Insufficient swing points and closing center is not rising; price is ranging. "
                "Key: range boundaries carry stronger support/resistance; watch for a confirmed breakout."
            ),
        }[kind]
    span_zh = f"左右各 {swing_window} 根"
    return {
        "breakout_attempt": (
            "价格突破近20根K线高点。关键提醒：关注成交量配合及后续K线是否站稳突破位；"
            "回落到前高下方=突破失败"
        ),
        "breakdown_attempt": (
            "价格跌破近20根K线低点。关键提醒：关注成交量配合及后续K线是否站稳跌破位；"
            "回升到前低上方=破位失败"
        ),
        "compression": (
            "市场压缩/收敛，波动率极低。关键提醒：低波动酝酿方向性突破，不宜提前押注方向；"
            "关注ADX从低位回升作为突破预警"
        ),
        "rising_swings": (
            f"摆动高点与低点同步抬高（{span_zh}）。关键提醒：关注回调低点是否继续抬高；低点下移=结构转弱"
        ),
        "falling_swings": (
            f"摆动高点与低点同步下移（{span_zh}）。关键提醒：反弹高点不创新高、低点继续下移=空头结构仍在"
        ),
        "transition_swings": (
            f"摆动高点与低点方向不一致（{span_zh}），结构转换中。关键提醒：等下一次同向摆动确认，不提前站边"
        ),
        "rising_close_fallback": (
            "摆动点不足，回退到收盘重心：近20根收盘重心抬高。关键提醒：这不是摆动结构确认，低点下移仍可否定"
        ),
        "range_fallback": (
            "摆动点不足且收盘重心未抬高，价格在区间内震荡。关键提醒：区间边界支撑/阻力有效性较高；"
            "关注区间有效突破信号"
        ),
    }[kind]


def rsi_zone_copy(value: float, period: int, output_language: str = "zh-CN") -> str:
    if _english(output_language):
        if value >= 80:
            return (
                f"RSI({period}) {value:.0f} extreme high (≥80), very strong bullish momentum. "
                "Key: RSI measures momentum, not direction, and can stay elevated; check "
                "divergence_readings for confirmed divergence rather than inferring it manually."
            )
        if value >= 70:
            return (
                f"RSI({period}) {value:.0f} upper zone (70-80), bullish momentum leads. "
                "Key: running above 70 is normal in strong trends; watch for fading momentum only "
                "if RSI drops below 70 alongside weakening price; check divergence_readings for divergence."
            )
        if value <= 20:
            return (
                f"RSI({period}) {value:.0f} extreme low (≤20), very strong bearish momentum. "
                "Key: RSI measures momentum, not direction, and can stay depressed; check "
                "divergence_readings for confirmed divergence rather than inferring it manually."
            )
        if value <= 30:
            return (
                f"RSI({period}) {value:.0f} lower zone (20-30), bearish momentum leads. "
                "Key: running below 30 is normal in weak trends; watch for recovery only if RSI "
                "reclaims 30 alongside firmer price; check divergence_readings for divergence."
            )
        if value >= 60:
            return f"RSI({period}) {value:.0f} upper-neutral (60-70), bullish momentum leads without extremes"
        if value <= 40:
            return f"RSI({period}) {value:.0f} lower-neutral (30-40), bearish momentum leads without extremes"
        return f"RSI({period}) {value:.0f} neutral zone (40-60), balanced momentum"

    if value >= 80:
        return (
            f"RSI({period}) {value:.0f} 极高区(≥80)，多头动能极强。关键提醒：RSI表征动量非方向，"
            "极高可维持不必然反转；是否背离只看技术附录的 divergence_readings，"
            "那里没有条目就是没测到，不要自己从数值差里推"
        )
    if value >= 70:
        return (
            f"RSI({period}) {value:.0f} 高位区(70-80)，多头动能占优。关键提醒：强趋势中70上方运行属正常现象；"
            "RSI跌破70且价格同步走弱时关注动能衰减；动能衰竭与背离是两件事，后者只看 divergence_readings"
        )
    if value <= 20:
        return (
            f"RSI({period}) {value:.0f} 极低区(≤20)，空头动能极强。关键提醒：RSI表征动量非方向，"
            "极低可维持不必然反转；是否背离只看技术附录的 divergence_readings，"
            "那里没有条目就是没测到，不要自己从数值差里推"
        )
    if value <= 30:
        return (
            f"RSI({period}) {value:.0f} 低位区(20-30)，空头动能占优。关键提醒：弱趋势中30下方运行属正常现象；"
            "RSI升破30且价格同步走强时关注动能恢复；动能恢复与背离是两件事，后者只看 divergence_readings"
        )
    if value >= 60:
        return f"RSI({period}) {value:.0f} 偏强区(60-70)，多头动能占优但未极端"
    if value <= 40:
        return f"RSI({period}) {value:.0f} 偏弱区(30-40)，空头动能占优但未极端"
    return f"RSI({period}) {value:.0f} 中性区(40-60)，多空均衡"


def adx_strength_copy(value: float, output_language: str = "zh-CN") -> str:
    if _english(output_language):
        if value < 20:
            return (
                "ADX below 20, ranging/trendless regime. Key: trend-following setups degrade at "
                "very low ADX; ADX turning up from lows flags a potential new trend rather than an established one."
            )
        if value < 25:
            return (
                f"ADX {value:.0f} in 20-25 band, trend forming. Key: watch +DI/-DI alignment for "
                "direction; continued ADX rise confirms trend development."
            )
        if value < 40:
            return (
                f"ADX {value:.0f} in 25-40 band, moderate trend strength. Key: rising ADX = "
                "strengthening, falling ADX = deceleration (not reversal; confirm reversal with +DI/-DI cross)."
            )
        if value < 60:
            return (
                f"ADX {value:.0f} in 40-60 band, high trend strength. Key: rollover from high ADX "
                "signals deceleration rather than reversal; narrowing +DI/-DI spread warns of maturing trend."
            )
        return (
            f"ADX {value:.0f} above 60, extreme trend strength. Key: extreme readings are hard to "
            "sustain; rollover signals deceleration (not reversal) until +DI/-DI crosses."
        )
    if value < 20:
        return (
            "ADX 低于 20，市场处于盘整/无趋势状态。关键提醒：ADX极低时趋势策略易失效；"
            "ADX从低位转升=新趋势可能启动，而非当前已有趋势"
        )
    if value < 25:
        return (
            f"ADX {value:.0f} 20-25 区间，趋势正在形成。关键提醒：关注DI+/DI-交叉方向确认趋势方向；"
            "ADX从低位持续上升=趋势确认中"
        )
    if value < 40:
        return (
            f"ADX {value:.0f} 25-40 区间，趋势强度中等。关键提醒：ADX上升=强化，下降=减速；"
            "拐头≠反转——仅表示动能减弱，反转需DI+/-交叉配合确认"
        )
    if value < 60:
        return (
            f"ADX {value:.0f} 40-60 区间，趋势强度高。关键提醒：ADX极高后拐头=减速预警非反转信号；"
            "若DI+和DI-距离缩小，趋势可能接近尾声"
        )
    return (
        f"ADX {value:.0f} 高于 60，趋势强度极高。关键提醒：极端值不可持续，"
        "ADX拐头=趋势减速(非反转)，确认反转需等待DI+/-交叉"
    )


def bollinger_bandwidth_copy(state: str, output_language: str = "zh-CN") -> str:
    if _english(output_language):
        return {
            "squeeze": (
                "Bollinger bandwidth is compressed (squeeze). Key: squeezes typically precede "
                "directional expansion; avoid pre-betting direction and cross-check ADX < 20."
            ),
            "contracting": (
                "Bollinger bandwidth is contracting as volatility falls. Key: contraction builds "
                "energy for a directional move; watch the first expansion impulse."
            ),
            "expanding": (
                "Bollinger bandwidth is expanding as volatility rises. Key: expansion favors "
                "trend continuation; after extreme expansion watch for mean reversion."
            ),
            "normal": "Bollinger bandwidth is normal with steady volatility",
        }.get(state, "unknown")
    return {
        "squeeze": (
            "布林带带宽极窄(挤压状态)。关键提醒：挤压后通常出现方向性突破，不宜提前押注方向；"
            "结合ADX<20可双重确认低波动率环境"
        ),
        "contracting": (
            "布林带带宽收缩，波动率下降。关键提醒：收缩=积蓄能量，方向性突破临近；"
            "关注收缩后首次方向运动"
        ),
        "expanding": (
            "布林带带宽扩张，波动率上升。关键提醒：扩张伴随趋势发展，顺势有利；"
            "极端扩张后回归均值，关注衰竭信号"
        ),
        "normal": "布林带带宽正常，波动率稳定",
    }.get(state, "unknown")


def bollinger_position_copy(pos: str, output_language: str = "zh-CN") -> str:
    if _english(output_language):
        return {
            "above_upper": (
                "Price broke above the upper Bollinger band. Key: in strong trends price can "
                "walk the upper band (breakout ≠ reversal); pullback inside the band while holding "
                "the midline stays a trend pullback."
            ),
            "below_lower": (
                "Price broke below the lower Bollinger band. Key: in weak trends price can "
                "walk the lower band (breakdown ≠ reversal); rebound inside the band below the "
                "midline stays a trend bounce."
            ),
            "upper_half": "Price sits in the upper half of the Bollinger band. Key: the midline acts as reference support.",
            "lower_half": "Price sits in the lower half of the Bollinger band. Key: the midline acts as reference resistance.",
            "at_mid": "Price sits near the Bollinger midline (neutral).",
        }.get(pos, "unknown")
    return {
        "above_upper": (
            "价格突破布林带上轨。关键提醒：强趋势中价格可沿上轨持续运行(布林带行走)，"
            "突破≠反转；回落至上轨内未破中轨=趋势中的回调"
        ),
        "below_lower": (
            "价格跌破布林带下轨。关键提醒：弱趋势中价格可沿下轨持续运行(布林带行走)，"
            "跌破≠反转；回升至下轨内未破中轨=趋势中的反弹"
        ),
        "upper_half": "价格位于布林带上半区。关键提醒：中轨构成下方参考支撑",
        "lower_half": "价格位于布林带下半区。关键提醒：中轨构成上方参考阻力",
        "at_mid": "价格位于布林带中轨附近，中性",
    }.get(pos, "unknown")


def ema_ma_summary(
    label: str,
    *,
    avail: bool,
    state: str,
    extra: Mapping[str, object],
    output_language: str = "zh-CN",
) -> str:
    if _english(output_language):
        if not avail:
            return f"{label} warming up (insufficient bars)"
        order_text = (
            "bullish stack"
            if state == "stacked_up"
            else "bearish stack"
            if state == "stacked_down"
            else "mixed stack or pullback test"
        )
        channel_suffix = ""
        if "channel_pair" in extra:
            pos = (
                "above"
                if extra.get("channel_state") == "above_channel"
                else "below"
                if extra.get("channel_state") == "below_channel"
                else "inside"
            )
            channel_suffix = (
                f", price {pos} {extra['channel_pair']} channel ({extra.get('channel_bounds')})"
            )
        return f"{label} {order_text}{channel_suffix}"
    if not avail:
        return f"{label} 数据不足，尚处预热期"
    order_zh = (
        "多头排列"
        if state == "stacked_up"
        else "空头排列"
        if state == "stacked_down"
        else "均线交织或回调测试"
    )
    channel_zh = ""
    if "channel_pair" in extra:
        pos_zh = (
            "上方"
            if extra.get("channel_state") == "above_channel"
            else "下方"
            if extra.get("channel_state") == "below_channel"
            else "内部"
        )
        channel_zh = (
            f"，价格位于 {extra['channel_pair']} 通道{pos_zh}({extra.get('channel_bounds')})"
        )
    return f"{label} {order_zh}{channel_zh}"


def channel_summary(
    kind: str,
    label: str,
    *,
    avail: bool,
    pos_pct: float | None = None,
    c_state: str = "",
    c_bias: str = "",
    boll_pos: str | None = None,
    bw_summary: str | None = None,
    output_language: str = "zh-CN",
) -> str:
    if _english(output_language):
        if not avail:
            return f"{label} warming up"
        if kind == "boll":
            return f"{label}: {boll_pos}; {bw_summary}"
        zone = (
            "breakout above upper band"
            if c_state == "above_upper"
            else "breakdown below lower band"
            if c_state == "below_lower"
            else "bullish above midline"
            if c_bias == "bullish"
            else "bearish below midline"
        )
        return f"{label}: price at {pos_pct:.1f}% of channel ({zone})"
    if not avail:
        return f"{label} 预热不足"
    if kind == "boll":
        return f"{label}：{boll_pos}；{bw_summary}"
    zone_zh = (
        "上轨外突破"
        if c_state == "above_upper"
        else "下轨外跌破"
        if c_state == "below_lower"
        else "中轨上方偏强"
        if c_bias == "bullish"
        else "中轨下方偏弱"
    )
    return f"{label}：价格位于通道 {pos_pct:.1f}% 分位（{zone_zh}）"


def ichimoku_summary(
    label: str,
    *,
    avail: bool,
    i_state: str,
    p1: int,
    fut_bias: str,
    output_language: str = "zh-CN",
) -> str:
    if _english(output_language):
        if not avail:
            return f"{label} cloud warming up"
        pos = (
            "above"
            if i_state == "above_cloud"
            else "below"
            if i_state == "below_cloud"
            else "inside"
        )
        fut = "bullish" if fut_bias == "bullish" else "bearish" if fut_bias == "bearish" else "flat"
        return f"{label}: price {pos} current cloud; {p1}-bar forward cloud is {fut}"
    if not avail:
        return f"{label} 云层预热不足"
    pos_zh = "上方" if i_state == "above_cloud" else "下方" if i_state == "below_cloud" else "内部"
    fut_zh = (
        "多头阳云" if fut_bias == "bullish" else "空头阴云" if fut_bias == "bearish" else "平云"
    )
    return f"{label}：现价位于当期云层{pos_zh}，前移 {p1} 根未来云呈{fut_zh}"


def trailing_trend_summary(
    label: str,
    *,
    avail: bool,
    cur_dir: int | None,
    flip_bars: int | None,
    output_language: str = "zh-CN",
) -> str:
    if _english(output_language):
        if not avail:
            return f"{label} warming up"
        base = (
            "bullish trailing support below price"
            if cur_dir == 1
            else "bearish trailing resistance above price"
        )
        if flip_bars is not None:
            unit = "bar" if flip_bars == 1 else "bars"
            return f"{label}: {base} (active for {flip_bars} {unit})"
        return f"{label}: {base}"
    if not avail:
        return f"{label} 预热不足"
    base_zh = "多头跟踪轨在下方支撑" if cur_dir == 1 else "空头跟踪轨在上方压制"
    return f"{label}：{base_zh}" + (f"（已持续 {flip_bars} 根）" if flip_bars is not None else "")


def macd_summary(
    label: str,
    *,
    avail: bool,
    zero_axis: str,
    bias: str,
    hist_state: str,
    output_language: str = "zh-CN",
) -> str:
    if _english(output_language):
        if not avail:
            return f"{label} warming up"
        axis = (
            "above zero"
            if zero_axis == "above_zero"
            else "below zero"
            if zero_axis == "below_zero"
            else "near zero"
        )
        side = "bullish" if bias == "bullish" else "bearish" if bias == "bearish" else "neutral"
        return f"{label}: DIF {axis}, {side} histogram ({hist_state})"
    if not avail:
        return f"{label} 预热不足"
    axis_zh = (
        "上方" if zero_axis == "above_zero" else "下方" if zero_axis == "below_zero" else "附近"
    )
    side_zh = "多头" if bias == "bullish" else "空头"
    return f"{label}：DIF 位于零轴{axis_zh}，柱体{side_zh}{hist_state}"


def flow_ratio_summary(
    label: str,
    *,
    avail: bool,
    ratio_win: int,
    cur_ratio: float | None,
    bias: str,
    state: str,
    output_language: str = "zh-CN",
) -> str:
    if _english(output_language):
        if not avail or cur_ratio is None:
            return (
                f"{label} lacks taker volume detail or sufficient bars; net flow ratio not computed"
            )
        side = (
            "buying dominates"
            if bias == "bullish"
            else "selling dominates"
            if bias == "bearish"
            else "balanced flow"
        )
        abs_note = (
            ", diverging from 5-bar price (passive absorption)" if "absorption" in state else ""
        )
        return f"{label}: {ratio_win}-bar normalized net flow ratio {cur_ratio:+.4f} ({side}{abs_note})"
    if not avail or cur_ratio is None:
        return f"{label} 缺少主动成交明细或样本不足，未计算净流量比"
    side_zh = "买盘主导" if bias == "bullish" else "卖盘主导" if bias == "bearish" else "买卖均衡"
    abs_zh = "，与近5根价格背离提示被动吸收" if "absorption" in state else ""
    return f"{label}：近 {ratio_win} 根归一化净流量比 {cur_ratio:+.4f}（{side_zh}{abs_zh}）"


def generic_indicator_summary(
    label: str,
    *,
    avail: bool,
    summary_parts: Sequence[str],
    output_language: str = "zh-CN",
) -> str:
    if _english(output_language):
        return f"{label} ({', '.join(summary_parts)})" if avail else f"{label} warming up"
    return f"{label}（{', '.join(summary_parts)}）" if avail else f"{label} 预热不足"


def ttm_squeeze_suffix(*, squeeze_on: bool, output_language: str = "zh-CN") -> str:
    if _english(output_language):
        return (
            "; TTM squeeze active (BOLL inside KC, coiling for breakout)"
            if squeeze_on
            else "; TTM squeeze released"
        )
    return "；TTM 挤压成立（BOLL 收于 KC 内部，蓄势待突破）" if squeeze_on else "；TTM 挤压已释放"
