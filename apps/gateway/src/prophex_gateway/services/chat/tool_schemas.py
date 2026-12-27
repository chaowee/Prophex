"""Chat 工具 schema。

schema 是模型面契约，工具实现是服务面；两者分开后，描述文字的变化不会挤占 `tools.py` 的调度实现。

描述写给模型读：说清返回字段、数据时刻与下一步；字段名可以出现（模型要用它读 JSON），
但 system prompt 要求不把这些名字写给用户。
"""

from __future__ import annotations

from prophex_gateway.services.chat.tool_limits import KLINE_MAX_ROWS, TIMEFRAME_KEYS

JsonDict = dict[str, object]


def _schema(
    name: str, description: str, properties: JsonDict, required: list[str]
) -> dict[str, object]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        },
    }


def chat_tool_schemas(*, web_enabled: bool) -> list[dict[str, object]]:
    schemas = [
        *_chart_and_market_tool_schemas(),
        *_report_tool_schemas(),
        *_trading_tool_schemas(),
        *_research_tool_schemas(),
    ]
    if web_enabled:
        schemas.extend(_web_tool_schemas())
    return schemas


def _chart_and_market_tool_schemas() -> list[dict[str, object]]:
    return [
        _schema(
            "get_chart_assets",
            "读某交易对已保存的画布资产（含单图层隐藏项，不含未保存的编辑；画布开启全局隐藏图层时 "
            "chart_content 为空并带 layers_globally_hidden=true），以及基于本地行情的"
            "斐波那契/几何读数。返回 symbol、chart_content、fibonacci_readouts、geometry_readouts；"
            "每条读数带 readout_status、projected、time_span_collapsed，读不出时带 "
            "unavailable_reason；本地没有该交易对行情时读数缺失，并在 "
            "readouts_unavailable_reason 里说明原因。",
            {
                "symbol": {"type": "string", "description": "交易对，如 BTCUSDT"},
                "timeframe": {
                    "type": "string",
                    "enum": list(TIMEFRAME_KEYS),
                    "description": "可选周期过滤；省略时返回该交易对全部周期图层，几何读数默认按 1h 行情计算",
                },
                "price_scale": {
                    "type": "string",
                    "enum": ["linear", "log"],
                    "description": "可选价格坐标刻度（linear/log）；省略时自动跟随用户画布当前坐标设置",
                },
            },
            ["symbol"],
        ),
        _schema(
            "get_market_snapshot",
            "读最新缓存的行情快照（价格、24h 涨跌幅、24h 成交量/成交额/成交笔数）。"
            "这是本地缓存的 ticker，不会联网刷新。data_at 是价格/涨跌幅的时刻（流式推送则是"
            "最新收到的时刻）；snapshot_at 是 24h 量/成交额/成交笔数的本地快照时刻，可能比 "
            "data_at 更旧；两者为 null 表示时间未知。",
            {"symbol": {"type": "string"}},
            ["symbol"],
        ),
        _schema(
            "get_kline_range",
            "按时间区间读本地已存的 K 线（只读本地库，不联网下载；没有的区间会如实报 no_data 错误）。"
            f"start/end 用 ISO 时间；start 缺省=从 end 往前最多 {KLINE_MAX_ROWS} 根。"
            "默认只含已收盘的 K 线；include_unclosed=true 才带未收盘那根（is_closed=false）。"
            f"单次最多 {KLINE_MAX_ROWS} 根或约 1MB；truncated=true 时给 next_end（ISO 时间，"
            "下一次的 end 上界；直接传回 end 即可，闭区间不会重复边界那根）。",
            {
                "symbol": {"type": "string"},
                "timeframe": {"type": "string", "enum": list(TIMEFRAME_KEYS)},
                "start": {
                    "type": "string",
                    "description": "ISO 时间，缺省=从 end 往前最多 5000 根",
                },
                "end": {"type": "string", "description": "ISO 时间，缺省=现在"},
                "limit": {"type": "integer", "description": "最多返回的根数提示，默认按区间"},
                "include_unclosed": {
                    "type": "boolean",
                    "description": "是否包含未收盘的最后一根（会标 is_closed=false）",
                },
            },
            ["symbol", "timeframe"],
        ),
        _schema(
            "get_technical_facts",
            "读本地行情算出的技术事实（价格结构底座、多窗口结构、激活指标读数与同源常规背离）。"
            "省略 indicators 时默认跟随用户当前分析指标模式（默认预设或画布可见指标）；也可显式传 indicators "
            "数组按任意标准指标与自定义参数（如 superTrend、vwap、cvd、stochRsi、kc、ema 等）即时计算。",
            {
                "symbol": {"type": "string"},
                "timeframe": {"type": "string", "enum": list(TIMEFRAME_KEYS)},
                "indicators": {
                    "type": "array",
                    "description": "可选：指定要计算的指标规格数组，每项含 type 与 params（数字数组）",
                    "items": {
                        "type": "object",
                        "properties": {
                            "type": {"type": "string"},
                            "params": {"type": "array", "items": {"type": "number"}},
                        },
                        "required": ["type"],
                    },
                },
            },
            ["symbol", "timeframe"],
        ),
        _schema(
            "get_objective_backgrounds",
            "读多个周期的客观背景（POC/VAH/VAL 与九条末根 K 线信号），按周期返回，不跨档拼接。"
            "读不到的周期列在 unavailable_timeframes 里。",
            {
                "symbol": {"type": "string"},
                "timeframes": {
                    "type": "array",
                    "items": {"type": "string", "enum": list(TIMEFRAME_KEYS)},
                },
            },
            ["symbol", "timeframes"],
        ),
        _schema(
            "get_derivatives",
            "读已采集的衍生品与情绪数据（资金费率/持仓量/多空比/拥挤度）。只读当前采集，"
            "不现场去交易所拉；返回 context，其中 collected_at 是采集时刻。"
            "该交易对没采集过会报 not_collected。",
            {"symbol": {"type": "string"}},
            ["symbol"],
        ),
    ]


def _report_tool_schemas() -> list[dict[str, object]]:
    return [
        _schema(
            "list_reports",
            "跨交易对列历史报告（id/时间/方向/置信度/引用 id），按更新时间倒序分页。"
            "返回 total、limit、offset 与 reports。",
            {
                "symbol": {"type": "string", "description": "可选过滤"},
                "limit": {"type": "integer", "maximum": 100, "default": 20},
                "offset": {"type": "integer", "default": 0},
            },
            [],
        ),
        _schema(
            "get_report",
            "读一份报告的完整成品；不包含它引用的上一份报告的内容（reference 边会被移除）。"
            "要上一份的全文，先从 get_report_inputs(本报告) 的 reference_card 取 report_id，"
            "再调本工具读它，并说明这是另一份报告。",
            {"report_id": {"type": "string"}},
            ["report_id"],
        ),
        _schema(
            "get_report_inputs",
            "读报告生成时刻的输入快照：请求配置、画布、市场/技术事实、参考周期摘要，"
            "以及当时引用的卡片 reference_card（含上一份报告的 report_id）。"
            "报告不存在报 report_not_found；旧报告没有快照（not_captured）、损坏（unreadable）都如实报。",
            {"report_id": {"type": "string"}},
            ["report_id"],
        ),
        _schema(
            "get_report_outcome",
            "读一份历史分析报告选定执行方案的事后确定性 K 线实盘路径核验（纯本地已收盘 K 线回放，不联网）。"
            "返回 status（not_applicable / no_post_data / data_gap / awaiting_entry / entered_open / tp1_hit / "
            "tp2_hit / target_hit / invalidated / missed / ambiguous_intrabar）、"
            "bars_evaluated、entry_triggered_at、resolved_at、realized_r、unrealized_r、mfe_r、mae_r "
            "与 note_code；遇到本地 K 线断档报 data_gap，单根 K 线同时穿刺冲突价位时如实返回 ambiguous_intrabar，绝不猜测先后。",
            {"report_id": {"type": "string"}},
            ["report_id"],
        ),
        _schema(
            "scan_chart_recognition",
            "基于本地已收盘 K 线即时扫描指定交易对与周期的传统图表结构与形态（纯本地确定性计算，不联网）。"
            "覆盖四大类：trend_channel（上升/下降趋势线与突破回踩、平行通道、波段极值锚定 VWAP 回测）、"
            "sr_fib（水平关键支阻、支阻互换位、突出筹码峰 POC、70% 价值区带 VAH–VAL、高量筹码带 HVN、横盘箱体、主波段斐波那契黄金回调）、"
            "classic_pattern（三角形/楔形/牛熊旗形、双顶底、头肩顶底、BOLL/KC 波动率挤压蓄势带、8 族标准谐波含投影 PRZ）、"
            "signal_divergence（常规顶底背离、趋势门控顺势隐性背离与关键位门控 K 线反转信号），并附带跨维价格带客观共振说明 confluence_note。",
            {
                "symbol": {"type": "string", "description": "交易对，如 BTCUSDT"},
                "timeframe": {"type": "string", "enum": list(TIMEFRAME_KEYS)},
                "scale": {
                    "type": "string",
                    "enum": ["standard", "macro"],
                    "description": "可选尺度：standard（标准周期自适应窗口）或 macro（大波段结构尺度）",
                },
                "category": {
                    "type": "string",
                    "enum": ["trend_channel", "sr_fib", "classic_pattern", "signal_divergence"],
                    "description": "可选按单一类别过滤结果",
                },
            },
            ["symbol", "timeframe"],
        ),
    ]


def _trading_tool_schemas() -> list[dict[str, object]]:
    return [
        _schema(
            "list_alerts",
            "只读查询本机已保存的触价与关键位提醒（不修改任何提醒状态，不联网）。"
            "可按交易对或状态（armed / paused / triggered / triggered_offline）过滤；"
            "同时附带本地缓存报价 cached_price 与距离目标价百分比 distance_pct（缓存无报价时为 null）。",
            {
                "symbol": {"type": "string", "description": "可选交易对过滤，如 BTCUSDT"},
                "status": {
                    "type": "string",
                    "enum": ["armed", "paused", "triggered", "triggered_offline"],
                    "description": "可选状态过滤",
                },
            },
            [],
        ),
        _schema(
            "get_watchlist",
            "只读读取用户本地自选交易对清单与各标的最近本地缓存行情摘要（价格、24h 涨跌幅、24h 成交量与数据时刻）。"
            "纯本地缓存读取，不触发上游网络请求。",
            {},
            [],
        ),
        _schema(
            "estimate_position",
            "调用本机确定性仓位引擎按固定风险模型测算建议仓位、名义价值、单笔最大亏损额与盈亏比（只读测算，不落单不保存）。"
            "涉及仓位大小或风险回报计算时必须调用本工具，不要手算。省略 entry_price 时自动使用本地缓存现价。",
            {
                "symbol": {"type": "string", "description": "交易对，如 BTCUSDT"},
                "direction": {
                    "type": "string",
                    "enum": ["long", "short"],
                    "description": "方向：long 或 short",
                },
                "account_capital": {
                    "type": "number",
                    "description": "账户本金（正数，例如 20000）",
                },
                "risk_per_trade": {
                    "type": "number",
                    "description": "单笔风险百分比（0–100，例如 1 表示 1%）",
                },
                "stop_loss_price": {
                    "type": "number",
                    "description": "止损价（正数）",
                },
                "entry_price": {
                    "type": "number",
                    "description": "可选入场价；省略时自动取本地缓存现价",
                },
                "target_price": {
                    "type": "number",
                    "description": "可选目标止盈价，用于计算盈亏比与最小 RR 门槛校验",
                },
                "min_rr": {
                    "type": "number",
                    "description": "可选最低盈亏比门槛（默认跟随系统标准门槛）",
                },
            },
            ["symbol", "direction", "account_capital", "risk_per_trade", "stop_loss_price"],
        ),
        _schema(
            "diff_report_to_now",
            "对比一份历史报告成稿时刻与此刻盘面的确定性时空差值（持仓管理优先工具，纯本地只读）。"
            "一次返回：价格位移、已走已收盘 K 线数、选定方案事后实盘路径核验、距止损/TP1 百分比、"
            "当前盘中已刺破结构、衍生品拥挤度/费率/OI 变化、报告后新增画布资产数、已设防/已触发提醒数与用户决定便签。",
            {"report_id": {"type": "string", "description": "要对照的历史报告 ID"}},
            ["report_id"],
        ),
        _schema(
            "simulate_position_action",
            "持仓管理确定性 Decimal 推演计算器（只读测算、不落单）。涉及推保本/移动止损锁利（move_stop）、"
            "分批止盈综合 R（partial_take_profit）或回调加仓均价与最大可加仓量（scale_in）时必须调用，严禁手算。"
            "省略 current_price 时自动使用本地缓存现价。",
            {
                "symbol": {"type": "string", "description": "交易对，如 BTCUSDT"},
                "direction": {"type": "string", "enum": ["long", "short"]},
                "action": {
                    "type": "string",
                    "enum": ["move_stop", "partial_take_profit", "scale_in"],
                    "description": "推演动作：move_stop / partial_take_profit / scale_in",
                },
                "entry_price": {"type": "number", "description": "当前持仓均价"},
                "position_size": {"type": "number", "description": "当前持仓数量（基础币数量）"},
                "new_stop_loss": {
                    "type": "number",
                    "description": "调整后的新止损价（允许在盈利侧锁利）",
                },
                "current_price": {"type": "number", "description": "可选现价；省略取本地缓存价"},
                "initial_stop_loss": {
                    "type": "number",
                    "description": "可选原始止损价，用于换算 1R 基准",
                },
                "target_price": {
                    "type": "number",
                    "description": "可选目标价，用于测算剩余边际盈亏比",
                },
                "reduce_pct": {
                    "type": "number",
                    "description": "partial_take_profit 必填：本次平仓百分比 (0,100)",
                },
                "reduce_price": {"type": "number", "description": "可选减仓价格，省略取现价"},
                "add_size": {
                    "type": "number",
                    "description": "scale_in 可选加仓数量；省略且给定本金与风控上限时自动反推最大可加量",
                },
                "add_price": {"type": "number", "description": "可选加仓价格，省略取现价"},
                "account_capital": {"type": "number", "description": "可选账户本金（USDT）"},
                "max_risk_pct": {
                    "type": "number",
                    "description": "可选联合最大风险占本金百分比 (0,100]",
                },
            },
            ["symbol", "direction", "action", "entry_price", "position_size", "new_stop_loss"],
        ),
    ]


def _research_tool_schemas() -> list[dict[str, object]]:
    return [
        _schema(
            "get_symbol_research_stats",
            "基于本地已存 K 线即时计算单标的深度确定性统计（纯本地不联网）："
            "volume_profile（长周期价格分桶 POC / 70% 价值区 / HVN 高量峰 / 两峰间 LVN 低量真空带）、"
            "session_flow（按 UTC 拆解亚盘/欧盘/美盘净主动买卖量）、"
            "historical_analogs（5 套固定正交条件历史基率、30D/90D 分布、二次回踩率、MAE/MFE 与全部失效日期清单；"
            "本地 1D 不足 365 天或命中不足 5 次时如实报样本不足，不私自下载）。",
            {
                "symbol": {"type": "string", "description": "交易对，如 BTCUSDT"},
                "analyses": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": ["volume_profile", "session_flow", "historical_analogs"],
                    },
                    "description": "可选要计算的统计项数组；省略时全部计算",
                },
                "lookback_days": {
                    "type": "integer",
                    "description": "筹码分布回看天数（14–730，默认 180）",
                },
                "session_days": {
                    "type": "integer",
                    "description": "时段主动流回看天数（3–90，默认 30）",
                },
                "analog_preset": {
                    "type": "string",
                    "enum": [
                        "extreme_oversold_volume",
                        "extreme_overbought_volume",
                        "deep_drawdown",
                        "volatility_squeeze",
                        "ma200_breakdown",
                    ],
                    "description": "历史样本条件预设，默认 extreme_oversold_volume",
                },
                "analog_threshold": {
                    "type": "number",
                    "description": "可选阈值覆盖（如 RSI 阈值或回撤百分比）",
                },
            },
            ["symbol"],
        ),
        _schema(
            "scan_market_breadth",
            "全市场三级内存选美漏斗（纯内存不落本地行情库，不创建新币 .db 文件）："
            "以 2 次全市场公开请求粗筛 Top N 液态 USDT 永续合约得到全市场广度、费率中位数与 BTC 成交占比，"
            "并对入围候选内存精筛 90D 相对 BTC 强弱、跨品种背离、20D RVOL 与现货对照。"
            "若当前出口地区受限（如美区 451）或限流则如实返回错误状态。",
            {
                "top_n": {"type": "integer", "description": "液态合约样本数（15–100，默认 50）"},
            },
            [],
        ),
        _schema(
            "get_macro_and_review_summary",
            "纯本地只读汇总宏观体制缓存（FRED 利率/VIX/高收益信用利差 OAS 与 Yahoo Finance 跨市场相关性）、"
            "Deribit 期权持仓墙缓存，以及最近历史报告的事后核验聚合统计（含周期/来源/置信度与用户决定三组对照）。"
            "不触发外部网络请求；未同步的源会如实标注 never_synced。",
            {
                "symbol": {
                    "type": "string",
                    "description": "可选过滤标的（同时决定期权墙币种 BTC/ETH）",
                },
                "include_macro": {
                    "type": "boolean",
                    "description": "是否包含宏观体制缓存，默认 true",
                },
                "include_option_wall": {
                    "type": "boolean",
                    "description": "是否包含期权持仓墙缓存，默认 true",
                },
                "include_report_review": {
                    "type": "boolean",
                    "description": "是否包含历史报告聚合核验，默认 true",
                },
                "report_review_limit": {
                    "type": "integer",
                    "description": "聚合报告条数（5–100，默认 30）",
                },
            },
            [],
        ),
    ]


def _web_tool_schemas() -> list[dict[str, object]]:
    return [
        _schema(
            "web_search",
            "联网搜索（DeepSeek Search API）。返回标题/URL/摘要，不返回正文；要正文用 web_fetch。"
            "每源摘要最多 2k 字，整轮摘要 + snippet 合计最多 20k；truncated=true 表示只看到一部分。"
            "retrieved_at 是检索时刻。",
            {
                "query": {"type": "string"},
                "count": {"type": "integer", "maximum": 10, "default": 10},
            },
            ["query"],
        ),
        _schema(
            "web_fetch",
            "抓取一个公开网页的 Markdown 正文（DeepSeek 服务端执行）。每轮最多 3 页、"
            "每页最多 10 万字符；不接受带凭据、超过 2048 字符或本地/内网地址。"
            "truncated=true 表示只取到前 10 万字符；retrieved_at 是抓取时刻。",
            {"url": {"type": "string", "format": "uri"}},
            ["url"],
        ),
    ]
