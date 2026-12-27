"""Report assembly, quality, and canvas-readout copy."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "report.digest.not_object": "不是一个对象",
    "report.digest.extra_key": "多写的键 {field} 认不出",
    "report.digest.invalid_section": "第 {field} 节形状不合法",
    "report.quality.unsourced_number": (
        "{where}里出现 {number}，但这次发给模型的输入里找不到这个数字。"
        "四舍五入不算新数；请核对它的来源。"
    ),
    "report.quality.thesis_missing": (
        "终稿没有给出核心结论句（report_summary_thesis）：「分析结论」那格只显示占位句。"
    ),
    "report.quality.direction_conflict": (
        "模型结论方向是 {model_direction}，而系统执行方案是 "
        "{plan_direction}；两者不一致，请对照执行方案阅读。"
    ),
    "report.quality.dropped_levels": "关键价位结构不符合形状要求，已被系统丢弃：{reason}。",
    "report.quality.emphasis_exceeded": (
        "终稿的强调标记超出了预算（加粗全文 ≤6 且每章 ≤2，三种语义色各 ≤3），"
        "超限部分已剥掉标记、保留原文——正文因此比要求平淡一档。"
    ),
    "report.quality.digest_dropped": (
        "报告正文有内容没能读进来：{drops}。其余各章照常显示——"
        "缺失的那章在这份报告里就是不存在的，不是空章。"
    ),
    "report.quality.trigger_breaks_grade": (
        "{direction} 方案的评级是在参考价 {reference_price} 上算出来的"
        "（盈亏比 {reference_rr:.2f}，评级 {reference_grade}），"
        "而按下分析时的现价是 {current_price}；按现价成交时同一组止损与目标只有"
        "盈亏比 {trigger_rr:.2f}（评级 {trigger_grade}）。"
        "也就是说这个评级建立在一个方案自己的确认规则并不保证你能成交的价位上。"
    ),
    "report.confidence_unassessed": "未评估",
    "report.reference_missing": "未生成历史对比摘要。",
    "report.number_audit.where.summary": "分析结论",
    "report.number_audit.where.digest": "报告正文",
    "analysis.pop.direction_divergence": "技术面与情绪面背离：技术面偏{tech}但情绪面偏{sent}",
    "analysis.pop.long_short_conflict": "多空方向存在分歧，裁判未明确偏向",
    "analysis.pop.short_long.long": "多",
    "analysis.pop.short_long.short": "空",
    "report.strategic_bias.bullish": "偏多",
    "report.strategic_bias.bearish": "偏空",
    "report.strategic_bias.neutral": "中性",
    "report.tactical_bias.long": "偏多",
    "report.tactical_bias.short": "偏空",
    "report.tactical_bias.neutral": "观察",
    "report.strategic_tension.invalidated": (
        "生效中的战略基线卡在本次分析启动时已触线自动停用（{reason}），"
        "本次战术分析已完全按纯盘面独立完成。"
    ),
    "report.strategic_tension.conflict": (
        "战略-战术方向冲突：当前生效战略基线卡「{title}」偏置为"
        "「{bias}」，而本次战术盘面裁决为「{tactical}」；"
        "请按逆大周期战术博弈处理，严格收紧仓位与止损。"
    ),
    "report.strategic_tension.aligned": (
        "战略-战术同向共振：本次战术方向「{tactical}」与生效战略基线卡"
        "「{title}」（{bias}）保持一致。"
    ),
    "report.strategic_tension.referenced": (
        "本次分析参考了生效战略基线卡「{title}」（{bias}），当前战术裁决为「{tactical}」。"
    ),
    "report.price_ladder.system_structure": "系统结构",
    "report.canvas.dist_to_live": "距现价 {dist}",
    "report.canvas.side.above": "现价在线上方",
    "report.canvas.side.below": "现价在线下方",
    "report.canvas.side.at": "现价贴线",
    "report.canvas.price": "价位 {price}",
    "report.canvas.line_price": "线价 {price}",
    "report.canvas.anchored_vwap": "锚定 VWAP {price}",
    "report.canvas.channel": "通道 {base}–{parallel}",
    "report.canvas.width": "宽 {width}",
    "report.canvas.channel_pos.above": "上方",
    "report.canvas.channel_pos.below": "下方",
    "report.canvas.channel_pos.inside": "通道内",
    "report.canvas.channel_position": "价格在{pos}",
    "report.canvas.range": "区间 {lower}–{upper}",
    "report.canvas.height": "高 {height}",
    "report.canvas.range_pos.above": "上方",
    "report.canvas.range_pos.below": "下方",
    "report.canvas.range_pos.inside": "区间内",
    "report.canvas.range_position": "价格在{pos}",
    "report.canvas.from_to": "从 {start} 到 {end}",
    "report.canvas.change": "变动 {delta}",
    "report.canvas.span_unit.singular": "根",
    "report.canvas.span_unit.plural": "根",
    "report.canvas.span": "{count} {unit}",
    "report.canvas.entry": "入场 {price}",
    "report.canvas.target": "目标 {price}",
    "report.canvas.stop": "止损 {price}",
    "report.canvas.rr": "盈亏比 {rr}",
    "report.canvas.direction.long": "做多",
    "report.canvas.direction.short": "做空",
    "report.canvas.harmonic": "XABCD 比例 {ratios}",
    "report.canvas.bias.bullish": "看涨",
    "report.canvas.bias.bearish": "看跌",
    "report.canvas.pattern_outline": "上轨 {upper} · 下轨 {lower}",
    "report.canvas.elliott.singular": "艾略特 {count} 条腿",
    "report.canvas.elliott.plural": "艾略特 {count} 条腿",
    "report.canvas.fan.name.gann": "江恩扇形",
    "report.canvas.fan.name.fib": "斐波那契扇形",
    "report.canvas.fan.head.singular": "{name} {count} 条线",
    "report.canvas.fan.head.plural": "{name} {count} 条线",
    "report.canvas.fan.origin": "基点 {origin}",
    "report.canvas.fib_nearest": "最近 {ratio} 档 {price}",
}

TEXT_EN: dict[str, str] = {
    "report.digest.not_object": "not an object",
    "report.digest.extra_key": "unrecognized extra key {field}",
    "report.digest.invalid_section": "section {field} has an invalid shape",
    "report.quality.unsourced_number": (
        "{where} contains {number}, but that number cannot be found in the input "
        "sent to the model for this run. Rounding does not create a new number; "
        "check where it came from."
    ),
    "report.quality.thesis_missing": (
        "The final report has no core thesis sentence (report_summary_thesis); the "
        "Analysis conclusions cell only shows the placeholder."
    ),
    "report.quality.direction_conflict": (
        "The model conclusion is {model_direction}, while the system execution plan "
        "is {plan_direction}; read the report against the execution plan."
    ),
    "report.quality.dropped_levels": (
        "Structured levels did not meet the shape requirements and were dropped by "
        "the system: {reason}."
    ),
    "report.quality.emphasis_exceeded": (
        "The final report exceeded the emphasis budget (bold ≤6 overall and ≤2 per "
        "chapter, each semantic colour ≤3); the excess marks were stripped while "
        "the text was kept, so the body reads one notch flatter than requested."
    ),
    "report.quality.digest_dropped": (
        "Part of the report body could not be read in: {drops}. The other chapters "
        "still render; the missing chapter does not exist in this report rather than "
        "being an empty chapter."
    ),
    "report.quality.trigger_breaks_grade": (
        "The {direction} plan's grade was calculated at the reference price "
        "{reference_price} (R/R {reference_rr:.2f}, grade {reference_grade}), but "
        "the live price at analysis start was {current_price}; at the live price the "
        "same stop and targets only support R/R {trigger_rr:.2f} "
        "(grade {trigger_grade}). That grade therefore rests on a price the plan's own "
        "confirmation rule does not guarantee you can fill."
    ),
    "report.confidence_unassessed": "Not assessed",
    "report.reference_missing": "No historical comparison summary was generated.",
    "report.number_audit.where.summary": "Analysis conclusion",
    "report.number_audit.where.digest": "Report body",
    "analysis.pop.direction_divergence": (
        "Technical and sentiment readings diverge: technical leans {tech} "
        "while sentiment leans {sent}"
    ),
    "analysis.pop.long_short_conflict": "Long and short directions conflict; the judge did not pick a side",
    "analysis.pop.short_long.long": "long",
    "analysis.pop.short_long.short": "short",
    "report.strategic_bias.bullish": "bullish",
    "report.strategic_bias.bearish": "bearish",
    "report.strategic_bias.neutral": "neutral",
    "report.tactical_bias.long": "long",
    "report.tactical_bias.short": "short",
    "report.tactical_bias.neutral": "neutral",
    "report.strategic_tension.invalidated": (
        "Strategic anchor auto-invalidated before this run ({reason}); "
        "tactical analysis proceeded purely on chart structure."
    ),
    "report.strategic_tension.conflict": (
        "Strategic-tactical conflict: active anchor「{title}」is {bias}, "
        "whereas tactical chart verdict is {tactical}. Treat as counter-trend tactical play "
        "with tighter sizing and strict invalidation."
    ),
    "report.strategic_tension.aligned": (
        "Strategic-tactical alignment: tactical {tactical} aligns with active anchor "
        "「{title}」({bias})."
    ),
    "report.strategic_tension.referenced": (
        "Active strategic anchor「{title}」({bias}) was referenced while "
        "tactical ruling is {tactical}."
    ),
    "report.price_ladder.system_structure": "System structure",
    "report.canvas.dist_to_live": "distance to live {dist}",
    "report.canvas.side.above": "price above line",
    "report.canvas.side.below": "price below line",
    "report.canvas.side.at": "price at line",
    "report.canvas.price": "Price {price}",
    "report.canvas.line_price": "Line price {price}",
    "report.canvas.anchored_vwap": "Anchored VWAP {price}",
    "report.canvas.channel": "Channel {base}–{parallel}",
    "report.canvas.width": "width {width}",
    "report.canvas.channel_pos.above": "above",
    "report.canvas.channel_pos.below": "below",
    "report.canvas.channel_pos.inside": "inside",
    "report.canvas.channel_position": "price is {pos} the channel",
    "report.canvas.range": "Range {lower}–{upper}",
    "report.canvas.height": "height {height}",
    "report.canvas.range_pos.above": "above",
    "report.canvas.range_pos.below": "below",
    "report.canvas.range_pos.inside": "inside",
    "report.canvas.range_position": "price is {pos} the range",
    "report.canvas.from_to": "From {start} to {end}",
    "report.canvas.change": "change {delta}",
    "report.canvas.span_unit.singular": "bar",
    "report.canvas.span_unit.plural": "bars",
    "report.canvas.span": "{count} {unit}",
    "report.canvas.entry": "Entry {price}",
    "report.canvas.target": "target {price}",
    "report.canvas.stop": "stop {price}",
    "report.canvas.rr": "R/R {rr}",
    "report.canvas.direction.long": "long",
    "report.canvas.direction.short": "short",
    "report.canvas.harmonic": "XABCD ratios {ratios}",
    "report.canvas.bias.bullish": "bullish",
    "report.canvas.bias.bearish": "bearish",
    "report.canvas.pattern_outline": "Upper {upper} · lower {lower}",
    "report.canvas.elliott.singular": "Elliott {count} leg",
    "report.canvas.elliott.plural": "Elliott {count} legs",
    "report.canvas.fan.name.gann": "Gann fan",
    "report.canvas.fan.name.fib": "Fibonacci fan",
    "report.canvas.fan.head.singular": "{name} {count} line",
    "report.canvas.fan.head.plural": "{name} {count} lines",
    "report.canvas.fan.origin": "origin {origin}",
    "report.canvas.fib_nearest": "Nearest {ratio} level at {price}",
}
