"""Cross-domain copy: labels, separators, router errors."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "direction.long": "偏多",
    "direction.short": "偏空",
    "direction.neutral": "观察",
    "direction.watch": "观察",
    "role.technical": "技术面分析",
    "role.sentiment": "市场情绪分析",
    "role.long": "多头角色",
    "role.short": "空头角色",
    "role.judge": "裁判综合",
    "role.evaluator": "质量评估",
    "role.finalreporter": "终审报告",
    "format.list_separator": "、",
    "format.sentence_separator": "；",
    "format.parenthesized": "（{note}）",
    "position.summary": (
        "{symbol} {direction}方案，按本金 {account_capital} 和风险 {risk_per_trade} "
        "估算名义仓位 {suggested_notional}。"
    ),
    "position.direction.long": "做多",
    "position.direction.short": "做空",
    "position.direction.neutral": "观望",
    "position.watch.summary": "{symbol} {direction}仅观察：{reason}。",
    "position.watch.reason.no_directional_bias": "无方向偏向",
    "position.watch.reason.invalid_stop_distance": "止损距离无效",
    "position.watch.reason.wrong_side": "止损或目标位于入场价错误一侧",
    "position.watch.reason.rounds_to_zero": "折算数量不足最小精度",
    "position.watch.reason.rr_below": "盈亏比低于 {min_rr}",
    "alerts.not_found": "未找到该触价提醒。",
    "alerts.invalid_symbol": "交易对代码无效。",
    "alerts.limit_exceeded": "本机触价提醒已达上限（{max} 条），请先清理旧提醒。",
    "alerts.invalid_price": "提醒价格无效。",
    "recognition.invalid_symbol": "交易对代码无效。",
    "recognition.invalid_timeframe": "不支持的 K 线周期。",
    "research.router.not_found": "未找到对应的{entity}（{entity_id}）。",
    "research.router.shutting_down": "网关正在关闭，暂不接受新的研究同步任务。",
    "research.router.sync_active": "已有研究同步任务正在运行。",
    "research.router.run_shutting_down": "网关正在关闭，暂不接受新的战略研究任务。",
    "research.router.run_active": "已有战略研究任务正在运行。",
    "validation.trailing_punctuation_regex": " (?=[，。；：！？、）)])",
    "report.asset_note_parentheses": "（{note}）",
}

TEXT_EN: dict[str, str] = {
    "direction.long": "Long",
    "direction.short": "Short",
    "direction.neutral": "Watch",
    "direction.watch": "Watch",
    "role.technical": "Technical",
    "role.sentiment": "Sentiment",
    "role.long": "Long",
    "role.short": "Short",
    "role.judge": "Judge",
    "role.evaluator": "Evaluator",
    "role.finalreporter": "Final Reporter",
    "format.list_separator": ", ",
    "format.sentence_separator": "; ",
    "format.parenthesized": "({note})",
    "position.summary": (
        "{symbol} {direction} setup. "
        "Based on capital {account_capital} and risk {risk_per_trade}, "
        "the estimated notional size is {suggested_notional}."
    ),
    "position.direction.long": "long",
    "position.direction.short": "short",
    "position.direction.neutral": "neutral",
    "position.watch.summary": "{symbol} {direction} watch-only: {reason}.",
    "position.watch.reason.no_directional_bias": "no directional bias",
    "position.watch.reason.invalid_stop_distance": "invalid stop distance",
    "position.watch.reason.wrong_side": "stop/target on the wrong side of entry",
    "position.watch.reason.rounds_to_zero": "position size rounds down to zero",
    "position.watch.reason.rr_below": "RR below {min_rr}",
    "alerts.not_found": "Price alert not found.",
    "alerts.invalid_symbol": "Invalid symbol.",
    "alerts.limit_exceeded": ("Maximum of {max} price alerts reached; delete old alerts first."),
    "alerts.invalid_price": "Invalid alert price.",
    "recognition.invalid_symbol": "Invalid symbol.",
    "recognition.invalid_timeframe": "Unsupported timeframe.",
    "research.router.not_found": "{entity} {entity_id} not found.",
    "research.router.shutting_down": (
        "Gateway is shutting down and cannot start a new research sync job."
    ),
    "research.router.sync_active": "A research sync job is already running.",
    "research.router.run_shutting_down": (
        "Gateway is shutting down and cannot start a new strategic research run."
    ),
    "research.router.run_active": "A strategic research run is already running.",
    "validation.trailing_punctuation_regex": " (?=[,.;:!?)）\\]])",
    "report.asset_note_parentheses": "({note})",
}
