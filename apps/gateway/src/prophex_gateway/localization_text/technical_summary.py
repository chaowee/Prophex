"""Technical indicator summary copy."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "technical.structure.insufficient": "数据不足",
    "technical.structure.swing_span": "左右各 {swing_window} 根",
    "technical.structure.state.breakout_attempt": (
        "价格突破近20根K线高点。关键提醒：关注成交量配合及后续K线是否站稳突破位；"
        "回落到前高下方=突破失败"
    ),
    "technical.structure.state.breakdown_attempt": (
        "价格跌破近20根K线低点。关键提醒：关注成交量配合及后续K线是否站稳跌破位；"
        "回升到前低上方=破位失败"
    ),
    "technical.structure.state.compression": (
        "市场压缩/收敛，波动率极低。关键提醒：低波动酝酿方向性突破，不宜提前押注方向；"
        "关注ADX从低位回升作为突破预警"
    ),
    "technical.structure.state.rising_swings": (
        "摆动高点与低点同步抬高（{span}）。关键提醒：关注回调低点是否继续抬高；低点下移=结构转弱"
    ),
    "technical.structure.state.falling_swings": (
        "摆动高点与低点同步下移（{span}）。关键提醒：反弹高点不创新高、低点继续下移=空头结构仍在"
    ),
    "technical.structure.state.transition_swings": (
        "摆动高点与低点方向不一致（{span}），结构转换中。关键提醒：等下一次同向摆动确认，不提前站边"
    ),
    "technical.structure.state.rising_close_fallback": (
        "摆动点不足，回退到收盘重心：近20根收盘重心抬高。关键提醒：这不是摆动结构确认，低点下移仍可否定"
    ),
    "technical.structure.state.range_fallback": (
        "摆动点不足且收盘重心未抬高，价格在区间内震荡。关键提醒：区间边界支撑/阻力有效性较高；"
        "关注区间有效突破信号"
    ),
    "technical.rsi.zone.extreme_high": (
        "RSI({period}) {value:.0f} 极高区(≥80)，多头动能极强。关键提醒：RSI表征动量非方向，"
        "极高可维持不必然反转；是否背离只看技术附录的 divergence_readings，"
        "那里没有条目就是没测到，不要自己从数值差里推"
    ),
    "technical.rsi.zone.high": (
        "RSI({period}) {value:.0f} 高位区(70-80)，多头动能占优。关键提醒：强趋势中70上方运行属正常现象；"
        "RSI跌破70且价格同步走弱时关注动能衰减；动能衰竭与背离是两件事，后者只看 divergence_readings"
    ),
    "technical.rsi.zone.extreme_low": (
        "RSI({period}) {value:.0f} 极低区(≤20)，空头动能极强。关键提醒：RSI表征动量非方向，"
        "极低可维持不必然反转；是否背离只看技术附录的 divergence_readings，"
        "那里没有条目就是没测到，不要自己从数值差里推"
    ),
    "technical.rsi.zone.low": (
        "RSI({period}) {value:.0f} 低位区(20-30)，空头动能占优。关键提醒：弱趋势中30下方运行属正常现象；"
        "RSI升破30且价格同步走强时关注动能恢复；动能恢复与背离是两件事，后者只看 divergence_readings"
    ),
    "technical.rsi.zone.upper_neutral": (
        "RSI({period}) {value:.0f} 偏强区(60-70)，多头动能占优但未极端"
    ),
    "technical.rsi.zone.lower_neutral": (
        "RSI({period}) {value:.0f} 偏弱区(30-40)，空头动能占优但未极端"
    ),
    "technical.rsi.zone.neutral": "RSI({period}) {value:.0f} 中性区(40-60)，多空均衡",
    "technical.adx.under20": (
        "ADX 低于 20，市场处于盘整/无趋势状态。关键提醒：ADX极低时趋势策略易失效；"
        "ADX从低位转升=新趋势可能启动，而非当前已有趋势"
    ),
    "technical.adx.20_25": (
        "ADX {value:.0f} 20-25 区间，趋势正在形成。关键提醒：关注DI+/DI-交叉方向确认趋势方向；"
        "ADX从低位持续上升=趋势确认中"
    ),
    "technical.adx.25_40": (
        "ADX {value:.0f} 25-40 区间，趋势强度中等。关键提醒：ADX上升=强化，下降=减速；"
        "拐头≠反转——仅表示动能减弱，反转需DI+/-交叉配合确认"
    ),
    "technical.adx.40_60": (
        "ADX {value:.0f} 40-60 区间，趋势强度高。关键提醒：ADX极高后拐头=减速预警非反转信号；"
        "若DI+和DI-距离缩小，趋势可能接近尾声"
    ),
    "technical.adx.over60": (
        "ADX {value:.0f} 高于 60，趋势强度极高。关键提醒：极端值不可持续，"
        "ADX拐头=趋势减速(非反转)，确认反转需等待DI+/-交叉"
    ),
    "technical.boll.bandwidth.squeeze": (
        "布林带带宽极窄(挤压状态)。关键提醒：挤压后通常出现方向性突破，不宜提前押注方向；"
        "结合ADX<20可双重确认低波动率环境"
    ),
    "technical.boll.bandwidth.contracting": (
        "布林带带宽收缩，波动率下降。关键提醒：收缩=积蓄能量，方向性突破临近；"
        "关注收缩后首次方向运动"
    ),
    "technical.boll.bandwidth.expanding": (
        "布林带带宽扩张，波动率上升。关键提醒：扩张伴随趋势发展，顺势有利；"
        "极端扩张后回归均值，关注衰竭信号"
    ),
    "technical.boll.bandwidth.normal": "布林带带宽正常，波动率稳定",
    "technical.boll.bandwidth.unknown": "unknown",
    "technical.boll.position.above_upper": (
        "价格突破布林带上轨。关键提醒：强趋势中价格可沿上轨持续运行(布林带行走)，"
        "突破≠反转；回落至上轨内未破中轨=趋势中的回调"
    ),
    "technical.boll.position.below_lower": (
        "价格跌破布林带下轨。关键提醒：弱趋势中价格可沿下轨持续运行(布林带行走)，"
        "跌破≠反转；回升至下轨内未破中轨=趋势中的反弹"
    ),
    "technical.boll.position.upper_half": "价格位于布林带上半区。关键提醒：中轨构成下方参考支撑",
    "technical.boll.position.lower_half": "价格位于布林带下半区。关键提醒：中轨构成上方参考阻力",
    "technical.boll.position.at_mid": "价格位于布林带中轨附近，中性",
    "technical.boll.position.unknown": "unknown",
    "technical.ema.unavailable": "{label} 数据不足，尚处预热期",
    "technical.ema.summary": "{label} {order}{channel}",
    "technical.ema.order.stacked_up": "多头排列",
    "technical.ema.order.stacked_down": "空头排列",
    "technical.ema.order.mixed": "均线交织或回调测试",
    "technical.ema.channel_suffix": "，价格位于 {pair} 通道{pos}({bounds})",
    "technical.channel_pos.above": "上方",
    "technical.channel_pos.below": "下方",
    "technical.channel_pos.inside": "内部",
    "technical.channel.unavailable": "{label} 预热不足",
    "technical.channel.boll": "{label}：{boll_pos}；{bw_summary}",
    "technical.channel.zone.above_upper": "上轨外突破",
    "technical.channel.zone.below_lower": "下轨外跌破",
    "technical.channel.zone.bullish": "中轨上方偏强",
    "technical.channel.zone.bearish": "中轨下方偏弱",
    "technical.channel.summary": "{label}：价格位于通道 {pos_pct:.1f}% 分位（{zone}）",
    "technical.ichimoku.unavailable": "{label} 云层预热不足",
    "technical.ichimoku.cloud_pos.above": "上方",
    "technical.ichimoku.cloud_pos.below": "下方",
    "technical.ichimoku.cloud_pos.inside": "内部",
    "technical.ichimoku.future.bullish": "多头阳云",
    "technical.ichimoku.future.bearish": "空头阴云",
    "technical.ichimoku.future.flat": "平云",
    "technical.ichimoku.summary": "{label}：现价位于当期云层{pos}，前移 {p1} 根未来云呈{fut}",
    "technical.trailing.unavailable": "{label} 预热不足",
    "technical.trailing.base.bullish": "多头跟踪轨在下方支撑",
    "technical.trailing.base.bearish": "空头跟踪轨在上方压制",
    "technical.trailing.suffix.singular": "（已持续 {bars} 根）",
    "technical.trailing.suffix.plural": "（已持续 {bars} 根）",
    "technical.trailing.summary": "{label}：{base}{suffix}",
    "technical.macd.unavailable": "{label} 预热不足",
    "technical.macd.axis.above_zero": "上方",
    "technical.macd.axis.below_zero": "下方",
    "technical.macd.axis.near_zero": "附近",
    "technical.macd.side.bullish": "多头",
    "technical.macd.side.bearish": "空头",
    "technical.macd.side.neutral": "空头",
    "technical.macd.summary": "{label}：DIF 位于零轴{axis}，柱体{side}{hist}",
    "technical.flow.unavailable": "{label} 缺少主动成交明细或样本不足，未计算净流量比",
    "technical.flow.side.bullish": "买盘主导",
    "technical.flow.side.bearish": "卖盘主导",
    "technical.flow.side.balanced": "买卖均衡",
    "technical.flow.absorption": "，与近5根价格背离提示被动吸收",
    "technical.flow.summary": (
        "{label}：近 {ratio_win} 根归一化净流量比 {cur_ratio:+.4f}（{side}{abs_note}）"
    ),
    "technical.generic.available": "{label}（{parts}）",
    "technical.generic.unavailable": "{label} 预热不足",
    "technical.ttm.active": "；TTM 挤压成立（BOLL 收于 KC 内部，蓄势待突破）",
    "technical.ttm.released": "；TTM 挤压已释放",
}

TEXT_EN: dict[str, str] = {
    "technical.structure.insufficient": "Insufficient data",
    "technical.structure.swing_span": "{swing_window} bars on each side",
    "technical.structure.state.breakout_attempt": (
        "Price broke above the 20-bar high. Key: watch volume confirmation and "
        "follow-through closes; a drop back below the prior high invalidates the breakout."
    ),
    "technical.structure.state.breakdown_attempt": (
        "Price broke below the 20-bar low. Key: watch volume confirmation and "
        "follow-through closes; a reclaim above the prior low invalidates the breakdown."
    ),
    "technical.structure.state.compression": (
        "Market compression with very low volatility. Key: low volatility often precedes "
        "a directional expansion; avoid pre-betting direction and watch ADX turning up."
    ),
    "technical.structure.state.rising_swings": (
        "Swing highs and lows are rising together ({span}). Key: watch whether pullback "
        "lows keep holding higher; a lower low weakens the structure."
    ),
    "technical.structure.state.falling_swings": (
        "Swing highs and lows are falling together ({span}). Key: lower rebound highs "
        "and new lower lows confirm the bearish structure remains intact."
    ),
    "technical.structure.state.transition_swings": (
        "Swing highs and lows diverge ({span}), structure in transition. Key: wait for "
        "the next aligned swing before taking a side."
    ),
    "technical.structure.state.rising_close_fallback": (
        "Insufficient swing points; falling back to closing bias: 20-bar closing center "
        "is rising. Key: not a confirmed swing structure, and a lower low still invalidates it."
    ),
    "technical.structure.state.range_fallback": (
        "Insufficient swing points and closing center is not rising; price is ranging. "
        "Key: range boundaries carry stronger support/resistance; watch for a confirmed breakout."
    ),
    "technical.rsi.zone.extreme_high": (
        "RSI({period}) {value:.0f} extreme high (≥80), very strong bullish momentum. "
        "Key: RSI measures momentum, not direction, and can stay elevated; check "
        "divergence_readings for confirmed divergence rather than inferring it manually."
    ),
    "technical.rsi.zone.high": (
        "RSI({period}) {value:.0f} upper zone (70-80), bullish momentum leads. "
        "Key: running above 70 is normal in strong trends; watch for fading momentum only "
        "if RSI drops below 70 alongside weakening price; check divergence_readings for divergence."
    ),
    "technical.rsi.zone.extreme_low": (
        "RSI({period}) {value:.0f} extreme low (≤20), very strong bearish momentum. "
        "Key: RSI measures momentum, not direction, and can stay depressed; check "
        "divergence_readings for confirmed divergence rather than inferring it manually."
    ),
    "technical.rsi.zone.low": (
        "RSI({period}) {value:.0f} lower zone (20-30), bearish momentum leads. "
        "Key: running below 30 is normal in weak trends; watch for recovery only if RSI "
        "reclaims 30 alongside firmer price; check divergence_readings for divergence."
    ),
    "technical.rsi.zone.upper_neutral": (
        "RSI({period}) {value:.0f} upper-neutral (60-70), bullish momentum leads without extremes"
    ),
    "technical.rsi.zone.lower_neutral": (
        "RSI({period}) {value:.0f} lower-neutral (30-40), bearish momentum leads without extremes"
    ),
    "technical.rsi.zone.neutral": (
        "RSI({period}) {value:.0f} neutral zone (40-60), balanced momentum"
    ),
    "technical.adx.under20": (
        "ADX below 20, ranging/trendless regime. Key: trend-following setups degrade at "
        "very low ADX; ADX turning up from lows flags a potential new trend rather than an established one."
    ),
    "technical.adx.20_25": (
        "ADX {value:.0f} in 20-25 band, trend forming. Key: watch +DI/-DI alignment for "
        "direction; continued ADX rise confirms trend development."
    ),
    "technical.adx.25_40": (
        "ADX {value:.0f} in 25-40 band, moderate trend strength. Key: rising ADX = "
        "strengthening, falling ADX = deceleration (not reversal; confirm reversal with +DI/-DI cross)."
    ),
    "technical.adx.40_60": (
        "ADX {value:.0f} in 40-60 band, high trend strength. Key: rollover from high ADX "
        "signals deceleration rather than reversal; narrowing +DI/-DI spread warns of maturing trend."
    ),
    "technical.adx.over60": (
        "ADX {value:.0f} above 60, extreme trend strength. Key: extreme readings are hard to "
        "sustain; rollover signals deceleration (not reversal) until +DI/-DI crosses."
    ),
    "technical.boll.bandwidth.squeeze": (
        "Bollinger bandwidth is compressed (squeeze). Key: squeezes typically precede "
        "directional expansion; avoid pre-betting direction and cross-check ADX < 20."
    ),
    "technical.boll.bandwidth.contracting": (
        "Bollinger bandwidth is contracting as volatility falls. Key: contraction builds "
        "energy for a directional move; watch the first expansion impulse."
    ),
    "technical.boll.bandwidth.expanding": (
        "Bollinger bandwidth is expanding as volatility rises. Key: expansion favors "
        "trend continuation; after extreme expansion watch for mean reversion."
    ),
    "technical.boll.bandwidth.normal": "Bollinger bandwidth is normal with steady volatility",
    "technical.boll.bandwidth.unknown": "unknown",
    "technical.boll.position.above_upper": (
        "Price broke above the upper Bollinger band. Key: in strong trends price can "
        "walk the upper band (breakout ≠ reversal); pullback inside the band while holding "
        "the midline stays a trend pullback."
    ),
    "technical.boll.position.below_lower": (
        "Price broke below the lower Bollinger band. Key: in weak trends price can "
        "walk the lower band (breakdown ≠ reversal); rebound inside the band below the "
        "midline stays a trend bounce."
    ),
    "technical.boll.position.upper_half": (
        "Price sits in the upper half of the Bollinger band. Key: the midline acts as reference support."
    ),
    "technical.boll.position.lower_half": (
        "Price sits in the lower half of the Bollinger band. Key: the midline acts as reference resistance."
    ),
    "technical.boll.position.at_mid": "Price sits near the Bollinger midline (neutral).",
    "technical.boll.position.unknown": "unknown",
    "technical.ema.unavailable": "{label} warming up (insufficient bars)",
    "technical.ema.summary": "{label} {order}{channel}",
    "technical.ema.order.stacked_up": "bullish stack",
    "technical.ema.order.stacked_down": "bearish stack",
    "technical.ema.order.mixed": "mixed stack or pullback test",
    "technical.ema.channel_suffix": ", price {pos} {pair} channel ({bounds})",
    "technical.channel_pos.above": "above",
    "technical.channel_pos.below": "below",
    "technical.channel_pos.inside": "inside",
    "technical.channel.unavailable": "{label} warming up",
    "technical.channel.boll": "{label}: {boll_pos}; {bw_summary}",
    "technical.channel.zone.above_upper": "breakout above upper band",
    "technical.channel.zone.below_lower": "breakdown below lower band",
    "technical.channel.zone.bullish": "bullish above midline",
    "technical.channel.zone.bearish": "bearish below midline",
    "technical.channel.summary": "{label}: price at {pos_pct:.1f}% of channel ({zone})",
    "technical.ichimoku.unavailable": "{label} cloud warming up",
    "technical.ichimoku.cloud_pos.above": "above",
    "technical.ichimoku.cloud_pos.below": "below",
    "technical.ichimoku.cloud_pos.inside": "inside",
    "technical.ichimoku.future.bullish": "bullish",
    "technical.ichimoku.future.bearish": "bearish",
    "technical.ichimoku.future.flat": "flat",
    "technical.ichimoku.summary": "{label}: price {pos} current cloud; {p1}-bar forward cloud is {fut}",
    "technical.trailing.unavailable": "{label} warming up",
    "technical.trailing.base.bullish": "bullish trailing support below price",
    "technical.trailing.base.bearish": "bearish trailing resistance above price",
    "technical.trailing.suffix.singular": " (active for {bars} bar)",
    "technical.trailing.suffix.plural": " (active for {bars} bars)",
    "technical.trailing.summary": "{label}: {base}{suffix}",
    "technical.macd.unavailable": "{label} warming up",
    "technical.macd.axis.above_zero": "above zero",
    "technical.macd.axis.below_zero": "below zero",
    "technical.macd.axis.near_zero": "near zero",
    "technical.macd.side.bullish": "bullish",
    "technical.macd.side.bearish": "bearish",
    "technical.macd.side.neutral": "neutral",
    "technical.macd.summary": "{label}: DIF {axis}, {side} histogram ({hist})",
    "technical.flow.unavailable": (
        "{label} lacks taker volume detail or sufficient bars; net flow ratio not computed"
    ),
    "technical.flow.side.bullish": "buying dominates",
    "technical.flow.side.bearish": "selling dominates",
    "technical.flow.side.balanced": "balanced flow",
    "technical.flow.absorption": ", diverging from 5-bar price (passive absorption)",
    "technical.flow.summary": (
        "{label}: {ratio_win}-bar normalized net flow ratio {cur_ratio:+.4f} ({side}{abs_note})"
    ),
    "technical.generic.available": "{label} ({parts})",
    "technical.generic.unavailable": "{label} warming up",
    "technical.ttm.active": "; TTM squeeze active (BOLL inside KC, coiling for breakout)",
    "technical.ttm.released": "; TTM squeeze released",
}
