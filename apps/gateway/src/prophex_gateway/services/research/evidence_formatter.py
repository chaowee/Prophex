"""战略研究物证卡与溯源台账的双语装配与量级自适应千分位格式化（零英文/代码枚举泄漏）。"""

from __future__ import annotations

import math
from datetime import datetime
from typing import cast

from prophex_gateway.json_types import JSONObject
from prophex_gateway.models.research import (
    CyclePositionSummary,
    DeribitOptionWallSnapshot,
    EvidenceAlertSeverity,
    HistoricalAnalogSummary,
    MacroRegimeSnapshot,
    MarketBreadthSummary,
    ReportOutcomeAggregate,
    ReportToNowDiff,
    ResearchEvidenceCard,
    ResearchProvenanceEntry,
    SessionFlowSummary,
    VolumeProfileSummary,
)
from prophex_gateway.services.infra.number_format import format_adaptive_number


def _as_json_obj(data: dict[str, object]) -> JSONObject:
    return cast(JSONObject, data)


def fmt_price(value: float | None) -> str:
    """按量级自适应格式化价格并加千分位（>=100 最多保 2 位并去尾零，低价币自适应有效位）。"""
    if value is None or not math.isfinite(value):
        return "--"
    mag = abs(value)
    if mag >= 100.0:
        formatted = f"{value:,.2f}"
        if formatted.endswith(".00"):
            return formatted[:-3]
        if formatted.endswith("0"):
            return formatted[:-1]
        return formatted
    if mag >= 1.0:
        return f"{value:,.2f}"
    adaptive = format_adaptive_number(value, min_digits=4, max_digits=8)
    return adaptive if adaptive is not None else "--"


def fmt_range(low: float | None, high: float | None) -> str:
    return f"{fmt_price(low)} – {fmt_price(high)}"


def fmt_int(value: float | int | None) -> str:
    if value is None or not math.isfinite(float(value)):
        return "--"
    return f"{round(float(value)):,}"


def fmt_signed_qty(value: float) -> str:
    if not math.isfinite(value):
        return "--"
    if abs(value) >= 100.0:
        return f"{value:+,.1f}"
    return f"{value:+,.2f}"


def fmt_flow_side(side: str, *, en: bool) -> str:
    if en:
        return {"buy": "buy-dominated", "sell": "sell-dominated", "balanced": "balanced"}.get(
            side, side
        )
    return {"buy": "偏主动买盘", "sell": "偏主动卖压", "balanced": "多空均衡"}.get(side, side)


def fmt_status_label(status: str, *, en: bool) -> str:
    if en:
        return {
            "ok": "ok",
            "cached": "cached",
            "region_restricted": "region restricted",
            "rate_limited": "rate limited",
            "insufficient_history": "insufficient daily history",
            "insufficient_samples": "insufficient samples",
            "no_data": "no local data",
            "missing_taker_volume": "missing taker volume",
            "never_synced": "not synced",
            "not_scanned": "not scanned",
            "upstream_unavailable": "upstream unavailable",
            "error": "upstream error",
        }.get(status, status)
    return {
        "ok": "正常",
        "cached": "本地缓存",
        "region_restricted": "当前出口地区受限",
        "rate_limited": "触发上游限流",
        "insufficient_history": "本地日线历史不足",
        "insufficient_samples": "命中样本不足",
        "no_data": "暂无本地数据",
        "missing_taker_volume": "缺少主动成交量",
        "never_synced": "尚未同步",
        "not_scanned": "尚未扫描",
        "upstream_unavailable": "上游暂不可用",
        "error": "上游异常",
    }.get(status, status)


def fmt_breadth_tag(tag: str, *, en: bool) -> str:
    if en:
        return {
            "leader": "RS leader",
            "resilient_divergence": "resilient divergence",
            "funding_squeeze": "negative-funding squeeze",
            "watchlist_peer": "watchlist peer",
            "weak": "lagging",
        }.get(tag, tag)
    return {
        "leader": "相对强势领涨",
        "resilient_divergence": "逆势抗跌底背离",
        "funding_squeeze": "负费率轧空关注",
        "watchlist_peer": "自选参照",
        "weak": "相对走弱",
    }.get(tag, tag)


def fmt_outcome_status(status: str, *, en: bool) -> str:
    if en:
        return status.replace("_", " ")
    return {
        "awaiting_entry": "待入场触发",
        "entered_open": "已触发持仓中",
        "tp1_hit": "已触达第一目标",
        "tp2_hit": "已触达第二目标",
        "target_hit": "已触达最终目标",
        "invalidated": "已触及失效位",
        "missed": "踏空未入场",
        "ambiguous_intrabar": "同根 K 线先后不可判定",
        "data_gap": "事后 K 线存在缺口",
        "no_post_data": "暂无事后已收盘 K 线",
        "not_applicable": "无激活方案",
    }.get(status, status)


def build_macro_evidence(
    macro: MacroRegimeSnapshot, *, now: datetime, en: bool
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    sev: EvidenceAlertSeverity = (
        "alert"
        if macro.pressure == "credit_stress" or macro.regime == "cross_asset_drain"
        else "warning"
        if macro.pressure == "tightening"
        else "info"
    )
    facts: list[str] = []
    for m in macro.metrics:
        unit_part = f" {m.unit}" if m.unit and m.unit != "%" else (m.unit or "")
        if en:
            pct = f" (252D P{m.percentile_252d})" if m.percentile_252d is not None else ""
            dt = f" [{m.latest_date}]" if m.latest_date else ""
            facts.append(f"{m.label}: {m.value}{unit_part}{pct}{dt}")
        else:
            bits = []
            if m.percentile_252d is not None:
                bits.append(f"252 日分位 P{m.percentile_252d}")
            if m.latest_date:
                bits.append(m.latest_date)
            meta = f"（{'，'.join(bits)}）" if bits else ""
            facts.append(f"{m.label}：{m.value}{unit_part}{meta}")
    for c in macro.correlations[:5]:
        if c.corr_recent_20d is None:
            continue
        if en:
            facts.append(
                f"BTC vs {c.label}: 20D={c.corr_recent_20d:+.2f} / 120D={c.corr_baseline_120d or 0:+.2f} / DD={c.drawdown_from_high_pct or 0:.1f}%"
            )
        else:
            facts.append(
                f"BTC 与 {c.label}：20 日相关 {c.corr_recent_20d:+.2f} / 120 日 {c.corr_baseline_120d or 0:+.2f} / 年内回撤 {c.drawdown_from_high_pct or 0:.1f}%"
            )
    if macro.data_gaps:
        facts.append(
            f"Uncached series: {len(macro.data_gaps)}"
            if en
            else f"尚未同步的宏观序列：{len(macro.data_gaps)} 项"
        )
    card = ResearchEvidenceCard(
        card_id="ev_macro_regime",
        kind="macro_regime",
        title="Macro Regime & Cross-Asset Correlation" if en else "宏观体制与跨资产相关性",
        summary=macro.summary,
        severity=sev,
        alert_badge=macro.pressure if sev != "info" else None,
        as_of=macro.as_of,
        source_label="FRED + Yahoo Macro Cache" if en else "FRED 与 Yahoo 本地宏观缓存",
        facts=facts,
        chart_type="correlation_shift",
        chart_data=_as_json_obj(
            {
                "items": [c.model_dump(mode="json") for c in macro.correlations],
                "regime": macro.regime,
                "pressure": macro.pressure,
            }
        ),
    )
    prov = ResearchProvenanceEntry(
        source_kind="macro_cache",
        label="FRED & Yahoo local macro cache" if en else "FRED 与 Yahoo 本地宏观序列缓存",
        retrieved_at=now,
    )
    return card, prov


def build_volume_profile_evidence(
    sym: str,
    vp: VolumeProfileSummary,
    cycle: CyclePositionSummary,
    *,
    lookback_days: int,
    now: datetime,
    en: bool,
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    facts: list[str] = []
    if cycle.close is not None and vp.current_price is not None:
        if abs(cycle.close - vp.current_price) / max(vp.current_price, 1e-9) < 0.002:
            facts.append(
                f"Reference spot/close: {fmt_price(vp.current_price)}"
                if en
                else f"当前参考价：{fmt_price(vp.current_price)}"
            )
        else:
            facts.append(
                f"Latest 1D close: {fmt_price(cycle.close)} · Profile spot ({vp.timeframe}): {fmt_price(vp.current_price)}"
                if en
                else f"日线末根收盘：{fmt_price(cycle.close)} · 筹码参考现价（{vp.timeframe}）：{fmt_price(vp.current_price)}"
            )
    elif vp.current_price is not None:
        facts.append(
            f"Reference spot: {fmt_price(vp.current_price)}"
            if en
            else f"当前参考价：{fmt_price(vp.current_price)}"
        )
    elif cycle.close is not None:
        facts.append(
            f"Latest 1D close: {fmt_price(cycle.close)}"
            if en
            else f"日线末根收盘：{fmt_price(cycle.close)}"
        )

    if cycle.ma200 is not None and cycle.ma200_deviation_pct is not None:
        facts.append(
            f"Cycle MA200: {fmt_price(cycle.ma200)} ({cycle.ma200_deviation_pct:+.1f}%) · 365D DD: {cycle.drawdown_from_high_pct or 0:.1f}% · 20D RV: {cycle.realized_vol_20d_pct or '-'}%"
            if en
            else f"200 日均线：{fmt_price(cycle.ma200)}（偏离 {cycle.ma200_deviation_pct:+.1f}%）· 年内回撤 {cycle.drawdown_from_high_pct or 0:.1f}% · 20 日波动率 {cycle.realized_vol_20d_pct or '-'}%"
        )
    if vp.status == "ok":
        if en:
            facts.append(
                f"POC: {fmt_price(vp.poc_price)} · 70% VA: {fmt_range(vp.val_price, vp.vah_price)}"
            )
            for b in vp.hvn_bands[:2]:
                facts.append(f"HVN: {fmt_range(b.price_low, b.price_high)} ({b.volume_share_pct}%)")
            for b in vp.lvn_bands[:2]:
                facts.append(
                    f"LVN vacuum: {fmt_range(b.price_low, b.price_high)} ({b.volume_share_pct}%)"
                )
        else:
            facts.append(
                f"核心筹码峰 POC：{fmt_price(vp.poc_price)} · 70% 价值区：{fmt_range(vp.val_price, vp.vah_price)}"
            )
            for b in vp.hvn_bands[:2]:
                facts.append(
                    f"高量筹码带 HVN：{fmt_range(b.price_low, b.price_high)}（占 {b.volume_share_pct}%）"
                )
            for b in vp.lvn_bands[:2]:
                facts.append(
                    f"低量真空带 LVN：{fmt_range(b.price_low, b.price_high)}（占 {b.volume_share_pct}%）"
                )
        summary = (
            f"Spot {fmt_price(vp.current_price)} · POC {fmt_price(vp.poc_price)} · {len(vp.lvn_bands)} LVN band(s)"
            if en
            else f"参考价 {fmt_price(vp.current_price)} · 核心筹码峰 {fmt_price(vp.poc_price)} · 识别 {len(vp.lvn_bands)} 处低量真空带"
        )
    else:
        st = fmt_status_label(vp.status, en=en)
        facts.append(
            f"Status: {st} ({vp.bars_scanned} bars)"
            if en
            else f"筹码状态：{st}（已扫 {vp.bars_scanned} 根）"
        )
        summary = f"Volume profile unavailable ({st})." if en else f"长周期筹码暂不可用（{st}）。"

    card = ResearchEvidenceCard(
        card_id="ev_volume_profile",
        kind="volume_profile",
        title=f"{sym} Long-Range Volume Profile ({lookback_days}D)"
        if en
        else f"{sym} 长周期筹码地形与真空带（{lookback_days} 天）",
        summary=summary,
        severity="warning" if vp.current_in_lvn else "info",
        alert_badge="in_lvn" if vp.current_in_lvn else None,
        as_of=vp.end_at,
        source_label=f"Local {vp.timeframe} klines" if en else f"本地 {vp.timeframe} 周期 K 线",
        facts=facts,
        chart_type="volume_profile",
        chart_data=_as_json_obj(vp.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="local_operator",
        label=(
            f"Local {sym} {vp.timeframe} volume profile ({vp.bars_scanned} bars)"
            if en
            else f"本地 {sym} {vp.timeframe} 长周期筹码统计（{vp.bars_scanned} 根）"
        ),
        retrieved_at=now,
    )
    return card, prov


def build_session_flow_evidence(
    sym: str, sf: SessionFlowSummary, *, now: datetime, en: bool
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    facts = [
        (
            f"{s.label} ({s.utc_hours}): net {fmt_signed_qty(s.net_base)}, buy share {(s.buy_ratio or 0) * 100:.1f}%"
            if en
            else f"{s.label}（{s.utc_hours}）：净主动量 {fmt_signed_qty(s.net_base)}，主动买盘占比 {(s.buy_ratio or 0) * 100:.1f}%"
        )
        for s in sf.sessions
    ]
    if sf.status != "ok":
        st = fmt_status_label(sf.status, en=en)
        facts.append(
            f"Status: {st} (taker coverage {sf.taker_coverage_pct}%)"
            if en
            else f"状态：{st}（主动量覆盖率 {sf.taker_coverage_pct}%）"
        )
    side_text = fmt_flow_side(sf.dominant_side, en=en)
    card = ResearchEvidenceCard(
        card_id="ev_session_flow",
        kind="session_flow",
        title=f"{sym} Global Session Taker Flow" if en else f"{sym} 亚/欧/美时段主动买卖拆解",
        summary=(
            f"Dominant: {sf.dominant_session or '-'} ({side_text}), coverage {sf.taker_coverage_pct}%"
            if en
            else f"主导时段：{sf.dominant_session or '-'}（{side_text}），主动量覆盖率 {sf.taker_coverage_pct}%"
        ),
        severity="info",
        as_of=sf.end_at,
        source_label=f"Local {sf.timeframe} taker volume"
        if en
        else f"本地 {sf.timeframe} 主动成交量",
        facts=facts,
        chart_type="session_flow",
        chart_data=_as_json_obj(sf.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="local_operator",
        label=(
            f"Local {sym} session taker flow ({sf.bars_scanned} bars)"
            if en
            else f"本地 {sym} 全球时段主动流拆解（{sf.bars_scanned} 根）"
        ),
        retrieved_at=now,
    )
    return card, prov


def build_analogs_evidence(
    sym: str, an: HistoricalAnalogSummary, *, now: datetime, en: bool
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    facts = [f"Rule: {an.rule_description}" if en else f"触发条件：{an.rule_description}"]
    if an.status == "ok":
        win30 = f"{an.win_rate_30d_pct}%" if an.win_rate_30d_pct is not None else "--"
        med30 = (
            f"{an.median_return_30d_pct:+.1f}%" if an.median_return_30d_pct is not None else "--"
        )
        retest30 = f"{an.retest_rate_30d_pct}%" if an.retest_rate_30d_pct is not None else "--"
        mae30 = f"{an.median_mae_30d_pct}%" if an.median_mae_30d_pct is not None else "--"
        win90 = f"{an.win_rate_90d_pct}%" if an.win_rate_90d_pct is not None else "--"
        med90 = (
            f"{an.median_return_90d_pct:+.1f}%" if an.median_return_90d_pct is not None else "--"
        )
        mfe90 = f"{an.median_mfe_90d_pct}%" if an.median_mfe_90d_pct is not None else "--"
        if en:
            facts.append(
                f"30D path: win {win30} (med {med30}) · retest {retest30} · med MAE {mae30}"
            )
            facts.append(f"90D path: win {win90} (med {med90}) · med MFE {mfe90}")
            if an.failed_sample_dates:
                facts.append(f"Failed 90D dates: {', '.join(an.failed_sample_dates)}")
            summary = f"{an.sample_count} samples ({an.history_days_covered}d) · 30D win {win30} · 90D win {win90}"
        else:
            facts.append(
                f"30 日分布：胜率 {win30}（中位收益 {med30}）· 二次回踩率 {retest30} · 中位回撤 {mae30}"
            )
            facts.append(f"90 日分布：胜率 {win90}（中位收益 {med90}）· 中位最大浮盈 {mfe90}")
            if an.failed_sample_dates:
                facts.append(f"90 日走坏反例日期：{'、'.join(an.failed_sample_dates)}")
            summary = f"命中 {an.sample_count} 次样本（覆盖 {fmt_int(an.history_days_covered)} 天）· 30 日胜率 {win30} · 90 日胜率 {win90}"
    else:
        st = fmt_status_label(an.status, en=en)
        facts.append(
            f"Status: {st} ({an.history_days_covered}d covered, {an.sample_count} samples)"
            if en
            else f"样本状态：{st}（已覆盖 {fmt_int(an.history_days_covered)} 天，命中 {an.sample_count} 次）"
        )
        summary = (
            f"{st} ({an.history_days_covered}d)"
            if en
            else f"{st}（已覆盖 {fmt_int(an.history_days_covered)} 天）"
        )
    card = ResearchEvidenceCard(
        card_id="ev_historical_analogs",
        kind="historical_analogs",
        title=f"{sym} Historical Analog Base Rate" if en else f"{sym} 历史条件样本客观基率",
        summary=summary,
        severity="warning" if an.status != "ok" else "info",
        alert_badge=an.status if an.status != "ok" else None,
        as_of=an.as_of,
        source_label="Local 1D full history" if en else "本地 1D 全历史日线",
        facts=facts,
        chart_type="none",
        chart_data=_as_json_obj(an.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="local_operator",
        label=(
            f"Local {sym} 1D analog scan ({an.history_days_covered}d)"
            if en
            else f"本地 {sym} 日线历史条件样本扫描（{fmt_int(an.history_days_covered)} 天）"
        ),
        retrieved_at=now,
    )
    return card, prov


def build_option_wall_evidence(
    opt: DeribitOptionWallSnapshot, *, now: datetime, en: bool
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    facts: list[str] = []
    if opt.status in {"ok", "cached"}:
        summary = (
            f"Call OI {fmt_int(opt.total_call_oi)} · Put OI {fmt_int(opt.total_put_oi)} · P/C {opt.put_call_ratio} · IV {opt.avg_mark_iv}%"
            if en
            else f"看涨持仓 {fmt_int(opt.total_call_oi)} · 看跌持仓 {fmt_int(opt.total_put_oi)} · 认沽/认购比 {opt.put_call_ratio} · 隐含波动率 {opt.avg_mark_iv}%"
        )
        if opt.underlying_price:
            facts.append(
                f"Deribit underlying spot: {fmt_price(opt.underlying_price)}"
                if en
                else f"Deribit 标的价格参考：{fmt_price(opt.underlying_price)}"
            )
        sep = ", " if en else "、"
        if opt.top_put_strikes:
            put_str = sep.join(
                f"{fmt_price(w.strike)} ({fmt_int(w.put_oi)})"
                if en
                else f"{fmt_price(w.strike)}（{fmt_int(w.put_oi)}）"
                for w in opt.top_put_strikes[:3]
            )
            facts.append(f"Top Put Walls: {put_str}" if en else f"下方看跌持仓墙：{put_str}")
        if opt.top_call_strikes:
            call_str = sep.join(
                f"{fmt_price(w.strike)} ({fmt_int(w.call_oi)})"
                if en
                else f"{fmt_price(w.strike)}（{fmt_int(w.call_oi)}）"
                for w in opt.top_call_strikes[:3]
            )
            facts.append(f"Top Call Walls: {call_str}" if en else f"上方看涨持仓墙：{call_str}")
        if opt.major_expiries:
            exp_str = sep.join(
                f"{e.expiry_date} ({fmt_int(e.total_oi)})"
                if en
                else f"{e.expiry_date}（{fmt_int(e.total_oi)}）"
                for e in opt.major_expiries[:3]
            )
            facts.append(f"Major Expiries: {exp_str}" if en else f"核心到期交割：{exp_str}")
    else:
        st = fmt_status_label(opt.status, en=en)
        summary = st
        facts.append(f"Deribit status: {st}" if en else f"Deribit 期权状态：{st}")
    card = ResearchEvidenceCard(
        card_id="ev_option_wall",
        kind="option_wall",
        title=f"{opt.currency} Deribit Option Walls"
        if en
        else f"{opt.currency} Deribit 期权持仓墙",
        summary=summary,
        severity="warning" if opt.status == "region_restricted" else "info",
        alert_badge=opt.status if opt.status not in {"ok", "cached"} else None,
        as_of=opt.captured_at,
        source_label="Deribit Public REST" if en else "Deribit 公开期权接口",
        facts=facts,
        chart_type="option_wall",
        chart_data=_as_json_obj(opt.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="deribit",
        label=(
            f"Deribit {opt.currency} options summary ({fmt_status_label(opt.status, en=True)})"
            if en
            else f"Deribit {opt.currency} 期权持仓汇总（{fmt_status_label(opt.status, en=False)}）"
        ),
        retrieved_at=now,
    )
    return card, prov


def build_market_breadth_evidence(
    br: MarketBreadthSummary, *, now: datetime, en: bool
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    facts: list[str] = []
    if br.status == "ok":
        facts.append(
            f"Top {br.universe_size} advancing {br.advancing_pct}% · median 24h {br.median_change_24h_pct:+.2f}% · BTC vol share {br.btc_volume_share_pct}%"
            if en
            else f"前 {br.universe_size} 液态合约上涨占比 {br.advancing_pct}% · 24 小时中位涨跌 {br.median_change_24h_pct:+.2f}% · BTC 成交占比 {br.btc_volume_share_pct}%"
        )
        for cand in br.candidates[:6]:
            tag_text = fmt_breadth_tag(cand.tag, en=en)
            wl_text = (
                ("watchlist" if cand.in_watchlist else "outside watchlist")
                if en
                else ("自选" if cand.in_watchlist else "自选外")
            )
            facts.append(
                f"{cand.symbol} ({tag_text}, {wl_text}): 24h {cand.change_24h_pct:+.1f}%, 7D RS {cand.rs_7d_vs_btc_pct}, RVOL {cand.rvol_20d}"
                if en
                else f"{cand.symbol}（{tag_text} · {wl_text}）：24 小时 {cand.change_24h_pct:+.1f}%，7 日相对强弱 {cand.rs_7d_vs_btc_pct}，量比 {cand.rvol_20d}"
            )
        summary = br.regime_note or fmt_status_label(br.status, en=en)
    else:
        st = fmt_status_label(br.status, en=en)
        summary = st
        facts.append(
            f"Market breadth unavailable: {st}"
            if en
            else f"全市场广度暂不可用：{st}（切换非受限出口后可即时扫描）"
        )
    card = ResearchEvidenceCard(
        card_id="ev_market_breadth",
        kind="market_breadth",
        title="Market-Wide Breadth & Rotation Funnel" if en else "全市场广度与三级选美漏斗",
        summary=summary,
        severity="warning" if br.status != "ok" else "info",
        alert_badge=br.status if br.status != "ok" else None,
        as_of=br.captured_at,
        source_label="Binance Ephemeral Funnel (0 disk writes)"
        if en
        else "全市场内存广度扫描（零落盘）",
        facts=facts,
        chart_type="breadth_rank",
        chart_data=_as_json_obj(br.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="local_operator",
        label=(
            f"Ephemeral top-{br.universe_size} market breadth funnel ({fmt_status_label(br.status, en=True)})"
            if en
            else f"全市场液态合约广度扫描（{fmt_status_label(br.status, en=False)}）"
        ),
        retrieved_at=now,
    )
    return card, prov


def build_report_review_evidence(
    rev: ReportOutcomeAggregate, *, now: datetime, en: bool
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    ov = rev.overall
    decision_labels_zh = {
        "adopted": "已采纳",
        "adjusted": "调整执行",
        "skipped": "已跳过",
        "unmarked": "未记录",
    }
    if en:
        facts = [
            f"Reports={rev.total_reports}, evaluated={ov.evaluated}, triggered={ov.triggered}, wins={ov.wins}, losses={ov.losses}, missed={ov.missed}",
            f"Win rate {ov.win_rate_pct}% · avg R {ov.avg_realized_r} · avg MFE {ov.avg_mfe_r}R · avg MAE {ov.avg_mae_r}R",
        ]
        for grp in rev.by_user_decision:
            facts.append(
                f"Decision ({grp.bucket}): n={grp.total}, triggered={grp.triggered}, win {grp.win_rate_pct}%, avg R {grp.avg_realized_r}"
            )
    else:
        facts = [
            f"历史报告 {rev.total_reports} 份（已核验 {ov.evaluated} · 已触发 {ov.triggered} · 止盈 {ov.wins} · 止损 {ov.losses} · 踏空 {ov.missed}）",
            f"综合胜率 {ov.win_rate_pct}% · 平均盈亏比 {ov.avg_realized_r}R · 平均浮盈 {ov.avg_mfe_r}R · 平均回撤 {ov.avg_mae_r}R",
        ]
        for grp in rev.by_user_decision:
            bucket_label = decision_labels_zh.get(grp.bucket, grp.bucket)
            facts.append(
                f"主观决定（{bucket_label}）：{grp.total} 份，触发 {grp.triggered}，胜率 {grp.win_rate_pct}%，均 R {grp.avg_realized_r}"
            )
    card = ResearchEvidenceCard(
        card_id="ev_report_review",
        kind="report_review",
        title="Personal Report Outcome & Decision Audit" if en else "历史报告核验与主观决定审计",
        summary=facts[1],
        severity="warning" if (ov.avg_realized_r is not None and ov.avg_realized_r < 0) else "info",
        as_of=rev.as_of,
        source_label="Local Report Outcome Service" if en else "本机报告事后核验服务",
        facts=facts,
        chart_type="review_comparison",
        chart_data=_as_json_obj(rev.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="local_operator",
        label=(
            f"Local outcome aggregate ({rev.total_reports} reports)"
            if en
            else f"本机历史报告核验聚合（{rev.total_reports} 份）"
        ),
        retrieved_at=now,
    )
    return card, prov


def build_report_diff_evidence(diff: ReportToNowDiff, *, en: bool) -> ResearchEvidenceCard:
    raw_outcome = diff.outcome_status or "not_applicable"
    outcome_text = fmt_outcome_status(raw_outcome, en=en)
    raw_dir = diff.report_direction or "neutral"
    direction_zh = {"long": "偏多", "short": "偏空", "neutral": "中性"}.get(raw_dir, raw_dir)
    if en:
        facts = [
            f"Report {diff.symbol} {diff.timeframe} ({diff.report_direction}) @ {diff.report_price} -> now {diff.current_price} ({diff.price_change_pct}%)",
            f"Outcome: {outcome_text} · bars {diff.closed_bars_elapsed} · realized R {diff.realized_r} · MFE {diff.mfe_r} · MAE {diff.mae_r}",
        ]
        if diff.intrabar_breached_structures:
            facts.append("Breached: " + "; ".join(diff.intrabar_breached_structures[:3]))
        if diff.derivatives_changes:
            facts.append("Derivatives shift: " + "; ".join(diff.derivatives_changes))
    else:
        facts = [
            f"参考报告 {diff.symbol} {diff.timeframe}（{direction_zh}）：成稿价 {diff.report_price} → 现价 {diff.current_price}（{diff.price_change_pct}%）",
            f"核验状态：{outcome_text} · 已过 {diff.closed_bars_elapsed} 根 · 实际 R {diff.realized_r} · 浮盈 {diff.mfe_r} · 回撤 {diff.mae_r}",
        ]
        if diff.intrabar_breached_structures:
            facts.append("结构刺破：" + "；".join(diff.intrabar_breached_structures[:3]))
        if diff.derivatives_changes:
            facts.append("衍生品变化：" + "；".join(diff.derivatives_changes))
    return ResearchEvidenceCard(
        card_id="ev_report_diff",
        kind="report_diff",
        title="Post-Mortem Report-to-Now Diff" if en else "错账复盘：报告成稿至今盘面差分",
        summary=facts[1],
        severity="alert" if diff.outcome_status == "invalidated" else "info",
        alert_badge=outcome_text,
        as_of=diff.as_of,
        source_label="Local Report + Outcome Diff" if en else "本机报告与实盘差分",
        facts=facts,
        chart_type="none",
        chart_data=_as_json_obj(diff.model_dump(mode="json")),
    )
