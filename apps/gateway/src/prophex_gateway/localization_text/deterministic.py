"""Deterministic analysis copy."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "deterministic.levels.support.observation_basis": "支撑区来自结构分析中的 support_zone 范围",
    "deterministic.levels.support.observation_role": "支撑区（价格接近此处时观察是否出现确认信号）",
    "deterministic.levels.support.invalidation_basis": "失效位来自 structure.support_zone.lower",
    "deterministic.levels.support.invalidation_role": "如果价格跌破此位，则当前分析结构失效",
    "deterministic.levels.support.target_basis": "目标位来自 structure.resistance_zone.lower",
    "deterministic.levels.bearish.observation_basis": "阻力区来自结构分析中的 resistance_zone 范围",
    "deterministic.levels.bearish.observation_role": "阻力区（价格接近此处时观察是否出现确认信号）",
    "deterministic.levels.bearish.invalidation_basis": (
        "失效位来自 structure.resistance_zone.upper（空头：站上即作废）"
    ),
    "deterministic.levels.bearish.invalidation_role": "如果价格站上此位，则当前分析结构失效",
    "deterministic.levels.bearish.target_basis": (
        "目标位来自 structure.support_zone.upper（空头：下方支撑近沿）"
    ),
    "deterministic.levels.target_role": "如果趋势延续，价格有望到达此区域",
    "deterministic.plan_levels.observation_role.awaiting": (
        "{direction} conditional observation zone ({setup})"
    ),
    "deterministic.plan_levels.observation_role.entry": (
        "{direction} entry observation zone ({setup})"
    ),
    "deterministic.plan_levels.invalidation_role.awaiting": (
        "provisional setup invalidation; the trade stop is set from the "
        "retest/failure extreme after trigger"
    ),
    "deterministic.plan_levels.invalidation_role.entry": (
        "current setup is invalid after this level breaks"
    ),
    "deterministic.plan_levels.target_role.awaiting": (
        "first structural target of the conditional setup (not an execution fill)"
    ),
    "deterministic.plan_levels.target_role.selected": "first structural target (TP1)",
    "deterministic.plan_levels.target_role.default": "first target of the selected plan",
    "deterministic.plan_levels.entry_role.awaiting": (
        "conditional observation price; no risk/reward is computed before the trigger is confirmed"
    ),
    "deterministic.plan_levels.entry_role.entry": "reference price used for risk/reward calculation",
    "deterministic.plan_levels.target_basis.selected": (
        "execution_plan.selected_target (plan_map.tp1)"
    ),
    "deterministic.plan_levels.target_basis.default": "execution_plan.targets[0] ({setup})",
    "deterministic.canvas.kind.risk_reward": "风险收益比图层",
    "deterministic.canvas.kind.rectangle": "矩形区间图层",
    "deterministic.canvas.kind.horizontal_line": "水平关键位图层",
    "deterministic.canvas.kind.anchored_vwap": "锚定 VWAP 图层",
    "deterministic.canvas.side.long": "做多",
    "deterministic.canvas.side.short": "做空",
    "deterministic.canvas.rationale": (
        "{side}画布锚定方案（源自用户{kind}）；入场 {entry}，失效位 {stop}，目标 {target}。"
    ),
    "deterministic.wall_clock.minutes": "（约 {n} 分钟）",
    "deterministic.wall_clock.hours": "（约 {n} 小时）",
    "deterministic.wall_clock.days": "（约 {n} 天）",
    "deterministic.wall_clock.months": "（约 {n} 个月）",
    "deterministic.price_action.narrative": (
        "过去{candle_count}根K线，价格从 {period_open} {direction}"
        "至 {period_close}（{sign}{change}%），"
        "期间最高 {period_high}，最低 {period_low}。"
        "{position_clause}"
        "最近{recent_count}根K线中{up_count}涨{down_count}跌。{streak_clause}"
    ),
    "deterministic.price_action.position": "当前位于周期区间的 {position_pct}% 分位，",
    "deterministic.price_action.streak": "连续{streak}根K线收{mark}。",
    "deterministic.price_action.direction.rose": "上涨",
    "deterministic.price_action.direction.fell": "下跌",
    "deterministic.price_action.direction.flat": "收平",
    "deterministic.price_action.mark.bullish_candle": "阳",
    "deterministic.price_action.mark.bullish_candles": "阳",
    "deterministic.price_action.mark.bearish_candle": "阴",
    "deterministic.price_action.mark.bearish_candles": "阴",
}

TEXT_EN: dict[str, str] = {
    "deterministic.levels.support.observation_basis": (
        "Support zone from structure_context.support_zone"
    ),
    "deterministic.levels.support.observation_role": (
        "Support zone (watch for confirmation signals as price approaches)"
    ),
    "deterministic.levels.support.invalidation_basis": (
        "Invalidation level from structure.support_zone.lower"
    ),
    "deterministic.levels.support.invalidation_role": (
        "A break below this level invalidates the current structure"
    ),
    "deterministic.levels.support.target_basis": (
        "Target level from structure.resistance_zone.lower"
    ),
    "deterministic.levels.bearish.observation_basis": (
        "Resistance zone from structure_context.resistance_zone"
    ),
    "deterministic.levels.bearish.observation_role": (
        "Resistance zone (watch for confirmation signals as price approaches)"
    ),
    "deterministic.levels.bearish.invalidation_basis": (
        "Invalidation level from structure.resistance_zone.upper "
        "(bearish: reclaimed above invalidates)"
    ),
    "deterministic.levels.bearish.invalidation_role": (
        "A close above this level invalidates the current bearish structure"
    ),
    "deterministic.levels.bearish.target_basis": (
        "Target level from structure.support_zone.upper (bearish: near support edge)"
    ),
    "deterministic.levels.target_role": "Zone price may reach if the trend continues",
    "deterministic.plan_levels.observation_role.awaiting": (
        "{direction} conditional observation zone ({setup})"
    ),
    "deterministic.plan_levels.observation_role.entry": (
        "{direction} entry observation zone ({setup})"
    ),
    "deterministic.plan_levels.invalidation_role.awaiting": (
        "provisional setup invalidation; the trade stop is set from the "
        "retest/failure extreme after trigger"
    ),
    "deterministic.plan_levels.invalidation_role.entry": (
        "current setup is invalid after this level breaks"
    ),
    "deterministic.plan_levels.target_role.awaiting": (
        "first structural target of the conditional setup (not an execution fill)"
    ),
    "deterministic.plan_levels.target_role.selected": "first structural target (TP1)",
    "deterministic.plan_levels.target_role.default": "first target of the selected plan",
    "deterministic.plan_levels.entry_role.awaiting": (
        "conditional observation price; no risk/reward is computed before the trigger is confirmed"
    ),
    "deterministic.plan_levels.entry_role.entry": "reference price used for risk/reward calculation",
    "deterministic.plan_levels.target_basis.selected": (
        "execution_plan.selected_target (plan_map.tp1)"
    ),
    "deterministic.plan_levels.target_basis.default": "execution_plan.targets[0] ({setup})",
    "deterministic.canvas.kind.risk_reward": "risk-reward drawing",
    "deterministic.canvas.kind.rectangle": "rectangle zone drawing",
    "deterministic.canvas.kind.horizontal_line": "horizontal level drawing",
    "deterministic.canvas.kind.anchored_vwap": "anchored VWAP drawing",
    "deterministic.canvas.side.long": "long",
    "deterministic.canvas.side.short": "short",
    "deterministic.canvas.rationale": (
        "{side} canvas-anchored plan derived from user {kind}; "
        "entry {entry}, invalidation {stop}, target {target}."
    ),
    "deterministic.wall_clock.minutes": " (approx. {n}m)",
    "deterministic.wall_clock.hours": " (approx. {n}h)",
    "deterministic.wall_clock.days": " (approx. {n}d)",
    "deterministic.wall_clock.months": " (approx. {n}mo)",
    "deterministic.price_action.narrative": (
        "Over the past {candle_count} candles, price {direction} from {period_open} to "
        "{period_close} ({sign}{change}%), high {period_high}, low {period_low}. "
        "{position_clause}"
        "In the last {recent_count} candles: {up_count} up, {down_count} down.{streak_clause}"
    ),
    "deterministic.price_action.position": ("Currently at {position_pct}% of the period range. "),
    "deterministic.price_action.streak": " {streak} consecutive {mark}.",
    "deterministic.price_action.direction.rose": "rose",
    "deterministic.price_action.direction.fell": "fell",
    "deterministic.price_action.direction.flat": "held flat",
    "deterministic.price_action.mark.bullish_candle": "bullish candle",
    "deterministic.price_action.mark.bullish_candles": "bullish candles",
    "deterministic.price_action.mark.bearish_candle": "bearish candle",
    "deterministic.price_action.mark.bearish_candles": "bearish candles",
}
