"""Evidence-line copy."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "evidence.percentile_suffix": "，自身分位 {rank}",
    "evidence.funding_rate": "资金费率当前为 {value}，变化 {change}",
    "evidence.open_interest_change": "持仓量窗口变化 {value}",
    "evidence.global_long_short": "全市场多空比 {value}，变化 {change}{suffix}",
    "evidence.taker_5m": "主动买卖比(5m) {value}，变化 {change}",
    "evidence.taker_1h": "主动买卖比(1h) {value}{suffix}",
}

TEXT_EN: dict[str, str] = {
    "evidence.percentile_suffix": ", self percentile {rank}",
    "evidence.funding_rate": "Current funding rate {value}, change {change}",
    "evidence.open_interest_change": "Open interest window change {value}",
    "evidence.global_long_short": "Global long/short ratio {value}, change {change}{suffix}",
    "evidence.taker_5m": "Taker buy/sell ratio (5m) {value}, change {change}",
    "evidence.taker_1h": "Taker buy/sell ratio (1h) {value}{suffix}",
}
