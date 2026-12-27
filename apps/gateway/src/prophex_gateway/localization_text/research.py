"""Research cockpit, orchestration, anchor, and sync copy."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "research.anchor.price.floor": "现价 {price} 已跌破战略下沿证伪位 {level}。",
    "research.anchor.price.ceiling": "现价 {price} 已突破战略上沿证伪位 {level}。",
    "research.anchor.macro.credit_stress": "宏观高收益信用利差进入信用预警体制。",
    "research.anchor.macro.rule_breached": (
        "触发宏观红线：{metric}当前 {actual}（触发条件 {op} {threshold}）。"
    ),
    "research.anchor.metric_display.VIXCLS": "波动率 VIX（VIXCLS）",
    "research.anchor.metric_display.BAMLH0A0HYM2": "高收益信用利差 OAS（BAMLH0A0HYM2）",
    "research.anchor.metric_display.DFII10": "美债 10Y 实际利率 TIPS（DFII10）",
    "research.anchor.metric_display.DGS10": "美债 10Y 名义利率（DGS10）",
    "research.anchor.metric_display.T10Y2Y": "美债 10Y-2Y 利差（T10Y2Y）",
    "research.anchor.metric_display.FED_NET_LIQ": "美联储净流动性（FED_NET_LIQ）",
    "research.anchor.expired": "战略基线已于 {stamp} 到期。",
    "research.bridge.markdown_title": "# Prophex 战略研究确定性事实包（{scope}）",
    "research.bridge.import_label": "外部 SOTA 研报综合（{source_model}）",
    "research.bridge.default_regime": "战略观察体制",
    "research.cockpit.macro.title": "宏观流动性与信用风压触发预警",
    "research.cockpit.macro.rationale": "宏观风压进入警戒区间。{regime}{pressure}",
    "research.cockpit.macro.prompt": (
        "结合美联储净流动性、实际利率、高收益信用利差与 BTC 大周期筹码，"
        "评估当下是系统性防御期还是恐慌出清窗口。"
    ),
    "research.cockpit.topic.gap.below": "低于",
    "research.cockpit.topic.gap.above": "高于",
    "research.cockpit.topic.vp.extra_lvn": " · 处于 LVN 真空带",
    "research.cockpit.topic.vp.extra_sell": " · 近 30 日偏卖压",
    "research.cockpit.topic.vp.title": "{symbol} 现价{gap_dir}长周期 POC {pct:.1f}%{extra}",
    "research.cockpit.topic.vp.rationale": "核心筹码峰 {poc} · 现价 {spot}",
    "research.cockpit.topic.vp.prompt": (
        "深度拆解 {symbol} 现价偏离长周期 POC（{gap:+.1f}%）、LVN 真空带与亚欧美时段主动流，"
        "判断当前属于中继承压还是底部换手。"
    ),
    "research.cockpit.topic.analog.title": "同类历史样本 30D 二次回踩率达 {retest:.0f}%",
    "research.cockpit.topic.analog.rationale": "{count} 次样本 · 90D 胜率 {win}%",
    "research.cockpit.topic.analog.prompt": (
        "结合 {symbol} 历史同类样本（{count} 次，30 日二探率 {retest:.0f}%）、"
        "长周期筹码与宏观水龙头，制定大周期分批与耐心等待节奏。"
    ),
    "research.cockpit.topic.rotation.title": "全市场上涨占比 {advancing}%",
    "research.cockpit.topic.rotation.rationale": "已扫描 {size} 个高流动性合约",
    "research.cockpit.topic.rotation.prompt": (
        "评估当前全市场资金广度、BTC 成交占比与逆势抗跌龙头，判断资金是否已具备外溢轮动条件。"
    ),
    "research.cockpit.topic.cycle.title": "{symbol} 相对 MA200 偏离 {dev:+.1f}%",
    "research.cockpit.topic.cycle.rationale": "日线收盘 {close} · MA200 {ma200}",
    "research.cockpit.topic.cycle.prompt": (
        "结合 {symbol} 相对 MA200 偏离（{dev:+.1f}%）、宏观水龙头与长周期筹码，"
        "校准未来 2–8 周的战略总基调。"
    ),
    "research.cockpit.tripped.reason_fallback": "已触及机械失效红线。",
    "research.cockpit.tripped.notice": ("此前生效的战略基线「{title}」已自动停用：{reason}"),
    "research.service.stage.collecting": "正在采集确定性宏观与盘面物证",
    "research.service.stage.completed": "战略研报已成稿",
    "research.service.stage.web_research": "正在联网检索近期宏观催化与市场新闻",
    "research.service.stage.computing": "正在计算确定性筹码、宏观与历史基率物证",
    "research.service.stage.synthesizing": "正在综合战略研报正文与基线票据",
    "research.service.title": "{sym} 战略研究备忘录",
    "research.service.web.title": "联网检索外部信源",
    "research.service.web.summary": "已检索 {count} 条外部信源用于交叉验真。",
    "research.service.web.source_label": "联网检索信源",
    "research.service.model_not_configured": (
        "model_not_configured: 请先在设置页配置可用的 DeepSeek API Key。"
    ),
    "research.service.anchor.default_regime": "战略观察体制",
    "research.service.lens_question.panoramic_macro": (
        "一次性穿透宏观净流动性与跨资产体制、大盘周期与长周期筹码地形、时段主动流、期权墙、"
        "历史周期基率与全市场广度，给出未来 2–8 周的全局战略总基调与失效红线。"
    ),
    "research.service.lens_question.macro_regime": (
        "评估当前宏观流动性体制、美联储净流动性、跨资产相关性切换与未来两周核心外部风压。"
    ),
    "research.service.lens_question.structure_base_rate": (
        "解剖大盘/焦点标的的长周期筹码地形（LVN/POC）、全球时段主动流与历史同特征样本基率。"
    ),
    "research.service.lens_question.market_rotation": (
        "评估全市场液态合约广度、资金温度与相对强弱领涨/抗跌候选。"
    ),
    "research.service.lens_question.report_review": (
        "审计历史分析报告的事后实盘核验分布与主观决定表现，定位主要失血根因。"
    ),
    "research.service.lens_question.custom_deep_dive": "围绕焦点标的与盘面反常开展单点深潜研究。",
    "research.sync.waiting": "等待开始",
    "research.sync.cancelling": "正在取消，当前请求结束后停止",
    "research.sync.macro.all_failed": "全部外部宏观源同步失败",
    "research.sync.macro.all_fresh": "外部源已是最新（12 小时内）",
    "research.sync.macro.partial": "外部源同步完成（部分源失败）",
    "research.sync.macro.synced": "外部源同步完成",
    "research.sync.breadth.catalog": "正在拉取全市场合约目录",
    "research.sync.breadth.daily": "已取 {done}/{total} 标的{suffix}",
    "research.sync.breadth.scanned": "广度扫描完成",
    "research.sync.breadth.completed": "全市场广度扫描完成",
    "research.sync.daily.page": "第 {shown}/{total} 页",
    "research.sync.daily.already": "已就绪（{days} 天）",
    "research.sync.daily.filled": "日线补齐完成（{days} 天）",
    "research.sync.cancelled": "已取消",
    "research.audit.missing_date": (
        "有 {count} 条联网信源未标明发布日期，阅读外部催化结论时请核查时效。"
    ),
    "research.audit.stale": ("有 {count} 条联网信源发布时间早于 30 天前，可能已滞后于当前盘面。"),
}

TEXT_EN: dict[str, str] = {
    "research.anchor.price.floor": "Live price {price} breached invalidation floor {level}.",
    "research.anchor.price.ceiling": "Live price {price} breached invalidation ceiling {level}.",
    "research.anchor.macro.credit_stress": "Macro credit spread entered credit_stress regime.",
    "research.anchor.macro.rule_breached": (
        "Macro rule breached: {metric} = {actual} ({op} {threshold})."
    ),
    "research.anchor.metric_display.VIXCLS": "VIXCLS",
    "research.anchor.metric_display.BAMLH0A0HYM2": "BAMLH0A0HYM2",
    "research.anchor.metric_display.DFII10": "DFII10",
    "research.anchor.metric_display.DGS10": "DGS10",
    "research.anchor.metric_display.T10Y2Y": "T10Y2Y",
    "research.anchor.metric_display.FED_NET_LIQ": "FED_NET_LIQ",
    "research.anchor.expired": "Strategic anchor expired at {stamp}.",
    "research.bridge.markdown_title": "# Prophex Strategic Research Fact Bundle ({scope})",
    "research.bridge.import_label": "External SOTA synthesis ({source_model})",
    "research.bridge.default_regime": "Strategic Context",
    "research.cockpit.macro.title": "Macro liquidity & credit pressure alert",
    "research.cockpit.macro.rationale": "Regime {regime}, pressure {pressure}.",
    "research.cockpit.macro.prompt": (
        "Assess whether macro credit/liquidity pressure implies defensive positioning or "
        "a capitulation base."
    ),
    "research.cockpit.topic.gap.below": "below",
    "research.cockpit.topic.gap.above": "above",
    "research.cockpit.topic.vp.extra_lvn": " · inside LVN vacuum",
    "research.cockpit.topic.vp.extra_sell": " · net 30D sell flow",
    "research.cockpit.topic.vp.title": (
        "{symbol} trades {pct:.1f}% {gap_dir} long-range POC{extra}"
    ),
    "research.cockpit.topic.vp.rationale": "POC {poc} · spot {spot}",
    "research.cockpit.topic.vp.prompt": (
        "Analyze {symbol} long-range volume profile deviation ({gap:+.1f}% vs POC), "
        "session flow, and cycle base rate to judge continuation vs bottoming."
    ),
    "research.cockpit.topic.analog.title": (
        "Historical analogs show {retest:.0f}% 30D retest rate"
    ),
    "research.cockpit.topic.analog.rationale": "{count} samples · 90D win {win}%",
    "research.cockpit.topic.analog.prompt": (
        "Evaluate {symbol} historical analog base rate ({count} samples, "
        "{retest:.0f}% 30D retest) alongside macro liquidity and options walls."
    ),
    "research.cockpit.topic.rotation.title": "Market breadth {advancing}% advancing",
    "research.cockpit.topic.rotation.rationale": "{size} liquid perps scanned",
    "research.cockpit.topic.rotation.prompt": (
        "Evaluate cross-market breadth, BTC volume share, and resilient divergence leaders."
    ),
    "research.cockpit.topic.cycle.title": "{symbol} deviates {dev:+.1f}% from MA200",
    "research.cockpit.topic.cycle.rationale": "Close {close} · MA200 {ma200}",
    "research.cockpit.topic.cycle.prompt": (
        "Assess {symbol} macro cycle position ({dev:+.1f}% vs MA200) across liquidity, "
        "volume profile, and options."
    ),
    "research.cockpit.tripped.reason_fallback": "Mechanical guardrail triggered.",
    "research.cockpit.tripped.notice": (
        'Active strategic anchor "{title}" was auto-disabled: {reason}'
    ),
    "research.service.stage.collecting": "Collecting deterministic evidence cards",
    "research.service.stage.completed": "Research memo finalized",
    "research.service.stage.web_research": "Searching external macro and market catalysts",
    "research.service.stage.computing": "Computing deterministic research evidence cards",
    "research.service.stage.synthesizing": "Synthesizing strategic memo and anchor card",
    "research.service.title": "{sym} Strategic Research",
    "research.service.web.title": "External Web Sources",
    "research.service.web.summary": "{count} sources retrieved for cross-verification.",
    "research.service.web.source_label": "DeepSeek Search",
    "research.service.model_not_configured": (
        "model_not_configured: Please configure a valid DeepSeek API key in Settings."
    ),
    "research.service.anchor.default_regime": "Strategic Observation",
    "research.service.lens_question.panoramic_macro": (
        "Synthesize macro liquidity, cross-asset regime, cycle position & volume profile, "
        "global session flow, option walls, historical base rates, and market breadth into "
        "one 2–8 week strategic briefing."
    ),
    "research.service.lens_question.macro_regime": (
        "Assess current macro liquidity regime, Fed net liquidity, cross-asset correlation "
        "shifts, and near-term external risk pressure."
    ),
    "research.service.lens_question.structure_base_rate": (
        "Analyze long-range volume profile (LVN/POC), global session taker flow, and "
        "historical analog base rates."
    ),
    "research.service.lens_question.market_rotation": (
        "Evaluate liquid perp market breadth, funding temperature, and relative-strength leaders."
    ),
    "research.service.lens_question.report_review": (
        "Audit historical report outcome distributions and user decision alpha to surface key leaks."
    ),
    "research.service.lens_question.custom_deep_dive": (
        "Conduct a focused single-point deep-dive research memo."
    ),
    "research.sync.waiting": "Waiting to start",
    "research.sync.cancelling": "Cancelling after current request completes",
    "research.sync.macro.all_failed": "All external macro sources failed",
    "research.sync.macro.all_fresh": "All external sources are already up to date",
    "research.sync.macro.partial": "External sources synced with partial errors",
    "research.sync.macro.synced": "External sources synced",
    "research.sync.breadth.catalog": "Fetching perpetual market catalog",
    "research.sync.breadth.daily": "Fetched {done}/{total} symbols{suffix}",
    "research.sync.breadth.scanned": "Market breadth scan completed",
    "research.sync.breadth.completed": "Market breadth scan completed",
    "research.sync.daily.page": "Page {shown}/{total}",
    "research.sync.daily.already": "Already sufficient ({days}d)",
    "research.sync.daily.filled": "Daily history filled ({days}d)",
    "research.sync.cancelled": "Cancelled",
    "research.audit.missing_date": "{count} web source(s) lacked an explicit publication date.",
    "research.audit.stale": "{count} web source(s) are older than 30 days.",
}
