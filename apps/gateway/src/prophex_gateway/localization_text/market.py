"""Market, stream, and macro copy."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "macro.regime.crypto_independent": "加密内生定价",
    "macro.regime.equity_risk_sync": "美股风险偏好同步",
    "macro.regime.gold_hedge_sync": "黄金避险同步",
    "macro.regime.cross_asset_drain": "跨资产流动性同步抽水",
    "macro.regime.insufficient": "跨资产相关性待同步",
    "macro.pressure.tailwind": "宏观风压温和顺风",
    "macro.pressure.tightening": "利率与波动率紧缩承压",
    "macro.pressure.credit_stress": "高收益信用利差预警",
    "macro.pressure.unknown": "宏观利率序列尚未缓存",
    "macro.summary": "{regime}；{pressure}。",
    "macro.fred.dgs10": "美债 10Y 名义利率",
    "macro.fred.dfii10": "美债 10Y 实际利率",
    "macro.fred.t10y2y": "美债 10Y-2Y 利差",
    "macro.fred.dtwrexbgs": "广义美元指数",
    "macro.fred.vixcls": "标普波动率 VIX",
    "macro.fred.bamlh0a0hym2": "高收益信用利差 OAS",
    "macro.fred.dexjpus": "美元/日元",
    "macro.fred.dexchus": "美元/人民币",
    "macro.fed_net_liquidity.label": "美联储净流动性",
    "macro.fed_net_liquidity.unit": "万亿美元",
    "macro.cross.ndx": "纳斯达克 100",
    "macro.cross.gspc": "标普 500",
    "macro.cross.gcf": "COMEX 黄金",
    "macro.cross.soxx": "半导体 ETF (SOXX)",
    "macro.cross.xlu": "公用事业 ETF (XLU)",
    "macro.cross.hyg": "高收益债 ETF (HYG)",
    "macro.cross.ief": "美债 7-10Y ETF (IEF)",
    "macro.cross.ashr": "沪深 300 ETF (ASHR)",
    "market.forming.dir.bullish": "急涨异动",
    "market.forming.dir.bearish": "急跌异动",
    "market.forming.dir.none": "宽幅剧烈波动",
    "market.forming.edge.above_resistance": "，且已上穿已收盘阻力上沿",
    "market.forming.edge.below_support": "，且已下破已收盘支撑下沿",
    "market.forming.summary": (
        "当前 {timeframe} 未收盘根（已走 {elapsed}）出现盘中{direction}："
        "根内涨跌 {change}（相对前收盘偏离 {dev:+.2f} 倍 ATR{edge}）；"
        "已收盘结构未改写，需按盘中突变风险复核赔率与止损。"
    ),
    "market.stream.separator": "；",
    "recognition.intrabar.breached": "盘中实时价 {price} 已越过该已收盘结构边界",
}

TEXT_EN: dict[str, str] = {
    "macro.regime.crypto_independent": "Crypto-native pricing",
    "macro.regime.equity_risk_sync": "Equity risk-sync regime",
    "macro.regime.gold_hedge_sync": "Gold/hedge sync regime",
    "macro.regime.cross_asset_drain": "Cross-asset liquidity drain",
    "macro.regime.insufficient": "Macro correlation cache pending",
    "macro.pressure.tailwind": "macro liquidity tailwind",
    "macro.pressure.tightening": "rates/volatility tightening",
    "macro.pressure.credit_stress": "credit spread stress warning",
    "macro.pressure.unknown": "macro rates uncached",
    "macro.summary": "{regime}; {pressure}.",
    "macro.fred.dgs10": "US 10Y Treasury",
    "macro.fred.dfii10": "US 10Y TIPS Real Yield",
    "macro.fred.t10y2y": "US 10Y-2Y Treasury Spread",
    "macro.fred.dtwrexbgs": "Broad USD Index",
    "macro.fred.vixcls": "CBOE VIX",
    "macro.fred.bamlh0a0hym2": "US High Yield OAS",
    "macro.fred.dexjpus": "USD/JPY",
    "macro.fred.dexchus": "USD/CNY",
    "macro.fed_net_liquidity.label": "Fed Net Liquidity",
    "macro.fed_net_liquidity.unit": "T USD",
    "macro.cross.ndx": "Nasdaq 100",
    "macro.cross.gspc": "S&P 500",
    "macro.cross.gcf": "Gold Futures (COMEX)",
    "macro.cross.soxx": "Semiconductors ETF (SOXX)",
    "macro.cross.xlu": "US Utilities ETF (XLU)",
    "macro.cross.hyg": "US High Yield ETF (HYG)",
    "macro.cross.ief": "US 7-10Y Treasury ETF (IEF)",
    "macro.cross.ashr": "China A-Shares ETF (ASHR)",
    "market.forming.dir.bullish": "upside surge",
    "market.forming.dir.bearish": "downside selloff",
    "market.forming.dir.none": "wide-range swing",
    "market.forming.edge.above_resistance": "; breached closed-bar resistance",
    "market.forming.edge.below_support": "; breached closed-bar support",
    "market.forming.summary": (
        "Forming {timeframe} bar ({elapsed} elapsed) shows intrabar {direction}: "
        "{change} ({dev:+.2f}x ATR from last close{edge}). "
        "Closed-bar structure is unchanged; treat as live regime-shift risk."
    ),
    "market.stream.separator": "; ",
    "recognition.intrabar.breached": "Live price {price} breached closed-bar boundary",
}
