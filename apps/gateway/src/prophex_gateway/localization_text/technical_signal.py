"""Technical signal-basis copy."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "technical.signal.deterministic_judgement": "系统确定性判断",
    "technical.signal.ema_stack.bullish": (
        "{name} 多头排列{order_part}。关键提醒：长均线在回调中提供动态支撑参考；"
        "间距扩大=趋势加速，收窄=减速"
    ),
    "technical.signal.ema_stack.bearish": (
        "{name} 空头排列{order_part}。关键提醒：长均线在反弹中提供动态阻力参考；"
        "间距扩大=趋势加速，收窄=减速"
    ),
    "technical.signal.ema_stack.mixed": (
        "{name} 均线交织；均线正在交叉或缠绕。关键提醒：排列混杂说明趋势结构不清晰，"
        "等待重新形成清晰排列"
    ),
    "technical.signal.ema_stack.unavailable": (
        "EMA 数据不足，未计算排列结构。关键提醒：不由此推断趋势状态"
    ),
    "technical.signal.structure.breakout_attempt": "突破尝试",
    "technical.signal.structure.breakdown_attempt": "跌破尝试",
    "technical.signal.structure.compression": "压缩",
    "technical.signal.structure.rising_structure": "上升结构",
    "technical.signal.structure.falling_structure": "下降结构",
    "technical.signal.structure.transition": "转换",
    "technical.signal.structure.range": "区间",
    "technical.signal.structure.unknown": "结构状态未知",
    "technical.signal.pos.above": "上方",
    "technical.signal.pos.below": "下方",
    "technical.signal.pos.at": "贴合",
    "technical.signal.price_vs_ema": "{anchor} {pos}",
    "technical.signal.macd.counter_golden": "零轴下方弱反抽金叉",
    "technical.signal.macd.counter_death": "零轴上方回调死叉",
    "technical.signal.macd.golden": "金叉",
    "technical.signal.macd.death": "死叉",
    "technical.signal.macd.hist_positive": "柱为正",
    "technical.signal.macd.hist_negative": "柱为负",
    "technical.signal.adx.basis": "趋势强度{strength}，方向{direction}",
    "technical.signal.adx.strength_high": "高",
    "technical.signal.adx.strength_moderate": "中等",
    "technical.signal.adx.direction_bullish": "多头",
    "technical.signal.adx.direction_bearish": "空头",
    "technical.signal.adx.weak": "趋势强度不足",
    "technical.signal.rsi.overbought": "超买（震荡或伴背离，关注回归）",
    "technical.signal.rsi.overbought_trend": "超买区顺势强动量（勿追涨，防回踩）",
    "technical.signal.rsi.oversold": "超卖（震荡或伴背离，关注反弹）",
    "technical.signal.rsi.oversold_trend": "超卖区顺势强空头动量（勿盲目抄底）",
    "technical.signal.rsi.upper_neutral": "中性偏强",
    "technical.signal.rsi.lower_neutral": "中性偏弱",
    "technical.signal.rsi.mid_neutral": "中性区间",
    "technical.signal.vwap.above": "现价位于滚动 VWAP 上方",
    "technical.signal.vwap.below": "现价位于滚动 VWAP 下方",
    "technical.signal.channel.ttm_squeeze": "TTM 挤压蓄势（BOLL 收进 KC 通道内）",
    "technical.signal.channel.squeeze": "通道带宽极窄挤压蓄势",
    "technical.signal.channel.above_upper": "突破通道上轨",
    "technical.signal.channel.below_lower": "跌破通道下轨",
    "technical.signal.stoch_rsi.above": "StochRSI K 高于 D",
    "technical.signal.stoch_rsi.below": "StochRSI K 低于 D",
    "technical.signal.mfi": "资金流量 MFI={value}",
    "technical.signal.trailing.state.bullish_trend": "多头跟踪支撑在下方",
    "technical.signal.trailing.state.bearish_trend": "空头跟踪阻力在上方",
    "technical.signal.trailing.state.above_cloud": "价格位于云层上方",
    "technical.signal.trailing.state.below_cloud": "价格位于云层下方",
    "technical.signal.trailing.state.inside_cloud": "价格位于云层内部",
    "technical.signal.trailing.state.default": "{bias} 趋势",
    "technical.signal.trailing.summary": "{label}：{desc}",
    "technical.signal.trailing.summary_duration": "{label}：{desc}（{bars} {unit}）",
    "technical.signal.duration_unit.singular": "根",
    "technical.signal.duration_unit.plural": "根",
    "technical.signal.cvd.state.aggressive_buying": "主动买盘",
    "technical.signal.cvd.state.aggressive_selling": "主动卖盘",
    "technical.signal.cvd.state.bullish_absorption": "多头被动吸收",
    "technical.signal.cvd.state.bearish_absorption": "空头被动吸收",
    "technical.signal.cvd.state.balanced": "买卖均衡",
    "technical.signal.cvd.summary_ratio": "CVD 净流量比 {ratio}：{desc}",
    "technical.signal.cvd.summary": "CVD 净流量：{desc}",
    "technical.signal.kdj.above": "K/D 关系：K 高于 D",
    "technical.signal.kdj.below": "K/D 关系：K 低于 D",
    "technical.signal.kdj.equal": "K/D 关系：K=D",
    "technical.signal.cci.above": "高于 +100（看涨区）",
    "technical.signal.cci.below": "低于 -100（看跌区）",
    "technical.signal.cci.inside": "±100 区间内",
    "technical.signal.range.prefix": "全样本 {count} 根：",
    "technical.signal.range.pos.high": "价格处于区间高位，贴近阻力",
    "technical.signal.range.pos.high_trend": "单边趋势中处于样本高位分位（仅作空间坐标）",
    "technical.signal.range.pos.low": "价格处于区间低位，贴近支撑",
    "technical.signal.range.pos.low_trend": "单边趋势中处于样本低位分位（不作逆势抄底信号）",
    "technical.signal.range.pos.middle": "价格处于区间中部",
    "technical.signal.obv.rising": "较前值上行",
    "technical.signal.obv.falling": "较前值下行",
    "technical.signal.volume_confirmation": "与{direction}方向一致",
    "technical.signal.direction.bullish": "多头",
    "technical.signal.direction.bearish": "空头",
    "technical.signal.direction.neutral": "中性",
    "technical.signal.funding.longs_pay": "多头付费（绝对读数，无自身分位）",
    "technical.signal.funding.shorts_pay": "空头付费（绝对读数，无自身分位）",
    "technical.signal.flow.side_buy": "主动买盘占优（接近拥挤高点）",
    "technical.signal.flow.side_sell": "主动卖压（接近拥挤低点）",
    "technical.signal.flow.basis": "主动买卖比(1h)自身分位 p{percentile:.0f}：{side}",
    "technical.signal.crowding.regime.high": "高波动",
    "technical.signal.crowding.regime.normal": "常态波动",
    "technical.signal.crowding.regime.low": "低波动",
    "technical.signal.crowding.regime.unknown": "波动未定",
    "technical.signal.crowding.side_longs": "多头拥挤，注意反向",
    "technical.signal.crowding.side_shorts": "空头拥挤，注意反向",
    "technical.signal.crowding.basis": (
        "全市场多空比 {ratio}（自身分位 p{percentile}；{regime}阈值 p{high}/p{low}）：{side}"
    ),
    "technical.signal.sentiment_direction": "综合情绪方向：{direction}{suffix}",
    "technical.signal.sentiment_direction_cap": "（拥挤反向约束）",
    "technical.signal.oi.state.long_buildup": "多头主动建仓",
    "technical.signal.oi.state.short_buildup": "空头主动建仓",
    "technical.signal.oi.state.short_covering": "空头止损回补",
    "technical.signal.oi.state.long_liquidation": "多头被动出清",
    "technical.signal.oi.basis": (
        "币本位持仓({horizon}) {coin_chg:+.2f}% 配对价格 {price_chg:+.2f}%：{label}"
    ),
    "technical.signal.spot_perp.vol_note": "，现/期量比 {vol}",
    "technical.signal.spot_perp.state.spot_leading_buy": "现货主动买盘领跑永续（真现货吸筹）",
    "technical.signal.spot_perp.state.aligned_buy": "期现主动买盘同向共振",
    "technical.signal.spot_perp.state.spot_leading_sell": "现货主动卖盘领跑永续（现货派发）",
    "technical.signal.spot_perp.state.aligned_sell": "期现主动卖盘同向共振",
    "technical.signal.spot_perp.state.perp_leverage_buy": (
        "永续单边追多而现货未跟进（合约杠杆虚火）"
    ),
    "technical.signal.spot_perp.state.perp_leverage_sell": "永续单边砸盘而现货承接平稳",
    "technical.signal.spot_perp.basis": ("现货主动买占比 {spot} vs 永续 {perp}{vol_note}：{desc}"),
}

TEXT_EN: dict[str, str] = {
    "technical.signal.deterministic_judgement": "Deterministic system judgement",
    "technical.signal.ema_stack.bullish": (
        "{name} bullish stack{order_part}. Key: longer averages serve as dynamic support "
        "references on pullbacks; widening spacing signals trend acceleration, narrowing signals deceleration"
    ),
    "technical.signal.ema_stack.bearish": (
        "{name} bearish stack{order_part}. Key: longer averages serve as dynamic resistance "
        "references on rebounds; widening spacing signals trend acceleration, narrowing signals deceleration"
    ),
    "technical.signal.ema_stack.mixed": (
        "{name} mixed stack; averages are crossing or tangled. Key: a mixed stack means "
        "the trend structure is unclear; watch for a clean stack to return"
    ),
    "technical.signal.ema_stack.unavailable": (
        "Insufficient EMA data; the stack was not calculated. Key: do not infer a "
        "trend state from this"
    ),
    "technical.signal.structure.breakout_attempt": "Breakout attempt",
    "technical.signal.structure.breakdown_attempt": "Breakdown attempt",
    "technical.signal.structure.compression": "Compression",
    "technical.signal.structure.rising_structure": "Rising structure",
    "technical.signal.structure.falling_structure": "Falling structure",
    "technical.signal.structure.transition": "Transition",
    "technical.signal.structure.range": "Range",
    "technical.signal.structure.unknown": "Structure state unknown",
    "technical.signal.pos.above": "above",
    "technical.signal.pos.below": "below",
    "technical.signal.pos.at": "at",
    "technical.signal.price_vs_ema": "Price {pos} {anchor}",
    "technical.signal.macd.counter_golden": "Sub-zero rebound golden cross (weak counter-trend)",
    "technical.signal.macd.counter_death": "Above-zero pullback death cross (weak counter-trend)",
    "technical.signal.macd.golden": "Golden cross",
    "technical.signal.macd.death": "Death cross",
    "technical.signal.macd.hist_positive": "Histogram positive",
    "technical.signal.macd.hist_negative": "Histogram negative",
    "technical.signal.adx.basis": "Trend strength {strength}, direction {direction}",
    "technical.signal.adx.strength_high": "high",
    "technical.signal.adx.strength_moderate": "moderate",
    "technical.signal.adx.direction_bullish": "bullish",
    "technical.signal.adx.direction_bearish": "bearish",
    "technical.signal.adx.weak": "Trend strength insufficient",
    "technical.signal.rsi.overbought": (
        "Overbought in range or with divergence: watch for mean reversion"
    ),
    "technical.signal.rsi.overbought_trend": (
        "Overbought in uptrend: strong momentum continuation (avoid chasing highs)"
    ),
    "technical.signal.rsi.oversold": "Oversold in range or with divergence: watch for rebound",
    "technical.signal.rsi.oversold_trend": (
        "Oversold in downtrend: strong bearish momentum (avoid premature bottom-fishing)"
    ),
    "technical.signal.rsi.upper_neutral": "Neutral, upper half",
    "technical.signal.rsi.lower_neutral": "Neutral, lower half",
    "technical.signal.rsi.mid_neutral": "Neutral range",
    "technical.signal.vwap.above": "Price sits above rolling VWAP",
    "technical.signal.vwap.below": "Price sits below rolling VWAP",
    "technical.signal.channel.ttm_squeeze": "TTM squeeze active (Bollinger inside Keltner)",
    "technical.signal.channel.squeeze": "Channel bandwidth compressed in a squeeze",
    "technical.signal.channel.above_upper": "Price broke above upper band",
    "technical.signal.channel.below_lower": "Price broke below lower band",
    "technical.signal.stoch_rsi.above": "StochRSI K above D",
    "technical.signal.stoch_rsi.below": "StochRSI K below D",
    "technical.signal.mfi": "Money Flow Index MFI={value}",
    "technical.signal.trailing.state.bullish_trend": "bullish trailing support below price",
    "technical.signal.trailing.state.bearish_trend": "bearish trailing resistance above price",
    "technical.signal.trailing.state.above_cloud": "price above cloud",
    "technical.signal.trailing.state.below_cloud": "price below cloud",
    "technical.signal.trailing.state.inside_cloud": "price inside cloud",
    "technical.signal.trailing.state.default": "{bias} trend",
    "technical.signal.trailing.summary": "{label}: {desc}",
    "technical.signal.trailing.summary_duration": "{label}: {desc} ({bars} {unit})",
    "technical.signal.duration_unit.singular": "bar",
    "technical.signal.duration_unit.plural": "bars",
    "technical.signal.cvd.state.aggressive_buying": "aggressive buying",
    "technical.signal.cvd.state.aggressive_selling": "aggressive selling",
    "technical.signal.cvd.state.bullish_absorption": "bullish passive absorption",
    "technical.signal.cvd.state.bearish_absorption": "bearish passive absorption",
    "technical.signal.cvd.state.balanced": "balanced flow",
    "technical.signal.cvd.summary_ratio": "CVD net flow ratio {ratio}: {desc}",
    "technical.signal.cvd.summary": "CVD net flow: {desc}",
    "technical.signal.kdj.above": "K/D: K above D",
    "technical.signal.kdj.below": "K/D: K below D",
    "technical.signal.kdj.equal": "K/D: K=D",
    "technical.signal.cci.above": "Above +100 (bullish zone)",
    "technical.signal.cci.below": "Below -100 (bearish zone)",
    "technical.signal.cci.inside": "Inside the ±100 band",
    "technical.signal.range.prefix": "Full sample of {count} bars: ",
    "technical.signal.range.pos.high": "price is in the upper range, near resistance",
    "technical.signal.range.pos.high_trend": (
        "price sits in the upper percentile within an active trend (spatial coordinate only)"
    ),
    "technical.signal.range.pos.low": "price is in the lower range, near support",
    "technical.signal.range.pos.low_trend": (
        "price sits in the lower percentile within an active trend (not a bottom-fishing signal)"
    ),
    "technical.signal.range.pos.middle": "price is in the middle of the range",
    "technical.signal.obv.rising": "Rising versus the previous value",
    "technical.signal.obv.falling": "Falling versus the previous value",
    "technical.signal.volume_confirmation": "Aligned with the {direction} direction",
    "technical.signal.direction.bullish": "bullish",
    "technical.signal.direction.bearish": "bearish",
    "technical.signal.direction.neutral": "neutral",
    "technical.signal.funding.longs_pay": "Longs pay (absolute reading, no self percentile)",
    "technical.signal.funding.shorts_pay": "Shorts pay (absolute reading, no self percentile)",
    "technical.signal.flow.side_buy": "taker buying dominates (near the crowded high)",
    "technical.signal.flow.side_sell": "taker selling pressure (near the crowded low)",
    "technical.signal.flow.basis": (
        "Taker buy/sell ratio (1h) self percentile p{percentile:.0f}: {side}"
    ),
    "technical.signal.crowding.regime.high": "high volatility",
    "technical.signal.crowding.regime.normal": "normal volatility",
    "technical.signal.crowding.regime.low": "low volatility",
    "technical.signal.crowding.regime.unknown": "volatility undetermined",
    "technical.signal.crowding.side_longs": "longs crowded, watch for reversal",
    "technical.signal.crowding.side_shorts": "shorts crowded, watch for reversal",
    "technical.signal.crowding.basis": (
        "Market-wide long/short ratio {ratio} "
        "(self percentile p{percentile}; {regime} thresholds p{high}/p{low}): {side}"
    ),
    "technical.signal.sentiment_direction": "Overall sentiment direction: {direction}{suffix}",
    "technical.signal.sentiment_direction_cap": " (crowding reversal cap)",
    "technical.signal.oi.state.long_buildup": "fresh long buildup",
    "technical.signal.oi.state.short_buildup": "fresh short buildup",
    "technical.signal.oi.state.short_covering": "short covering",
    "technical.signal.oi.state.long_liquidation": "long liquidation",
    "technical.signal.oi.basis": (
        "Coin-denominated OI ({horizon}) {coin_chg:+.2f}% vs price {price_chg:+.2f}%: {label}"
    ),
    "technical.signal.spot_perp.vol_note": ", spot/perp vol {vol}",
    "technical.signal.spot_perp.state.spot_leading_buy": (
        "spot taker buying leads perp (genuine accumulation)"
    ),
    "technical.signal.spot_perp.state.aligned_buy": "spot and perp taker buying aligned",
    "technical.signal.spot_perp.state.spot_leading_sell": (
        "spot taker selling leads perp (spot distribution)"
    ),
    "technical.signal.spot_perp.state.aligned_sell": "spot and perp taker selling aligned",
    "technical.signal.spot_perp.state.perp_leverage_buy": (
        "perp-only aggressive buying without spot follow-through"
    ),
    "technical.signal.spot_perp.state.perp_leverage_sell": (
        "perp-only aggressive selling while spot holds steady"
    ),
    "technical.signal.spot_perp.basis": ("Spot buy share {spot} vs perp {perp}{vol_note}: {desc}"),
}
