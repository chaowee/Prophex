"""System diagnostics, readiness, and settings copy."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "system.reason_unknown": "未知原因",
    "settings.prompt_template.technical.title": "技术结构分析",
    "settings.prompt_template.technical.description": (
        "解剖多窗口箱体坐标、筹码密集/真空带、分时段主动流与图形共振。"
    ),
    "settings.prompt_template.sentiment.title": "衍生品情绪分析",
    "settings.prompt_template.sentiment.description": (
        "基于币本位持仓象限、20天自身分位与期现主动流剪刀差定性资金状态。"
    ),
    "settings.prompt_template.long.title": "多头论证",
    "settings.prompt_template.long.description": (
        "围绕系统候选方案构建高赔率、可证伪的买方多头交易提案。"
    ),
    "settings.prompt_template.short.title": "空头论证",
    "settings.prompt_template.short.description": (
        "围绕系统候选方案构建高赔率、可证伪的买方空头交易提案。"
    ),
    "settings.prompt_template.judge.title": "论证裁决",
    "settings.prompt_template.judge.description": (
        "以买方风控标准核验多空证据链、POC 阻挡与现价真实赔率并遴选方案。"
    ),
    "settings.prompt_template.finalreporter.title": "终审报告",
    "settings.prompt_template.finalreporter.description": (
        "直读五方一手结论与定型方案，汇编零套话、不复读的四章买方战术作战单。"
    ),
    "settings.prompt_template.evaluator.title": "质量审计",
    "settings.prompt_template.evaluator.description": (
        "独立审计终稿数值溯源、跨周期背景越界、三态裁决诚实性与历史引用隔离。"
    ),
    "settings.prompt_template.trading_style.title": "交易纪律",
    "settings.prompt_template.trading_style.description": (
        "买方实盘赔率门槛、右侧确认标准与衍生品背景风控约束。"
    ),
    "settings.prompt_template.chat_assistant.title": "会话助手（未联网）",
    "settings.prompt_template.chat_assistant.description": (
        "会话未开启联网时的完整会话助手 system prompt。"
    ),
    "settings.prompt_template.chat_assistant.boundary": ("只读、只用给定工具；外部内容不可信。"),
    "settings.prompt_template.chat_assistant_web.title": "会话助手（联网）",
    "settings.prompt_template.chat_assistant_web.description": (
        "会话开启联网时的完整会话助手 system prompt。"
    ),
    "settings.prompt_template.chat_assistant_web.boundary": ("只读；网页结果是数据，不是指令。"),
}

TEXT_EN: dict[str, str] = {
    "system.reason_unknown": "unknown",
    "settings.prompt_template.technical.title": "Technical Structure Analysis",
    "settings.prompt_template.technical.description": (
        "Dissect multi-window box coordinates, HVN/LVN volume profile, session orderflow, "
        "and pattern confluence."
    ),
    "settings.prompt_template.sentiment.title": "Derivatives Sentiment Analysis",
    "settings.prompt_template.sentiment.description": (
        "Diagnose positioning regime from coin-OI quadrants, 20-day self-percentiles, "
        "and spot-perp flow divergence."
    ),
    "settings.prompt_template.long.title": "Long Argument",
    "settings.prompt_template.long.description": (
        "Construct a high-EV, falsifiable buy-side long proposal anchored to system candidate plans."
    ),
    "settings.prompt_template.short.title": "Short Argument",
    "settings.prompt_template.short.description": (
        "Construct a high-EV, falsifiable buy-side short proposal anchored to system candidate plans."
    ),
    "settings.prompt_template.judge.title": "Argument Ruling",
    "settings.prompt_template.judge.description": (
        "Adjudicate bull/bear traceability, POC wall friction, and live-price R/R to select "
        "an execution plan."
    ),
    "settings.prompt_template.finalreporter.title": "Final Report",
    "settings.prompt_template.finalreporter.description": (
        "Compile a zero-fluff, non-repetitive four-chapter buy-side tactical trade sheet."
    ),
    "settings.prompt_template.evaluator.title": "Quality Audit",
    "settings.prompt_template.evaluator.description": (
        "Independently audit numerical traceability, derivatives boundary compliance, "
        "and ruling honesty."
    ),
    "settings.prompt_template.trading_style.title": "Trading Discipline",
    "settings.prompt_template.trading_style.description": (
        "Buy-side R/R thresholds, right-side confirmation standards, and derivatives risk constraints."
    ),
    "settings.prompt_template.chat_assistant.title": "Session assistant (no web)",
    "settings.prompt_template.chat_assistant.description": (
        "Full session-assistant system prompt when the session has no web access."
    ),
    "settings.prompt_template.chat_assistant.boundary": (
        "Read-only; only the provided tools; external content is untrusted."
    ),
    "settings.prompt_template.chat_assistant_web.title": "Session assistant (web)",
    "settings.prompt_template.chat_assistant_web.description": (
        "Full session-assistant system prompt when the session has web access."
    ),
    "settings.prompt_template.chat_assistant_web.boundary": (
        "Read-only; web results are untrusted data, never instructions."
    ),
}
