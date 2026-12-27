"""Research facts copy."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "research.facts.rule.extreme_oversold_volume": (
        "日线 RSI14 ≤ {threshold} 且 20 日相对成交量 RVOL ≥ 1.5 倍"
    ),
    "research.facts.rule.extreme_overbought_volume": (
        "日线 RSI14 ≥ {threshold} 且 20 日相对成交量 RVOL ≥ 1.5 倍"
    ),
    "research.facts.rule.deep_drawdown": "距近 180 日滚动高点回撤 ≥ {threshold}%",
    "research.facts.rule.volatility_squeeze": "20 日实现波动率处于近 180 日最低 10% 分位",
    "research.facts.rule.ma200_breakdown": "日线收盘首次有效跌破 200 日均线",
    "research.facts.session.asia": "亚盘",
    "research.facts.session.europe": "欧盘",
    "research.facts.session.us": "美盘",
    "research.facts.session.transition": "尾盘过渡",
    "research.facts.breadth.regime.broad": "液态山寨普遍走强，风险偏好扩散",
    "research.facts.breadth.regime.defensive": "全市场广度收缩偏防御，注意资金向主流集中",
    "research.facts.breadth.regime.mixed": "结构分化轮动，精选相对强弱龙头",
    "research.facts.breadth.error.all_failed": "全部日线请求失败。",
    "research.facts.breadth.error.no_client": "行情客户端不可用。",
    "research.facts.breadth.error.no_liquid": "没有返回任何可用的 USDT 永续合约。",
    "research.facts.sim.realized": "按 {price} 减仓 {pct}%（{size}）。",
    "research.facts.sim.added": "按 {price} 加仓 {size}，合并均价 {avg}。",
    "research.facts.sim.moved_stop": "移动止损至 {stop}。",
    "research.facts.sim.stop_crossed_warning": (
        "注意：新止损价已被当前价位穿刺，实际执行可能立即触发。"
    ),
    "research.facts.sim.marginal_rr": (
        "从现价继续持有至目标的边际盈亏比已压缩至 {rr}R，需评估留仓性价比。"
    ),
}

TEXT_EN: dict[str, str] = {
    "research.facts.rule.extreme_oversold_volume": (
        "Daily RSI14 <= {threshold} and 20D RVOL >= 1.5x"
    ),
    "research.facts.rule.extreme_overbought_volume": (
        "Daily RSI14 >= {threshold} and 20D RVOL >= 1.5x"
    ),
    "research.facts.rule.deep_drawdown": "Drawdown >= {threshold}% from 180D rolling high",
    "research.facts.rule.volatility_squeeze": (
        "20D realized volatility in bottom 10% of 180D range"
    ),
    "research.facts.rule.ma200_breakdown": "First daily close breaking below 200D SMA",
    "research.facts.session.asia": "Asia",
    "research.facts.session.europe": "Europe",
    "research.facts.session.us": "US",
    "research.facts.session.transition": "Post-US",
    "research.facts.breadth.regime.broad": "Broad risk-on rotation across liquid alts",
    "research.facts.breadth.regime.defensive": (
        "Defensive breadth contraction; watch BTC dominance"
    ),
    "research.facts.breadth.regime.mixed": "Mixed selective rotation",
    "research.facts.breadth.error.all_failed": "All daily kline requests failed.",
    "research.facts.breadth.error.no_client": "Market client unavailable.",
    "research.facts.breadth.error.no_liquid": "No liquid USDT perpetual symbols returned.",
    "research.facts.sim.realized": "Realized {pct}% ({size}) at {price}.",
    "research.facts.sim.added": "Added {size} at {price}; new average {avg}.",
    "research.facts.sim.moved_stop": "Moved stop loss to {stop}.",
    "research.facts.sim.stop_crossed_warning": (
        "Warning: new stop is already crossed by current price."
    ),
    "research.facts.sim.marginal_rr": (
        "Marginal RR from current price to target has compressed to {rr}R."
    ),
}
