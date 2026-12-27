"""Research evidence-card copy."""

from __future__ import annotations

TEXT_ZH: dict[str, str] = {
    "research.evidence.flow_side.buy": "偏主动买盘",
    "research.evidence.flow_side.sell": "偏主动卖压",
    "research.evidence.flow_side.balanced": "多空均衡",
    "research.evidence.status.ok": "正常",
    "research.evidence.status.cached": "本地缓存",
    "research.evidence.status.region_restricted": "当前出口地区受限",
    "research.evidence.status.rate_limited": "触发上游限流",
    "research.evidence.status.insufficient_history": "本地日线历史不足",
    "research.evidence.status.insufficient_samples": "命中样本不足",
    "research.evidence.status.no_data": "暂无本地数据",
    "research.evidence.status.missing_taker_volume": "缺少主动成交量",
    "research.evidence.status.never_synced": "尚未同步",
    "research.evidence.status.not_scanned": "尚未扫描",
    "research.evidence.status.upstream_unavailable": "上游暂不可用",
    "research.evidence.status.error": "上游异常",
    "research.evidence.breadth_tag.leader": "相对强势领涨",
    "research.evidence.breadth_tag.resilient_divergence": "逆势抗跌底背离",
    "research.evidence.breadth_tag.funding_squeeze": "负费率轧空关注",
    "research.evidence.breadth_tag.watchlist_peer": "自选参照",
    "research.evidence.breadth_tag.weak": "相对走弱",
    "research.evidence.outcome.awaiting_entry": "待入场触发",
    "research.evidence.outcome.entered_open": "已触发持仓中",
    "research.evidence.outcome.tp1_hit": "已触达第一目标",
    "research.evidence.outcome.tp2_hit": "已触达第二目标",
    "research.evidence.outcome.target_hit": "已触达最终目标",
    "research.evidence.outcome.invalidated": "已触及失效位",
    "research.evidence.outcome.missed": "踏空未入场",
    "research.evidence.outcome.ambiguous_intrabar": "同根 K 线先后不可判定",
    "research.evidence.outcome.data_gap": "事后 K 线存在缺口",
    "research.evidence.outcome.no_post_data": "暂无事后已收盘 K 线",
    "research.evidence.outcome.not_applicable": "无激活方案",
    "research.evidence.macro.metric": "{label}：{value}{unit}{suffix}",
    "research.evidence.macro.percentile": "252 日分位 P{value}",
    "research.evidence.macro.date": "{date}",
    "research.evidence.macro.suffix_both": "（{percentile}，{date}）",
    "research.evidence.macro.suffix_percentile": "（{percentile}）",
    "research.evidence.macro.suffix_date": "（{date}）",
    "research.evidence.macro.correlation": (
        "BTC 与 {label}：20 日相关 {corr20:+.2f} / 120 日 {corr120:+.2f} / 年内回撤 {drawdown:.1f}%"
    ),
    "research.evidence.macro.uncached": "尚未同步的宏观序列：{count} 项",
    "research.evidence.macro.title": "宏观体制与跨资产相关性",
    "research.evidence.macro.source_label": "FRED 与 Yahoo 本地宏观缓存",
    "research.evidence.macro.prov_label": "FRED 与 Yahoo 本地宏观序列缓存",
    "research.evidence.vp.ref_close_same": "当前参考价：{price}",
    "research.evidence.vp.close_and_spot": (
        "日线末根收盘：{close} · 筹码参考现价（{timeframe}）：{spot}"
    ),
    "research.evidence.vp.ref_spot": "当前参考价：{price}",
    "research.evidence.vp.latest_close": "日线末根收盘：{price}",
    "research.evidence.vp.cycle_ma200": (
        "200 日均线：{ma200}（偏离 {dev:+.1f}%）· 年内回撤 {drawdown:.1f}% · 20 日波动率 {rv}%"
    ),
    "research.evidence.vp.poc_va": "核心筹码峰 POC：{poc} · 70% 价值区：{va}",
    "research.evidence.vp.hvn": "高量筹码带 HVN：{range}（占 {share}%）",
    "research.evidence.vp.lvn": "低量真空带 LVN：{range}（占 {share}%）",
    "research.evidence.vp.summary": (
        "参考价 {price} · 核心筹码峰 {poc} · 识别 {count} 处低量真空带"
    ),
    "research.evidence.vp.status": "筹码状态：{status}（已扫 {bars} 根）",
    "research.evidence.vp.unavailable": "长周期筹码暂不可用（{status}）。",
    "research.evidence.vp.title": "{sym} 长周期筹码地形与真空带（{days} 天）",
    "research.evidence.vp.source_label": "本地 {timeframe} 周期 K 线",
    "research.evidence.vp.prov_label": ("本地 {sym} {timeframe} 长周期筹码统计（{bars} 根）"),
    "research.evidence.sf.fact": ("{label}（{hours}）：净主动量 {net}，主动买盘占比 {buy_pct}%"),
    "research.evidence.sf.status": "状态：{status}（主动量覆盖率 {coverage}%）",
    "research.evidence.sf.title": "{sym} 亚/欧/美时段主动买卖拆解",
    "research.evidence.sf.summary": ("主导时段：{session}（{side}），主动量覆盖率 {coverage}%"),
    "research.evidence.sf.source_label": "本地 {timeframe} 主动成交量",
    "research.evidence.sf.prov_label": "本地 {sym} 全球时段主动流拆解（{bars} 根）",
    "research.evidence.an.rule": "触发条件：{rule}",
    "research.evidence.an.path30": (
        "30 日分布：胜率 {win}（中位收益 {med}）· 二次回踩率 {retest} · 中位回撤 {mae}"
    ),
    "research.evidence.an.path90": ("90 日分布：胜率 {win}（中位收益 {med}）· 中位最大浮盈 {mfe}"),
    "research.evidence.an.failed_dates": "90 日走坏反例日期：{dates}",
    "research.evidence.an.summary_ok": (
        "命中 {count} 次样本（覆盖 {days} 天）· 30 日胜率 {win30} · 90 日胜率 {win90}"
    ),
    "research.evidence.an.status_fact": ("样本状态：{status}（已覆盖 {days} 天，命中 {count} 次）"),
    "research.evidence.an.status_summary": "{status}（已覆盖 {days} 天）",
    "research.evidence.an.title": "{sym} 历史条件样本客观基率",
    "research.evidence.an.source_label": "本地 1D 全历史日线",
    "research.evidence.an.prov_label": "本地 {sym} 日线历史条件样本扫描（{days} 天）",
    "research.evidence.opt.summary_ok": (
        "看涨持仓 {call} · 看跌持仓 {put} · 认沽/认购比 {ratio} · 隐含波动率 {iv}%"
    ),
    "research.evidence.opt.underlying": "Deribit 标的价格参考：{price}",
    "research.evidence.opt.wall_item": "{strike}（{oi}）",
    "research.evidence.opt.put_walls": "下方看跌持仓墙：{items}",
    "research.evidence.opt.call_walls": "上方看涨持仓墙：{items}",
    "research.evidence.opt.expiries": "核心到期交割：{items}",
    "research.evidence.opt.status": "Deribit 期权状态：{status}",
    "research.evidence.opt.title": "{currency} Deribit 期权持仓墙",
    "research.evidence.opt.source_label": "Deribit 公开期权接口",
    "research.evidence.opt.prov_label": "Deribit {currency} 期权持仓汇总（{status}）",
    "research.evidence.br.fact": (
        "前 {size} 液态合约上涨占比 {advancing}% · 24 小时中位涨跌 {median:+.2f}% · "
        "BTC 成交占比 {btc_share}%"
    ),
    "research.evidence.br.candidate": (
        "{symbol}（{tag} · {wl}）：24 小时 {change:+.1f}%，7 日相对强弱 {rs7}，量比 {rvol}"
    ),
    "research.evidence.br.wl.in": "自选",
    "research.evidence.br.wl.out": "自选外",
    "research.evidence.br.unavailable": (
        "全市场广度暂不可用：{status}（切换非受限出口后可即时扫描）"
    ),
    "research.evidence.br.title": "全市场广度与三级选美漏斗",
    "research.evidence.br.source_label": "全市场内存广度扫描（零落盘）",
    "research.evidence.br.prov_label": "全市场液态合约广度扫描{prefix}（{status}）",
    "research.evidence.review.fact_overall": (
        "历史报告 {total} 份（已核验 {evaluated} · 已触发 {triggered} · 止盈 {wins} · "
        "止损 {losses} · 踏空 {missed}）"
    ),
    "research.evidence.review.fact_stats": (
        "综合胜率 {win_rate}% · 平均盈亏比 {avg_r}R · 平均浮盈 {avg_mfe}R · 平均回撤 {avg_mae}R"
    ),
    "research.evidence.review.fact_decision": (
        "主观决定（{bucket}）：{total} 份，触发 {triggered}，胜率 {win_rate}%，均 R {avg_r}"
    ),
    "research.evidence.review.decision.adopted": "已采纳",
    "research.evidence.review.decision.adjusted": "调整执行",
    "research.evidence.review.decision.skipped": "已跳过",
    "research.evidence.review.decision.unmarked": "未记录",
    "research.evidence.review.title": "历史报告核验与主观决定审计",
    "research.evidence.review.source_label": "本机报告事后核验服务",
    "research.evidence.review.prov_label": "本机历史报告核验聚合（{total} 份）",
    "research.evidence.diff.fact_main": (
        "参考报告 {symbol} {timeframe}（{direction}）：成稿价 {report_price} → "
        "现价 {current_price}（{change}%）"
    ),
    "research.evidence.diff.direction.long": "偏多",
    "research.evidence.diff.direction.short": "偏空",
    "research.evidence.diff.direction.neutral": "中性",
    "research.evidence.diff.fact_outcome": (
        "核验状态：{outcome} · 已过 {bars} 根 · 实际 R {realized} · 浮盈 {mfe} · 回撤 {mae}"
    ),
    "research.evidence.diff.breached": "结构刺破：{items}",
    "research.evidence.diff.derivatives": "衍生品变化：{items}",
    "research.evidence.diff.title": "错账复盘：报告成稿至今盘面差分",
    "research.evidence.diff.source_label": "本机报告与实盘差分",
}

TEXT_EN: dict[str, str] = {
    "research.evidence.flow_side.buy": "buy-dominated",
    "research.evidence.flow_side.sell": "sell-dominated",
    "research.evidence.flow_side.balanced": "balanced",
    "research.evidence.status.ok": "ok",
    "research.evidence.status.cached": "cached",
    "research.evidence.status.region_restricted": "region restricted",
    "research.evidence.status.rate_limited": "rate limited",
    "research.evidence.status.insufficient_history": "insufficient daily history",
    "research.evidence.status.insufficient_samples": "insufficient samples",
    "research.evidence.status.no_data": "no local data",
    "research.evidence.status.missing_taker_volume": "missing taker volume",
    "research.evidence.status.never_synced": "not synced",
    "research.evidence.status.not_scanned": "not scanned",
    "research.evidence.status.upstream_unavailable": "upstream unavailable",
    "research.evidence.status.error": "upstream error",
    "research.evidence.breadth_tag.leader": "RS leader",
    "research.evidence.breadth_tag.resilient_divergence": "resilient divergence",
    "research.evidence.breadth_tag.funding_squeeze": "negative-funding squeeze",
    "research.evidence.breadth_tag.watchlist_peer": "watchlist peer",
    "research.evidence.breadth_tag.weak": "lagging",
    "research.evidence.outcome.awaiting_entry": "awaiting entry",
    "research.evidence.outcome.entered_open": "entered open",
    "research.evidence.outcome.tp1_hit": "tp1 hit",
    "research.evidence.outcome.tp2_hit": "tp2 hit",
    "research.evidence.outcome.target_hit": "target hit",
    "research.evidence.outcome.invalidated": "invalidated",
    "research.evidence.outcome.missed": "missed",
    "research.evidence.outcome.ambiguous_intrabar": "ambiguous intrabar",
    "research.evidence.outcome.data_gap": "data gap",
    "research.evidence.outcome.no_post_data": "no post data",
    "research.evidence.outcome.not_applicable": "not applicable",
    "research.evidence.macro.metric": "{label}: {value}{unit}{suffix}",
    "research.evidence.macro.percentile": "(252D P{value})",
    "research.evidence.macro.date": "[{date}]",
    "research.evidence.macro.suffix_both": " ({percentile}) {date}",
    "research.evidence.macro.suffix_percentile": " ({percentile})",
    "research.evidence.macro.suffix_date": " {date}",
    "research.evidence.macro.correlation": (
        "BTC vs {label}: 20D={corr20:+.2f} / 120D={corr120:+.2f} / DD={drawdown:.1f}%"
    ),
    "research.evidence.macro.uncached": "Uncached series: {count}",
    "research.evidence.macro.title": "Macro Regime & Cross-Asset Correlation",
    "research.evidence.macro.source_label": "FRED + Yahoo Macro Cache",
    "research.evidence.macro.prov_label": "FRED & Yahoo local macro cache",
    "research.evidence.vp.ref_close_same": "Reference spot/close: {price}",
    "research.evidence.vp.close_and_spot": (
        "Latest 1D close: {close} · Profile spot ({timeframe}): {spot}"
    ),
    "research.evidence.vp.ref_spot": "Reference spot: {price}",
    "research.evidence.vp.latest_close": "Latest 1D close: {price}",
    "research.evidence.vp.cycle_ma200": (
        "Cycle MA200: {ma200} ({dev:+.1f}%) · 365D DD: {drawdown:.1f}% · 20D RV: {rv}%"
    ),
    "research.evidence.vp.poc_va": "POC: {poc} · 70% VA: {va}",
    "research.evidence.vp.hvn": "HVN: {range} ({share}%)",
    "research.evidence.vp.lvn": "LVN vacuum: {range} ({share}%)",
    "research.evidence.vp.summary": ("Spot {price} · POC {poc} · {count} LVN band(s)"),
    "research.evidence.vp.status": "Status: {status} ({bars} bars)",
    "research.evidence.vp.unavailable": "Volume profile unavailable ({status}).",
    "research.evidence.vp.title": "{sym} Long-Range Volume Profile ({days}D)",
    "research.evidence.vp.source_label": "Local {timeframe} klines",
    "research.evidence.vp.prov_label": ("Local {sym} {timeframe} volume profile ({bars} bars)"),
    "research.evidence.sf.fact": ("{label} ({hours}): net {net}, buy share {buy_pct}%"),
    "research.evidence.sf.status": "Status: {status} (taker coverage {coverage}%)",
    "research.evidence.sf.title": "{sym} Global Session Taker Flow",
    "research.evidence.sf.summary": ("Dominant: {session} ({side}), coverage {coverage}%"),
    "research.evidence.sf.source_label": "Local {timeframe} taker volume",
    "research.evidence.sf.prov_label": "Local {sym} session taker flow ({bars} bars)",
    "research.evidence.an.rule": "Rule: {rule}",
    "research.evidence.an.path30": (
        "30D path: win {win} (med {med}) · retest {retest} · med MAE {mae}"
    ),
    "research.evidence.an.path90": "90D path: win {win} (med {med}) · med MFE {mfe}",
    "research.evidence.an.failed_dates": "Failed 90D dates: {dates}",
    "research.evidence.an.summary_ok": (
        "{count} samples ({days}d) · 30D win {win30} · 90D win {win90}"
    ),
    "research.evidence.an.status_fact": ("Status: {status} ({days}d covered, {count} samples)"),
    "research.evidence.an.status_summary": "{status} ({days}d)",
    "research.evidence.an.title": "{sym} Historical Analog Base Rate",
    "research.evidence.an.source_label": "Local 1D full history",
    "research.evidence.an.prov_label": "Local {sym} 1D analog scan ({days}d)",
    "research.evidence.opt.summary_ok": ("Call OI {call} · Put OI {put} · P/C {ratio} · IV {iv}%"),
    "research.evidence.opt.underlying": "Deribit underlying spot: {price}",
    "research.evidence.opt.wall_item": "{strike} ({oi})",
    "research.evidence.opt.put_walls": "Top Put Walls: {items}",
    "research.evidence.opt.call_walls": "Top Call Walls: {items}",
    "research.evidence.opt.expiries": "Major Expiries: {items}",
    "research.evidence.opt.status": "Deribit status: {status}",
    "research.evidence.opt.title": "{currency} Deribit Option Walls",
    "research.evidence.opt.source_label": "Deribit Public REST",
    "research.evidence.opt.prov_label": "Deribit {currency} options summary ({status})",
    "research.evidence.br.fact": (
        "Top {size} advancing {advancing}% · median 24h {median:+.2f}% · BTC vol share {btc_share}%"
    ),
    "research.evidence.br.candidate": (
        "{symbol} ({tag}, {wl}): 24h {change:+.1f}%, 7D RS {rs7}, RVOL {rvol}"
    ),
    "research.evidence.br.wl.in": "watchlist",
    "research.evidence.br.wl.out": "outside watchlist",
    "research.evidence.br.unavailable": "Market breadth unavailable: {status}",
    "research.evidence.br.title": "Market-Wide Breadth & Rotation Funnel",
    "research.evidence.br.source_label": "Binance Ephemeral Funnel (0 disk writes)",
    "research.evidence.br.prov_label": "Ephemeral {prefix}market breadth funnel ({status})",
    "research.evidence.review.fact_overall": (
        "Reports={total}, evaluated={evaluated}, triggered={triggered}, wins={wins}, "
        "losses={losses}, missed={missed}"
    ),
    "research.evidence.review.fact_stats": (
        "Win rate {win_rate}% · avg R {avg_r} · avg MFE {avg_mfe}R · avg MAE {avg_mae}R"
    ),
    "research.evidence.review.fact_decision": (
        "Decision ({bucket}): n={total}, triggered={triggered}, win {win_rate}%, avg R {avg_r}"
    ),
    "research.evidence.review.decision.adopted": "adopted",
    "research.evidence.review.decision.adjusted": "adjusted",
    "research.evidence.review.decision.skipped": "skipped",
    "research.evidence.review.decision.unmarked": "unmarked",
    "research.evidence.review.title": "Personal Report Outcome & Decision Audit",
    "research.evidence.review.source_label": "Local Report Outcome Service",
    "research.evidence.review.prov_label": "Local outcome aggregate ({total} reports)",
    "research.evidence.diff.fact_main": (
        "Report {symbol} {timeframe} ({direction}) @ {report_price} -> now "
        "{current_price} ({change}%)"
    ),
    "research.evidence.diff.direction.long": "long",
    "research.evidence.diff.direction.short": "short",
    "research.evidence.diff.direction.neutral": "neutral",
    "research.evidence.diff.fact_outcome": (
        "Outcome: {outcome} · bars {bars} · realized R {realized} · MFE {mfe} · MAE {mae}"
    ),
    "research.evidence.diff.breached": "Breached: {items}",
    "research.evidence.diff.derivatives": "Derivatives shift: {items}",
    "research.evidence.diff.title": "Post-Mortem Report-to-Now Diff",
    "research.evidence.diff.source_label": "Local Report + Outcome Diff",
}
