"""Chat and tool-result copy."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "chat.reference.timeframe.15m": "15分",
    "chat.reference.timeframe.30m": "30分",
    "chat.reference.timeframe.1h": "1小时",
    "chat.reference.timeframe.2h": "2小时",
    "chat.reference.timeframe.4h": "4小时",
    "chat.reference.timeframe.6h": "6小时",
    "chat.reference.timeframe.8h": "8小时",
    "chat.reference.timeframe.12h": "12小时",
    "chat.reference.timeframe.1d": "1天",
    "chat.reference.timeframe.3d": "3天",
    "chat.reference.timeframe.1w": "1周",
    "chat.reference.strategic_memo_prefix": "战略研报",
    "chat.reference.title_suffix": " · {title}",
    "chat.summary.header": "【早期对话压缩摘要（其后对话从本摘要继续）】",
    "chat.summary.referenced_report_ids": "\n【涉及的报告 ID：{joined}】",
    "chat.reference.unavailable": "【引用报告 {report_id}：不可用（{reason}）】",
    "chat.reference.strategic_title": "【引用战略研报 {report_id}（研报正文与确定性物证快照）】",
    "chat.reference.inputs_unavailable": (
        "【引用报告 {report_id}（引用时刻的成品；输入快照不可用：{reason}）】"
    ),
    "chat.reference.complete": "【引用报告 {report_id}（引用时刻的成品与输入快照）】",
    "chat.compaction.pruned_marker": (
        "\n\n【工具结果已裁剪：原 {chars} 字符，仅保留首尾；"
        "需要完整内容请重新调用工具或缩小区间】\n\n"
    ),
    "chat.projection.system_notice_prefix": "[系统提醒]",
    "chat.user_message.vision_unsupported": (
        "[用户发送了 {count} 张图片；当前模型不支持读图，图片未随本轮发送。]"
    ),
    "chat.user_message.images_missing": "[有 {count} 张图片文件缺失，未能随本轮发送。]",
    "chat.prompt.workspace_view_header": "[当前工作台视图]",
    "chat.prompt.workspace_symbol": "交易对：{symbol}",
    "chat.prompt.workspace_timeframe": "图表周期：{timeframe}",
    "chat.prompt.workspace_view_instruction": (
        "{parts}。用户未显式指明标的或周期时默认参考该视图；"
        "若用户消息或引用报告另有指明，以用户明确内容为准。"
    ),
    "analysis.retry_hint.json_only": (
        "上一次输出解析失败（{reason}）。"
        "只返回一个合法 JSON 对象，不要 Markdown 围栏、不要附加文字。"
    ),
    "analysis.retry_hint.truncated_suffix": (" 上一次输出被截断：请压缩篇幅，确保 JSON 完整闭合。"),
    "analysis.retry_hint.default_reason": "格式非法",
    "chat.tool.outcome.cancelled": "turn 已停止，工具未执行",
    "chat.tool.outcome.unknown_tool": "没有名为 {tool} 的工具",
    "chat.tool.outcome.web_disabled": "本会话没有开启联网",
    "chat.tool.outcome.invalid_arguments": "{reason}",
    "chat.tool.outcome.tool_failed": "工具执行失败：{reason}",
    "chat.tool.outcome.tool_timeout": "{tool} 超过 {seconds:g} 秒未完成，已放弃",
    "chat.tool.outcome.no_data": "本地行情库没有该请求所需的数据。",
    "chat.tool.outcome.no_data.market_reason": "{symbol} 当前没有行情快照：{reason}",
    "chat.tool.outcome.no_data.market_missing": (
        "{symbol} 当前没有行情快照（可能不在自选、也从未刷新过）"
    ),
    "chat.tool.outcome.no_data.kline_range": (
        "本地行情库在该区间没有数据；需要更早的区间请先在行情页加载。"
    ),
    "chat.tool.outcome.no_data.technical_facts": "{symbol} {timeframe} 本地没有可用行情：{reason}",
    "chat.tool.outcome.payload_too_large": (
        "单根 K 线超过 1MB 上限，无法返回；请缩小到更小的时间粒度或区间。"
    ),
    "chat.tool.outcome.not_collected": (
        "{symbol} 当前没有已采集的衍生品数据；它会在后台预热、行情下载或分析运行时采集，"
        "本助手不现场采集。"
    ),
    "chat.tool.outcome.report_not_found": "没有报告 {report_id}",
    "chat.tool.outcome.web_not_configured": "没有配置 DeepSeek API key，联网不可用",
    "chat.tool.outcome.fetch_budget_exhausted": "本轮的网页抓取配额（3 页）已用完",
    "chat.tool.outcome.invalid_response_shape": "Fetch 返回里没有正文",
    "chat.tool.outcome.invalid_response_json": "{detail}",
    "chat.tool.outcome.response_too_large": "{detail}",
    "chat.tool.outcome.invalid_credentials": "API key 含非法控制字符",
    "chat.tool.outcome.invalid_url": "{detail}",
    "chat.tool.outcome.proxy_error": "{detail}",
    "chat.tool.outcome.request_timeout": "{detail}",
    "chat.tool.outcome.network_error": "{detail}",
    "chat.tool.outcome.redirect_rejected": "{detail}",
    "chat.tool.outcome.http_error": "{detail}",
    "chat.tool.outcome.recognition_unavailable": "图表识别服务未就绪",
    "chat.tool.outcome.research_facts_unavailable": "研究服务未就绪",
    "chat.tool.outcome.research_facts_unavailable.diff": "研究与复盘差分服务未就绪",
    "chat.tool.outcome.research_facts_unavailable.position": "持仓推演服务未就绪",
    "chat.tool.outcome.research_facts_unavailable.stats": "本地研究统计算子未就绪",
    "chat.tool.outcome.research_facts_unavailable.breadth": "全市场广度与选美扫描服务未就绪",
    "chat.tool.outcome.research_facts_unavailable.macro": "宏观与复盘聚合服务未就绪",
    "chat.tool.outcome.outcome_unavailable": "事后核验服务未就绪",
    "chat.tool.outcome.alerts_unavailable": "本机触价提醒服务未就绪",
    "chat.tool.outcome.watchlist_unavailable": "自选列表服务未就绪",
    "chat.tool.outcome.position_unavailable": "仓位测算服务未就绪",
    "chat.tool.outcome.entry_price_unavailable": (
        "未提供 entry_price，且本地暂无 {symbol} 缓存报价；请显式指定入场价。"
    ),
    "chat.tool.outcome.invalid_position_params": (
        "仓位参数无效：资金、风险比例与价格必须为正有限数值。"
    ),
    "chat.tool.outcome.TOOL_OUTCOME_UNKNOWN": (
        "工具调用在记录后被中断，没有结果；只读工具可安全重试。"
    ),
    "chat.tool.outcome.TOOL_NOT_STARTED": ("工具调用在记录前被中断，没有执行；需要时可重试。"),
}

TEXT_EN: dict[str, str] = {
    "chat.reference.timeframe.15m": "15m",
    "chat.reference.timeframe.30m": "30m",
    "chat.reference.timeframe.1h": "1h",
    "chat.reference.timeframe.2h": "2h",
    "chat.reference.timeframe.4h": "4h",
    "chat.reference.timeframe.6h": "6h",
    "chat.reference.timeframe.8h": "8h",
    "chat.reference.timeframe.12h": "12h",
    "chat.reference.timeframe.1d": "1d",
    "chat.reference.timeframe.3d": "3d",
    "chat.reference.timeframe.1w": "1w",
    "chat.reference.strategic_memo_prefix": "Strategic Memo",
    "chat.reference.title_suffix": " · {title}",
    "chat.summary.header": "[Earlier conversation summary (the conversation continues from this summary)]",
    "chat.summary.referenced_report_ids": "\n[Referenced report IDs: {joined}]",
    "chat.reference.unavailable": "[Referenced report {report_id}: unavailable ({reason})]",
    "chat.reference.strategic_title": (
        "[Referenced strategic research memo {report_id} (memo and deterministic evidence snapshot)]"
    ),
    "chat.reference.inputs_unavailable": (
        "[Referenced report {report_id} (report output at reference time; input snapshot "
        "unavailable: {reason})]"
    ),
    "chat.reference.complete": (
        "[Referenced report {report_id} (report output and input snapshot at reference time)]"
    ),
    "chat.compaction.pruned_marker": (
        "\n\n[Tool output pruned: originally {chars} chars, kept head and tail only; "
        "re-call the tool or narrow the range for full content]\n\n"
    ),
    "chat.projection.system_notice_prefix": "[System notice]",
    "chat.user_message.vision_unsupported": (
        "[The user attached {count} image(s); the current model does not support vision, "
        "so the image(s) were not sent in this turn.]"
    ),
    "chat.user_message.images_missing": (
        "[{count} image file(s) are missing and could not be sent in this turn.]"
    ),
    "chat.prompt.workspace_view_header": "[Current Workspace View]",
    "chat.prompt.workspace_symbol": "Symbol: {symbol}",
    "chat.prompt.workspace_timeframe": "Chart timeframe: {timeframe}",
    "chat.prompt.workspace_view_instruction": (
        "{parts}. Use this view as the default context when the user omits a "
        "symbol or timeframe, unless the user's message or referenced reports specify otherwise."
    ),
    "analysis.retry_hint.json_only": (
        "Your previous output could not be parsed as JSON ({reason}). "
        "Return exactly one valid JSON object — no Markdown fences, no extra text."
    ),
    "analysis.retry_hint.truncated_suffix": (
        " Your previous output was truncated; compress the content and make sure "
        "the JSON closes completely."
    ),
    "analysis.retry_hint.default_reason": "invalid format",
    "chat.tool.outcome.cancelled": "The turn was stopped; tools were not run.",
    "chat.tool.outcome.unknown_tool": "No tool named {tool} exists.",
    "chat.tool.outcome.web_disabled": "Web access is off for this session.",
    "chat.tool.outcome.invalid_arguments": "Tool arguments failed validation: {reason}",
    "chat.tool.outcome.tool_failed": "The tool execution failed: {reason}",
    "chat.tool.outcome.tool_timeout": (
        "{tool} did not finish within {seconds:g}s and was abandoned."
    ),
    "chat.tool.outcome.no_data": "The local data store has nothing for this request.",
    "chat.tool.outcome.no_data.market_reason": (
        "{symbol} currently has no market snapshot: {reason}"
    ),
    "chat.tool.outcome.no_data.market_missing": (
        "{symbol} currently has no market snapshot (it may not be watched or refreshed yet)"
    ),
    "chat.tool.outcome.no_data.kline_range": (
        "The local market store has no data in that range; load earlier ranges on the "
        "Market Data page first."
    ),
    "chat.tool.outcome.no_data.technical_facts": (
        "No local market data for {symbol} {timeframe}: {reason}"
    ),
    "chat.tool.outcome.payload_too_large": (
        "A single candle exceeds the 1 MB cap; narrow the granularity or range."
    ),
    "chat.tool.outcome.not_collected": (
        "{symbol} has no collected derivatives data yet; it is collected during background "
        "warmup, downloads, or analysis runs, not live by this assistant."
    ),
    "chat.tool.outcome.report_not_found": "Report {report_id} not found.",
    "chat.tool.outcome.web_not_configured": (
        "No DeepSeek API key configured; web tools are unavailable."
    ),
    "chat.tool.outcome.fetch_budget_exhausted": ("This turn's fetch quota (3 pages) is used up."),
    "chat.tool.outcome.invalid_response_shape": "The fetch response has no body.",
    "chat.tool.outcome.invalid_response_json": "The response is not valid JSON: {detail}",
    "chat.tool.outcome.response_too_large": (
        "The upstream response exceeded the 2 MB cap: {detail}"
    ),
    "chat.tool.outcome.invalid_credentials": (
        "The configured API key contains invalid control characters."
    ),
    "chat.tool.outcome.invalid_url": "The URL failed local validation: {detail}",
    "chat.tool.outcome.proxy_error": "The proxy connection failed: {detail}",
    "chat.tool.outcome.request_timeout": "The upstream request timed out: {detail}",
    "chat.tool.outcome.network_error": "The network request failed: {detail}",
    "chat.tool.outcome.redirect_rejected": (
        "The fetch was rejected by the redirect policy: {detail}"
    ),
    "chat.tool.outcome.http_error": "Upstream request failed: {detail}",
    "chat.tool.outcome.recognition_unavailable": "Chart recognition service is not ready.",
    "chat.tool.outcome.research_facts_unavailable": "Research service is not ready.",
    "chat.tool.outcome.research_facts_unavailable.diff": (
        "Research and report-to-now diff service is not ready."
    ),
    "chat.tool.outcome.research_facts_unavailable.position": (
        "Position simulation service is not ready."
    ),
    "chat.tool.outcome.research_facts_unavailable.stats": (
        "Local research statistics are not ready."
    ),
    "chat.tool.outcome.research_facts_unavailable.breadth": (
        "Market breadth scanner is not ready."
    ),
    "chat.tool.outcome.research_facts_unavailable.macro": (
        "Macro and review aggregate service is not ready."
    ),
    "chat.tool.outcome.outcome_unavailable": "Report outcome service is not ready.",
    "chat.tool.outcome.alerts_unavailable": "Local price alert service is not ready.",
    "chat.tool.outcome.watchlist_unavailable": "Watchlist service is not ready.",
    "chat.tool.outcome.position_unavailable": "Position sizing service is not ready.",
    "chat.tool.outcome.entry_price_unavailable": (
        "entry_price was not provided and there is no cached quote for {symbol}; "
        "specify the entry price explicitly."
    ),
    "chat.tool.outcome.invalid_position_params": (
        "Invalid position parameters: capital, risk ratio, and prices must be positive "
        "finite numbers."
    ),
    "chat.tool.outcome.TOOL_OUTCOME_UNKNOWN": (
        "The tool call was interrupted after being recorded and has no result; "
        "read-only tools can be retried safely."
    ),
    "chat.tool.outcome.TOOL_NOT_STARTED": (
        "The tool call was interrupted before it ran; retry it if needed."
    ),
}

#: Legacy static EN text for persisted tool errors that carry only `{code, message}`.
#: New events carry `message_key` + `params` and take the parameter-aware templates above.
TOOL_OUTCOME_LEGACY_EN: dict[str, str] = {
    "cancelled": "The turn was stopped; tools were not run.",
    "unknown_tool": "No tool with this name exists.",
    "web_disabled": "Web access is off for this session.",
    "invalid_arguments": "Tool arguments failed validation.",
    "tool_failed": "The tool execution failed.",
    "tool_timeout": "The tool timed out and was abandoned.",
    "no_data": "The local data store has nothing for this request.",
    "payload_too_large": "A single candle exceeds the 1 MB cap; narrow the granularity or range.",
    "not_collected": (
        "No collected derivatives data for this symbol yet; it is collected during analysis runs."
    ),
    "report_not_found": "No such report.",
    "web_not_configured": "No DeepSeek API key configured; web tools are unavailable.",
    "fetch_budget_exhausted": "This turn's fetch quota (3 pages) is used up.",
    "invalid_response_shape": "The fetch response has no body.",
    "invalid_response_json": "The response is not valid JSON.",
    "response_too_large": "The upstream response exceeded the 2 MB cap.",
    "invalid_credentials": "The configured API key contains invalid control characters.",
    "invalid_url": (
        "The URL failed local validation (scheme, length, credentials, or a local/private host)."
    ),
    "proxy_error": "The proxy connection failed.",
    "request_timeout": "The upstream request timed out.",
    "network_error": "The network request failed.",
    "redirect_rejected": "The fetch was rejected by the redirect policy.",
    "TOOL_OUTCOME_UNKNOWN": (
        "The tool call was interrupted after being recorded and has no result; "
        "read-only tools can be retried safely."
    ),
    "TOOL_NOT_STARTED": ("The tool call was interrupted before it ran; retry it if needed."),
}

TOOL_OUTCOME_ZH: dict[str, str] = {
    key.removeprefix("chat.tool.outcome."): value
    for key, value in TEXT_ZH.items()
    if key.startswith("chat.tool.outcome.")
}
TOOL_OUTCOME_EN: dict[str, str] = {
    key.removeprefix("chat.tool.outcome."): value
    for key, value in TEXT_EN.items()
    if key.startswith("chat.tool.outcome.")
}
