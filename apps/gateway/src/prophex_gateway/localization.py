# NOTE: This file is the single entry point for all user-facing text
# (labels, section headers, role names, error messages). Keeping translations
# centralized here avoids scattered hard-coded strings and makes i18n simpler.
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from typing import Any, cast

from prophex_gateway.contracts.generated import (
    LocalizedBias,
    OutputLanguage,
)
from prophex_gateway.localization_text import (
    TEXT_EN,
    TEXT_ZH,
    TOOL_OUTCOME_EN,
    TOOL_OUTCOME_LEGACY_EN,
    TOOL_OUTCOME_ZH,
)

_OUTPUT_LANGUAGE: ContextVar[str | None] = ContextVar("prophex_output_language", default=None)


def normalize_output_language(value: str | None) -> OutputLanguage:
    # 大小写不敏感并容忍 "en" 前缀，与常见 locale 写法兼容
    # （严格只认 "en-US" 会把 "en"/"en-us" 漏成 zh-CN）。
    normalized = str(value or "").strip().lower()
    return "en-US" if normalized.startswith("en") else "zh-CN"


def current_output_language() -> OutputLanguage:
    """当前请求或后台任务绑定的输出语言；未绑定时按 zh-CN。"""
    return normalize_output_language(_OUTPUT_LANGUAGE.get())


def bound_output_language() -> OutputLanguage | None:
    """已显式绑定的输出语言；未绑定时返回 None。"""
    value = _OUTPUT_LANGUAGE.get()
    return normalize_output_language(value) if value is not None else None


def bind_output_language(language: str | None) -> Token[str | None]:
    return _OUTPUT_LANGUAGE.set(normalize_output_language(language))


def reset_output_language(token: Token[str | None]) -> None:
    _OUTPUT_LANGUAGE.reset(token)


@contextmanager
def output_language_context(language: str | None) -> Iterator[None]:
    token = bind_output_language(language)
    try:
        yield
    finally:
        reset_output_language(token)


def is_english_output(language: str | None = None) -> bool:
    selected = _OUTPUT_LANGUAGE.get() if language is None else language
    return normalize_output_language(selected) == "en-US"


def _resolve_language(language: str | None) -> OutputLanguage:
    return current_output_language() if language is None else normalize_output_language(language)


def format_direction_label(direction: str | None, language: str | None = None) -> str:
    normalized_language = _resolve_language(language)
    normalized_direction = normalize_direction_value(direction)
    return localize(f"direction.{normalized_direction}", normalized_language)


def format_role_label(role: str | None, language: str | None = None) -> str:
    normalized_language = _resolve_language(language)
    normalized_role = str(role or "").strip().lower()
    if normalized_role == "finalreporter":
        return localize("role.finalreporter", normalized_language)
    label = localize(f"role.{normalized_role}", normalized_language, fallback="")
    return label or str(role or "--")


def format_position_summary(
    *,
    symbol: str,
    direction: str | None,
    account_capital: str,
    risk_per_trade: str,
    suggested_notional: str,
    language: str | None = None,
) -> str:
    normalized_direction = normalize_direction_value(direction)
    direction_label = format_direction_label(normalized_direction, language)
    return localize(
        "position.summary",
        language,
        symbol=symbol,
        direction=direction_label,
        account_capital=account_capital,
        risk_per_trade=risk_per_trade,
        suggested_notional=suggested_notional,
    )


def normalize_direction_value(value: str | None) -> LocalizedBias:
    raw = str(value or "").strip().lower()
    if raw in {"long", "short", "neutral", "watch"}:
        return cast(LocalizedBias, raw)
    # 复合词优先匹配，避免后续 "long"/"short" 子串匹配误命中。
    # long_liquidation（多头去杠杆 → 偏空信号）、short_covering（空头回补 → 偏多信号）
    if any(
        token in raw
        for token in ("long_liquidation", "long liquidation", "多头去杠杆", "多头清算", "多头强平")
    ):
        return "short"
    if any(token in raw for token in ("short_covering", "short covering", "空头回补", "空头平仓")):
        return "long"
    if any(token in raw for token in ("偏多", "bull", "long setup")):
        return "long"
    if any(token in raw for token in ("偏空", "bearish breakout", "short setup")):
        return "short"
    if any(token in raw for token in ("观察", "neutral", "watch")):
        return "watch"
    if "bear" in raw:
        return "short"
    if "long" in raw:
        return "long"
    return "watch"


# 业务错误文案：语义 key + 双语表（AGENTS §4 文案单源）。路由层按当前 `system.language`
# 取 message（`api/deps.get_output_language`）；key 不在表中时返回 fallback 或原 key，
# 不替它编一句——网关多出一档新文案时，缺翻译这件事必须看得见。
# 占位符用 `{name}`（str.format），带参的调用点必须把参数传齐。
_ERROR_MESSAGES_ZH: dict[str, str] = {
    "watchlist_limit": "自选列表最多 50 个交易对。",
    "suggestion_conflict": "建议操作与当前状态冲突。",
    # 建议动作的细分原因：全部塌进上面那一句，用户看不出该做什么。
    # 组级动作之后只剩这一条细分——其余细分（计划不完整/没有方向/非入场发起/
    # 已处理/已忽略）都随行级动作退役：那些状态现在要么做不了那个动作，要么由界面直接引导。
    "chart_object_content_conflict": "这个价位上已有一个图层，内容与报告不一致（可能被你改过）——先在画布上删掉它，再点「保留」。",
    # 动"你改过的线段"必须点名（回退预览 / 删报告两处弹窗各一条）。
    "chart_suggestion_edited_layers_decision_required": "这一组里有你改过的线段：请先选择一并回收，还是落定为人工绘图。",
    "report_layers_decision_required": "这份报告在画布上还有图层：删除前请先选择一并回收，还是全部落定为人工绘图。",
    "report_referenced": "报告正被后续报告接力引用，无法删除。",
    # --- 交易对与行情可用性（_shared.py / market.py） ---
    "invalid_symbol": "交易对格式无效",
    "invalid_symbol_named": "交易对格式无效：{symbol}",
    "symbol_not_found": "未找到交易对 {symbol}",
    "watchlist_order_stale": "自选列表已变化，请刷新后再调整顺序。",
    "market_live_unavailable": "实时市场数据不可用，请先检查 Binance 连通状态。",
    "market_region_restricted_451": "当前网络出口地区受 Binance 限制（HTTP 451；美/加/英/荷/新/港/日节点常被拦截），请将系统代理切换至台湾或非受限欧洲节点后重试。",
    "market_access_forbidden_403": "Binance 拒绝当前网络出口访问（HTTP 403），请检查系统代理或更换出口节点后重试。",
    "market_rate_limited_retry": "Binance 请求触发限流冷却，请约 {seconds} 秒后重试。",
    "market_rate_limited": "Binance 请求触发限流，请稍后重试。",
    "unsupported_timeframe": "不支持的周期",
    "facts_timeframes_required": "至少要选一档周期。",
    "facts_timeframes_too_many": "一次最多读取四档周期的事实。",
    # --- 报告（reports.py） ---
    "report_not_found": "未找到对应报告",
    "report_not_found_plain": "未找到该报告",
    "report_suggestion_not_found": "未找到报告或建议",
    # --- 任务（tasks.py） ---
    "task_not_found": "未找到任务",
    "no_core_steps": "至少启用一个核心分析步骤",
    "task_already_active": "该交易对已有进行中的分析任务。",
    "reference_report_not_found": "引用的报告不可用",
    "reference_report_invalid": "引用的报告必须属于同一交易对且已完成",
    "model_unavailable": "当前分析模型 {model} 不在 /models 返回的可用清单里；请到「设置 → 模型」重选。",
    "queue_full": "队列已满，请等待当前任务完成",
    # --- 设置（settings.py） ---
    "prompt_templates_not_editable": (
        "角色提示词由代码维护，设置页只能查看、不能修改；这次保存已被拒绝。"
        "（被判为改动的角色：{roles}）"
    ),
    "base_url_changed_requires_api_key": (
        "更改 API 地址时必须同时填写该地址对应的 API 密钥，不能沿用已保存的原地址密钥。"
    ),
    "rate_limit_exceeded": "操作过于频繁，请 {seconds} 秒后再试。",
    "settings_test_connected": "DeepSeek 连接测试成功",
    "settings_test_failed": "DeepSeek 连接测试失败",
    "settings_models_refreshed": "DeepSeek 模型列表已刷新",
    "settings_models_stale": "DeepSeek 模型列表未能从上游刷新，以下是已保存的列表",
    "no_supported_models": "上游 /models 未返回任何受支持的 DeepSeek 模型，请检查接口地址与账号权限。",
    "settings_key_cleared": "DeepSeek API 密钥已清除",
    # --- 画布资产（chart_objects.py） ---
    "asset_invalid_symbol": "资产标的格式无效",
    "chart_asset_id_conflict": "该资产 id 属于另一份内容",
    "chart_asset_limit_exceeded": "单个交易对最多保留 {max} 个图层，请先清理旧图层。",
    "chart_asset_not_found": "未找到该资产",
    "chart_asset_not_found_recover": "未找到可恢复的资产",
    "chart_asset_version_conflict": "资产已被其他窗口修改，请刷新后重试",
    # --- 行情数据下载（market_data.py） ---
    "download_not_found": "未找到下载任务",
    "download_already_running": "已有下载任务在跑：{job_id}。本次请求没有开始新的下载，可以用这个 id 查询它的进度。",
    "market_store_not_found": "这个交易对没有本地行情库。",
    "market_store_in_use": "下载任务 {job_id} 正在使用 {symbol}，先取消或等它结束再清理。",
    "market_store_busy": "行情库文件正被占用（可能有请求正在读取），稍后再试。",
    "invalid_timeframe_detail": "不支持的周期：{detail}",
    "symbol_not_watchlisted": "交易对不在自选中：{detail}",
    # --- 数据库迁移（system.py） ---
    "migration_none": "当前无需迁移",
    "migration_pending": "存在未完成的数据库迁移",
    # --- 请求体校验（app.py 的 422 信封；字段名保持英文原样，不进翻译面） ---
    "validation_failed": "提交的内容有字段未通过校验：{fields}",
    "validation_failed_request": "请求整体",
    # --- 传输层与未处理异常（app.py / web_static.py） ---
    "internal_error": "服务器内部错误",
    "payload_too_large": "请求体超过允许的最大大小",
    "invalid_content_length_not_integer": "Content-Length 请求头不是有效整数",
    "invalid_content_length_negative": "Content-Length 请求头不能为负数",
    "invalid_host": "无效的 Host 请求头",
    "gateway_starting": "网关尚未完成启动，请稍后重试",
    # --- Chat 会话（chat.py + chat 服务异常） ---
    "chat_unavailable": "Chat 尚未完成启动，请稍后重试",
    "chat_session_not_found": "未找到会话",
    "chat_model_not_listed": "模型 {model} 不在可用清单里",
    "chat_invalid_title": "会话标题不能为空",
    "chat_model_required": "会话必须选择模型",
    "chat_turn_active_delete": "会话正在生成，请先停止再删除",
    "chat_turn_active": "会话已有进行中的生成（{reason}）",
    "chat_attachment_not_found": "未找到附件",
    "chat_attachment_file_missing": "附件记录还在，但原图文件已丢失；这条消息里的图片无法再读取。",
    "chat_event_format_newer": "会话事件格式比当前网关更新，请升级网关后再打开；不会把读不懂的历史当成空会话。",
    "chat_event_format_newer_resume": "会话事件格式比当前网关更新，请升级网关后再续传。",
    "chat_event_format_unsupported": "会话事件格式不受支持；不会把读不懂的历史当成空会话。",
    "chat_event_format_unsupported_plain": "会话事件格式不受支持",
    "chat_attachment_mismatch": "图片附件不存在或不属于这个会话；请重新上传。",
    "chat_model_unavailable": "当前会话模型不在 /models 返回的可用清单里；请到「设置 → 模型」重选。",
    "chat_model_missing": "会话没有可用模型",
    "chat_turn_not_found_retry": "未找到要重试的轮次",
    "chat_turn_not_found_edit": "未找到要编辑的轮次",
    "chat_turn_not_latest_retry": "只能重试当前最后一条轮次；更早轮次之后已有新问题。",
    "chat_turn_not_retryable": "这一轮没有可复用的用户消息，无法重试。",
    "chat_invalid_content": "编辑后的消息不能为空",
    "chat_turn_not_latest_edit": "只能编辑当前最后一条轮次；更早轮次之后已有新问题。",
    "chat_turn_not_editable": "这一轮没有可编辑的用户消息。",
    "gateway_shutting_down": "网关正在退出，暂不接收新的后台任务或会话请求。",
    "chat_stream_overflow": "连接积压，正在从日志续传。",
    # --- 附件上传（services/chat/attachments.py，路由按 code 取） ---
    "image_empty": "图片是空文件。",
    "image_too_large": "图片超过 {max_mb} MB；请裁剪或压缩后再发。",
    "unsupported_image_type": "只支持 PNG、JPEG、WebP 图片；GIF、HEIC 等格式请先转换。",
    "invalid_image": "读不出图片尺寸，文件可能已损坏。",
    "image_dimensions_too_large": "图片长边超过 {max_edge}px；请缩小后再发。",
    "attachments_unavailable": "附件服务尚未启动，请稍后重试。",
    "model_does_not_support_images": "当前模型不能读图；请切换到可读图的模型，或移除图片。",
    "too_many_images": "一条消息最多 {max} 张图片。",
    "images_total_too_large": "一条消息的图片合计不能超过 {max_mb} MB。",
    # --- 指标核对（debug.py） ---
    "debug_data_unavailable": "本地行情库还没有 {symbol} {timeframe} 的 K 线。",
    "debug_not_enough_bars": "本地行情库的 {symbol} {timeframe} 只有 {count} 根，核对指标至少需要 {min_bars} 根。",
    "debug_invalid_specs": "指标核对参数格式无效：{detail}",
    "debug_exclude_price_structure": (
        "支撑与阻力区间由最近 20 根极值与抗插针带宽给出，内部止损标尺 ATR(14) 已单独成行核对。"
    ),
    "debug_exclude_indicator_readings": (
        "当前处于 0 指标纯裸 K 模式，未启用任何连续指标序列；开启指标或切回默认方案后即逐行核对。"
    ),
    "debug_exclude_structure_context": (
        "区间由最近 20 根的极值与 ATR 带宽给出，状态为突破尝试／压缩／区间等判定；"
        "属于结构判定结果，不在连续指标序列行内重复展开。"
    ),
    "debug_exclude_multi_window_structure": (
        "20/50/100/200 四个窗口各含一对区间、区间内位置、突破状态与若干摆动点；"
        "与支撑阻力同属结构判定结果，不构成单条连续指标序列。"
    ),
    "debug_exclude_divergence_readings": (
        "每条读数比较相邻两段的推进力度，两端取自价格与指标序列的摆动极值；"
        "属于波段配对判定，不构成逐根连续序列。"
    ),
    "debug_exclude_ichimoku": (
        "先行带 A/B 采用 26 根前移且不含迟行线 chikou，本表核对当前根上的转换线与基准线。"
    ),
    "debug_exclude_cci": (
        "CCI20 按标准典型价均值偏差公式计算并以附录状态读数注入，不在本表核心序列行内单独展开。"
    ),
    "debug_exclude_obv": (
        "本表核对累计 OBV 序列读数；分析附录同时注入由其派生的 20 根窗口变化量。"
    ),
    "debug_exclude_vegas_context": (
        "内容为 EMA144 与 EMA169 的通道位置关系，两条均线已在趋势序列中逐项核对。"
    ),
    "debug_exclude_candle_signals": "末根形态为布尔判定（成立／不成立），无连续数值序列。",
    # --- 系统诊断检查 detail（readiness / stream delivery / runtime mode，按语言渲染） ---
    "gateway_runtime_ok": "网关运行时已启动",
    "gateway_runtime_unprobed": "网关运行时已启动，连通性探测尚未完成",
    "settings_integrity_ok": "已加载 DeepSeek 模型与 {count} 份角色提示词模板",
    "settings_integrity_no_personas": "已加载 DeepSeek 模型，但无可用角色提示词模板",
    "state_directory_ok": "状态目录可写：[local_state_directory]",
    "state_directory_unwritable": "状态目录不可写：[local_state_directory]（{errno}）",
    "database_storage_ok": "SQLite 已就绪（schema v{version}，完整性自检通过）",
    "database_storage_fail": "SQLite 数据库无法访问",
    "database_storage_corrupt": "SQLite 数据库完整性自检未通过",
    "log_file_ok": "日志文件正常",
    "log_file_missing": "日志文件尚未创建",
    "migration_state_detail": "数据库迁移状态：{status}",
    "market_network_blocked": "{egress}（上游阻断：{reason}）",
    "market_network_blocked_451": "{egress}（上游地区受限 HTTP 451：美/加/英/荷/新/港/日节点常被拦截，请切至台湾或非受限欧洲节点）",
    "runtime_mode_live": "当前为实时模式",
    "runtime_mode_unknown": "运行模式未知（{mode}）",
    "deepseek_not_probed": "DeepSeek 连通性尚未完成探测",
    "deepseek_connected": "deepseek:{model} 连接正常（{stamp} 连通性探测）",
    "deepseek_key_missing": "deepseek:{model} 缺少 API 密钥",
    "deepseek_failed": "deepseek:{model} 连接失败：{reason}",
    "stream_no_subscriptions": "当前没有活动订阅",
    "stream_family_no_frames": "{family} 一帧都没收到",
    "stream_family_silent": "{family} 已 {age} 秒没有帧",
    "stream_subscribed": "（订阅 {count} 条流）",
    "stream_push_healthy": "推送正常（{age} 秒前收到过帧）",
    "stream_awaiting_first_frame": "已连接，等待首帧推送",
    "market_network_direct": "直连（未使用系统代理）",
    "market_network_proxy": "系统代理 {proxy}",
    "market_network_direct_unreachable": "{egress}（连接 Binance 超时或中断，请开启系统代理的 HTTP / 混合端口）",
    "market_network_proxy_unreachable": "{egress}（经系统代理连接 Binance 超时或中断，请检查代理节点或分流规则）",
    "proxy_unsupported_scheme": "不支持的系统代理协议 {scheme}（仅支持 HTTP/HTTPS 端口，请在代理软件中开启 HTTP 或混合端口；当前已回退直连）",
    "proxy_error": "代理连接失败：{detail}",
    "deepseek_model_not_ready": "DeepSeek 模型尚未就绪，请先检查连接与 API 密钥。",
    "deepseek_model_unavailable": "DeepSeek 连接不可用（{reason}）。",
    "chat_budget_exhausted_wall": "本轮已达到上限（超过 {seconds:g} 秒）；可以继续提问或缩小问题。",
    "chat_budget_exhausted_steps": "本轮已达到上限（超过 {limit} 步）；可以继续提问或缩小问题。",
    "chat_budget_exhausted_tool_calls": "本轮已达到上限（超过 {limit} 次工具调用）；可以继续提问或缩小问题。",
    "chat_context_window": "上下文超出模型窗口：请减少引用的报告、缩小 K 线区间，或开新会话。",
    "chat_session_deleted": "会话已被删除，生成中止。",
    "chat_upstream_retrying": "上游暂时不可用，正在重试（第 {attempt} 次）……",
    "chat_repeat_tool": "同一工具 {tool} 与相同参数已连续调用 {count} 次；先看已有结果，需要刷新再说。",
    "chat_stream_closed": "与模型的数据流提前结束，请重试。",
    "chat_empty_response": "模型返回了空回答，请重试。",
    "chat_empty_summary": "摘要模型返回了空文本。",
    # --- 聊天 turn 终态提示（事件只存语义码，投影按当前语言渲染） ---
    "turn_failed_no_reason": "生成失败（原因未记录）。",
    "turn_cancelled_no_output": "已停止生成；本轮没有已流出的正文。",
    "turn_interrupted_generic": "进程中断，生成未完成。",
    "turn_interrupted_recovered": "上一轮生成已中断；已流出的内容不会再补写。",
    "turn_interrupted_process_exit": "网关进程中断，本轮未完成；已流出的内容不会再补写。",
    # --- 行情源状态的三句话（`status_message_for_source` 的文案侧） ---
    "market_status_live": "实时行情连接正常。",
    "market_status_cached": "实时行情暂不可用，当前显示最近一次快照。",
    "diagnostics_exported": "诊断摘要已导出",
    "backfill_base": "分析窗口 {requested} 根，缺 {missing} 根",
    "backfill_failed": "，补取失败",
    "backfill_fetched": "，补回 {fetched} 根",
    "backfill_still_missing": "，仍缺 {missing} 根",
}
_ERROR_MESSAGES_EN: dict[str, str] = {
    "watchlist_limit": "Watchlist supports at most 50 symbols.",
    "suggestion_conflict": "Suggestion action conflicts with its current state.",
    "chart_object_content_conflict": "A layer already sits at this price with different content (likely edited by you) — delete it on the canvas, then use Keep.",
    "chart_suggestion_edited_layers_decision_required": "This group has line segments you edited: first choose whether to recycle them along with it, or settle them as manual drawings.",
    "report_layers_decision_required": "This report still has layers on the canvas: before deleting, first choose whether to recycle them together or settle all of them as manual drawings.",
    "report_referenced": "The report is still referenced by a later report in the chain and cannot be deleted.",
    "invalid_symbol": "Invalid symbol format.",
    "invalid_symbol_named": "Invalid symbol format: {symbol}.",
    "symbol_not_found": "Symbol {symbol} not found.",
    "watchlist_order_stale": "The watchlist changed; refresh before reordering.",
    "market_live_unavailable": "Live market data is unavailable; check Binance connectivity first.",
    "market_region_restricted_451": "Binance restricts access from the current network egress region (HTTP 451; US/CA/UK/NL/SG/HK/JP nodes are commonly blocked). Switch your system proxy to Taiwan or an unrestricted European node and retry.",
    "market_access_forbidden_403": "Binance rejected access from the current network egress (HTTP 403); check your system proxy or switch egress nodes and retry.",
    "market_rate_limited_retry": "Binance rate limit cooldown is active; retry in about {seconds}s.",
    "market_rate_limited": "Binance rate limit reached; try again shortly.",
    "unsupported_timeframe": "Unsupported timeframe.",
    "facts_timeframes_required": "Select at least one timeframe.",
    "facts_timeframes_too_many": "Facts cover at most four timeframes per request.",
    "report_not_found": "No matching report was found.",
    "report_not_found_plain": "Report not found.",
    "report_suggestion_not_found": "Report or suggestion not found.",
    "task_not_found": "Task not found.",
    "no_core_steps": "Enable at least one core analysis step.",
    "task_already_active": "This symbol already has an analysis task running.",
    "reference_report_not_found": "The referenced report is unavailable.",
    "reference_report_invalid": "The referenced report must belong to the same symbol and be completed.",
    "model_unavailable": "The analysis model {model} is not in the /models list; re-select it under Settings → Models.",
    "queue_full": "The queue is full; wait for the running task to finish.",
    "prompt_templates_not_editable": (
        "Role prompts are maintained in the code; the settings page can only view them, "
        "not edit them. This save was rejected. (Roles judged as changed: {roles})"
    ),
    "base_url_changed_requires_api_key": (
        "Changing the API base URL requires entering the API key for the new endpoint "
        "rather than reusing the stored key."
    ),
    "rate_limit_exceeded": "Too many requests; retry in {seconds}s.",
    "settings_test_connected": "DeepSeek connection test succeeded.",
    "settings_test_failed": "DeepSeek connection test failed.",
    "settings_models_refreshed": "The DeepSeek model list has been refreshed.",
    "settings_models_stale": "The DeepSeek model list could not be refreshed from upstream; showing the saved list.",
    "no_supported_models": "Upstream /models returned no supported DeepSeek models; check the base URL and account permissions.",
    "settings_key_cleared": "The DeepSeek API key has been cleared.",
    "asset_invalid_symbol": "Invalid asset symbol format.",
    "chart_asset_id_conflict": "This asset id belongs to different content.",
    "chart_asset_limit_exceeded": "Each symbol supports at most {max} active layers; remove old layers first.",
    "chart_asset_not_found": "Asset not found.",
    "chart_asset_not_found_recover": "No restorable asset was found.",
    "chart_asset_version_conflict": "The asset was modified in another window; refresh and try again.",
    "download_not_found": "Download job not found.",
    "download_already_running": "A download job is already running: {job_id}. This request started nothing new; query its progress with that id.",
    "market_store_not_found": "No local market-data store exists for this symbol.",
    "market_store_in_use": "Download {job_id} is using {symbol}; cancel it or wait for it to finish before cleaning up.",
    "market_store_busy": "The market-data store file is in use (a request may be reading it); try again shortly.",
    "invalid_timeframe_detail": "Unsupported timeframe: {detail}.",
    "symbol_not_watchlisted": "The symbol is not in the watchlist: {detail}.",
    "migration_none": "No migration is pending.",
    "migration_pending": "A database migration is incomplete.",
    "validation_failed": "Some submitted fields failed validation: {fields}.",
    "validation_failed_request": "the request as a whole",
    "internal_error": "An internal error occurred.",
    "payload_too_large": "Request body exceeds maximum allowed size.",
    "invalid_content_length_not_integer": "Content-Length header is not a valid integer.",
    "invalid_content_length_negative": "Content-Length header must not be negative.",
    "invalid_host": "Invalid Host header.",
    "gateway_starting": "The gateway is still starting; try again shortly.",
    "chat_unavailable": "Chat has not finished starting up; try again shortly.",
    "chat_session_not_found": "Session not found.",
    "chat_model_not_listed": "Model {model} is not in the available list.",
    "chat_invalid_title": "The session title cannot be empty.",
    "chat_model_required": "The session must select a model.",
    "chat_turn_active_delete": "The session is generating; stop it before deleting.",
    "chat_turn_active": "The session already has a generation in progress ({reason}).",
    "chat_attachment_not_found": "Attachment not found.",
    "chat_attachment_file_missing": "The attachment record exists but the original file is lost; the image in this message can no longer be read.",
    "chat_event_format_newer": "The session's event format is newer than this gateway; upgrade the gateway before opening it. Unreadable history is never treated as an empty session.",
    "chat_event_format_newer_resume": "The session's event format is newer than this gateway; upgrade the gateway before resuming.",
    "chat_event_format_unsupported": "The session's event format is not supported; unreadable history is never treated as an empty session.",
    "chat_event_format_unsupported_plain": "The session's event format is not supported.",
    "chat_attachment_mismatch": "The image attachment does not exist or does not belong to this session; upload it again.",
    "chat_model_unavailable": "The session's model is not in the /models list; re-select it under Settings → Models.",
    "chat_model_missing": "The session has no available model.",
    "chat_turn_not_found_retry": "The turn to retry was not found.",
    "chat_turn_not_found_edit": "The turn to edit was not found.",
    "chat_turn_not_latest_retry": "Only the latest turn can be retried; newer questions already follow earlier ones.",
    "chat_turn_not_retryable": "This turn has no reusable user message and cannot be retried.",
    "chat_invalid_content": "The edited message cannot be empty.",
    "chat_turn_not_latest_edit": "Only the latest turn can be edited; newer questions already follow earlier ones.",
    "chat_turn_not_editable": "This turn has no editable user message.",
    "gateway_shutting_down": "Gateway is shutting down and cannot accept new background jobs or chat turns.",
    "chat_stream_overflow": "The connection fell behind; resuming from the persisted log.",
    "image_empty": "The image is an empty file.",
    "image_too_large": "The image exceeds {max_mb} MB; crop or compress it before sending.",
    "unsupported_image_type": "Only PNG, JPEG and WebP images are supported; convert GIF, HEIC and the like first.",
    "invalid_image": "The image dimensions could not be read; the file may be corrupt.",
    "image_dimensions_too_large": "The image's longest edge exceeds {max_edge}px; shrink it before sending.",
    "attachments_unavailable": "The attachment service has not started yet; try again shortly.",
    "model_does_not_support_images": "The current model cannot read images; switch to a vision model or remove the images.",
    "too_many_images": "A message carries at most {max} images.",
    "images_total_too_large": "A message's images total at most {max_mb} MB.",
    "debug_data_unavailable": "The local market store has no {timeframe} candles for {symbol} yet.",
    "debug_not_enough_bars": "The local market store holds only {count} {timeframe} candles for {symbol}; verifying indicators needs at least {min_bars}.",
    "debug_invalid_specs": "Invalid indicator audit specification: {detail}.",
    "debug_exclude_price_structure": (
        "Support and resistance zones come from the 20-bar extremes and anti-wick bandwidth, while "
        "the internal Wilder ATR(14) stop yardstick is audited directly as its own row."
    ),
    "debug_exclude_indicator_readings": (
        "Zero-indicator naked-K mode is active, so no indicator series are enabled; enable chart "
        "indicators or switch to the default preset to audit continuous series rows."
    ),
    "gateway_runtime_ok": "Gateway runtime started",
    "gateway_runtime_unprobed": "Gateway runtime started; readiness has not been probed yet",
    "settings_integrity_ok": "Loaded one DeepSeek model and {count} prompt templates",
    "settings_integrity_no_personas": "Loaded one DeepSeek model; no usable persona templates",
    "state_directory_ok": "Writable state directory: [local_state_directory]",
    "state_directory_unwritable": "State directory not writable: [local_state_directory] ({errno})",
    "database_storage_ok": "SQLite initialized (schema v{version}, integrity verified)",
    "database_storage_fail": "SQLite database not accessible",
    "database_storage_corrupt": "SQLite database integrity check failed",
    "log_file_ok": "Log file available",
    "log_file_missing": "Log file not yet created",
    "migration_state_detail": "Migration status: {status}",
    "market_network_blocked": "{egress} (upstream blocked: {reason})",
    "market_network_blocked_451": "{egress} (region restricted HTTP 451: avoid US/CA/UK/NL/SG/HK/JP nodes and switch to Taiwan or an unrestricted EU node)",
    "runtime_mode_live": "Live mode",
    "runtime_mode_unknown": "Unknown runtime mode ({mode})",
    "deepseek_not_probed": "DeepSeek connectivity probe has not run yet",
    "deepseek_connected": "deepseek:{model} connected ({stamp} connectivity probe)",
    "deepseek_key_missing": "deepseek:{model} API key missing",
    "deepseek_failed": "deepseek:{model} connection failed: {reason}",
    "stream_no_subscriptions": "No active subscriptions",
    "stream_family_no_frames": "{family}: no frames received",
    "stream_family_silent": "{family}: no frames for {age}s",
    "stream_subscribed": "({count} streams subscribed)",
    "stream_push_healthy": "Push healthy (last frame {age}s ago)",
    "stream_awaiting_first_frame": "Connected, awaiting initial frame",
    "market_network_direct": "Direct connection (no system proxy)",
    "market_network_proxy": "System proxy {proxy}",
    "market_network_direct_unreachable": (
        "{egress} (Binance unreachable without a proxy; enable your system proxy HTTP / Mixed Port)"
    ),
    "market_network_proxy_unreachable": (
        "{egress} (Binance unreachable via system proxy; check your proxy node or routing rules)"
    ),
    "proxy_unsupported_scheme": (
        "Unsupported system proxy scheme '{scheme}' (only HTTP/HTTPS proxy ports are supported; enable HTTP or Mixed Port in your proxy client; fell back to direct)"
    ),
    "proxy_error": "Proxy connection failed: {detail}",
    "deepseek_model_not_ready": (
        "DeepSeek model is not ready; check connectivity and the API key first."
    ),
    "deepseek_model_unavailable": "DeepSeek connection unavailable ({reason}).",
    "chat_budget_exhausted_wall": (
        "This turn hit its limit (over {seconds:g}s); keep asking or narrow the question."
    ),
    "chat_budget_exhausted_steps": (
        "This turn hit its limit (more than {limit} steps); keep asking or narrow the question."
    ),
    "chat_budget_exhausted_tool_calls": (
        "This turn hit its limit (more than {limit} tool calls); keep asking or narrow the question."
    ),
    "chat_context_window": (
        "The context exceeds the model window: reference fewer reports, narrow the "
        "candlestick range, or start a new session."
    ),
    "chat_session_deleted": "The session was deleted; generation stopped.",
    "chat_upstream_retrying": "Upstream is temporarily unavailable; retrying (attempt {attempt})…",
    "chat_repeat_tool": (
        "The same tool {tool} with identical arguments has been called {count} times in a row; "
        "review the existing results before calling again."
    ),
    "chat_stream_closed": "The stream from the model ended early; please retry.",
    "chat_empty_response": "The model returned an empty response; please retry.",
    "chat_empty_summary": "The summarizer model returned no text.",
    "turn_failed_no_reason": "The turn failed; no cause was recorded.",
    "turn_cancelled_no_output": "Generation was stopped; this turn produced no text.",
    "turn_interrupted_generic": "The gateway process was interrupted and the turn did not finish.",
    "turn_interrupted_recovered": (
        "The previous generation was interrupted; content that already streamed out stays as it is."
    ),
    "turn_interrupted_process_exit": (
        "The gateway process died mid-turn; content that already streamed out stays as it is."
    ),
    "market_status_live": "Live market data is connected.",
    "market_status_cached": "Live market data is unavailable; showing the most recent snapshot.",
    "diagnostics_exported": "Diagnostics summary exported",
    "backfill_base": "Analysis window {requested} bars, {missing} missing",
    "backfill_failed": "; the backfill failed",
    "backfill_fetched": "; fetched {fetched} bars",
    "backfill_still_missing": "; {missing} still missing",
    "debug_exclude_structure_context": (
        "The range comes from the last 20 bars' extremes and the ATR bandwidth, with states such "
        "as breakout attempt / compression / range; these are structural verdicts rather than a "
        "continuous indicator series."
    ),
    "debug_exclude_multi_window_structure": (
        "Each of the 20/50/100/200 windows carries a range pair, position inside it, breakout "
        "state and swing points; like support/resistance these are structural judgments, not a "
        "single continuous series."
    ),
    "debug_exclude_divergence_readings": (
        "Each reading compares the thrust of two adjacent legs taken from swing extremes of price "
        "and indicator series; it is a leg-pairing judgment rather than a bar-by-bar series."
    ),
    "debug_exclude_ichimoku": (
        "Senkou Span A/B are displaced 26 bars ahead and chikou is omitted, so this table audits "
        "tenkan and kijun on the current bar."
    ),
    "debug_exclude_cci": (
        "CCI20 follows the standard typical-price mean-deviation formula and is injected as an "
        "appendix state reading rather than expanded as a separate row here."
    ),
    "debug_exclude_obv": (
        "This table audits the cumulative OBV series; the analysis appendix also injects the "
        "20-bar window change derived from it."
    ),
    "debug_exclude_vegas_context": (
        "It states the channel relation between EMA144 and EMA169, both of which are audited "
        "directly in the trend rows."
    ),
    "debug_exclude_candle_signals": (
        "The last-bar pattern is a boolean verdict (met / not met) with no continuous numeric series."
    ),
}


# 工具结果的语义面：新事件把 `message_key` / `params` 一起落进 tool/result 的 `meta`，
# 投影按当前语言从键表渲染；旧事件没有 `params`，EN 面回落到历史静态表、zh 面沿用原文。
# 码不在表里时透出码本身：缺翻译必须可见，不被编一句盖住。
def _tool_template(code: str, message_key: str | None, language: OutputLanguage) -> str | None:
    key = (message_key or f"chat.tool.outcome.{code}").removeprefix("chat.tool.outcome.")
    table = TOOL_OUTCOME_EN if is_english_output(language) else TOOL_OUTCOME_ZH
    return table.get(key)


def _format_tool_template(template: str, params: dict[str, Any]) -> str | None:
    if "{" not in template:
        return template
    try:
        return template.format(**params)
    except (KeyError, IndexError, ValueError):
        return None


def render_tool_outcome_text(
    code: str,
    language: str | None = None,
    *,
    params: dict[str, Any] | None = None,
    message_key: str | None = None,
    fallback: str | None = None,
) -> str:
    """按码与参数渲染工具错误句子；缺模板时返回 fallback 或码本身。"""
    normalized_language = _resolve_language(language)
    template = _tool_template(code, message_key, normalized_language)
    if template is not None:
        rendered = _format_tool_template(template, params or {})
        if rendered is not None:
            return rendered
    if fallback is not None:
        return fallback
    return code


def tool_outcome_message(
    code: str,
    persisted_message: str,
    language: str | None = None,
    *,
    params: dict[str, Any] | None = None,
    message_key: str | None = None,
) -> str:
    """工具错误结果的面向用户文案（UI 预览用）。

    有结构化参数的新事件按当前语言取模板；旧事件（无参数）zh 面沿用原文、
    EN 面回落到历史静态表，码不在表里时透出码本身。"""
    normalized_language = _resolve_language(language)
    if params is None:
        if not is_english_output(normalized_language):
            return persisted_message
        return TOOL_OUTCOME_LEGACY_EN.get(code, code)
    template = _tool_template(code, message_key, normalized_language)
    if template is not None:
        rendered = _format_tool_template(template, params)
        if rendered is not None:
            return rendered
    if not is_english_output(normalized_language) and persisted_message:
        return persisted_message
    legacy = TOOL_OUTCOME_LEGACY_EN.get(code)
    return legacy if legacy is not None else code


def provider_error_face(
    *,
    code: str,
    detail: str | None,
    message_key: str | None,
    message_params: dict[str, Any] | None,
    language: str | None,
) -> str:
    """provider 失败的用户面句子：带语义键的按语言表取；上下文超限单列说人话；
    认不得的码用原话或码本身（detail 是日志面，进 session/error 的稳定面）。"""
    if message_key is not None:
        return resolve_error_message(message_key, language, **(message_params or {}))
    if code == "context_window_exceeded":
        return resolve_error_message("chat_context_window", language)
    if code in {"stream_closed", "empty_response"}:
        return resolve_error_message(f"chat_{code}", language)
    return detail or code


def localize(
    key: str,
    language: str | None = None,
    *,
    fallback: str | None = None,
    **params: Any,
) -> str:
    """按 key 从 localization 表取当前语言的句子；缺失时返回 fallback 或原 key。"""
    normalized_language = _resolve_language(language)
    if is_english_output(normalized_language):
        error_table, copy_table = _ERROR_MESSAGES_EN, TEXT_EN
    else:
        error_table, copy_table = _ERROR_MESSAGES_ZH, TEXT_ZH
    template = error_table.get(key)
    if template is None:
        template = copy_table.get(key)
    if template is None:
        template = fallback if fallback is not None else key
    if params and "{" in template:
        return template.format(**params)
    return template


def localize_pair(
    zh_text: str | None,
    en_text: str | None,
    language: str | None = None,
) -> str | None:
    """从调用方已构造的双语对中按当前语言选一面（用于逐步生成双语候选的领域对象）。"""
    selected = _resolve_language(language)
    return en_text if is_english_output(selected) else zh_text


def localize_or_fallback(
    key: str,
    language: str | None = None,
    *,
    fallback: str,
    **params: Any,
) -> str:
    """中文面沿用调用方已生成的原文，英文面按 key 取表；缺键时回落原文。"""
    resolved = _resolve_language(language)
    if not is_english_output(resolved):
        return fallback
    return localize(key, resolved, fallback=fallback, **params)


def resolve_error_message(
    key: str,
    language: str | None = None,
    *,
    fallback: str | None = None,
    **params: Any,
) -> str:
    """按 key 取面向用户的错误文案；keys 不在表中时返回 fallback（再退回原 key）。

    表中缺 key 不是错误：调用方拿到的会是它自己给的兜底——"没有翻译"必须可见，
    而不是被一句编出来的笼统话盖住。带占位符的模板只在调用点传齐参数。
    """
    return localize(key, language, fallback=fallback, **params)
