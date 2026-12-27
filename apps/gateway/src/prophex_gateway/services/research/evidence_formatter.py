"""战略研究物证卡与溯源台账的双语装配与量级自适应千分位格式化（零英文/代码枚举泄漏）。"""

from __future__ import annotations

import math
from datetime import datetime
from typing import cast

from prophex_gateway.contracts.generated import EvidenceAlertSeverity
from prophex_gateway.json_types import JSONObject
from prophex_gateway.localization import is_english_output, localize
from prophex_gateway.models.research import (
    CyclePositionSummary,
    DeribitOptionWallSnapshot,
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


def _days_text(value: int, language: str) -> str:
    return str(value) if is_english_output(language) else fmt_int(value)


def fmt_flow_side(side: str, *, language: str = "zh-CN") -> str:
    return localize(f"research.evidence.flow_side.{side}", language, fallback=side)


def fmt_status_label(status: str, *, language: str = "zh-CN") -> str:
    return localize(f"research.evidence.status.{status}", language, fallback=status)


def fmt_breadth_tag(tag: str, *, language: str = "zh-CN") -> str:
    return localize(f"research.evidence.breadth_tag.{tag}", language, fallback=tag)


def fmt_outcome_status(status: str, *, language: str = "zh-CN") -> str:
    fallback = status.replace("_", " ") if is_english_output(language) else status
    return localize(f"research.evidence.outcome.{status}", language, fallback=fallback)


def build_macro_evidence(
    macro: MacroRegimeSnapshot, *, now: datetime, language: str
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
        percentile = (
            localize(
                "research.evidence.macro.percentile",
                language,
                value=m.percentile_252d,
            )
            if m.percentile_252d is not None
            else None
        )
        date = (
            localize("research.evidence.macro.date", language, date=m.latest_date)
            if m.latest_date
            else None
        )
        if percentile and date:
            suffix = localize(
                "research.evidence.macro.suffix_both",
                language,
                percentile=percentile,
                date=date,
            )
        elif percentile:
            suffix = localize(
                "research.evidence.macro.suffix_percentile",
                language,
                percentile=percentile,
            )
        elif date:
            suffix = localize(
                "research.evidence.macro.suffix_date",
                language,
                date=date,
            )
        else:
            suffix = ""
        facts.append(
            localize(
                "research.evidence.macro.metric",
                language,
                label=m.label,
                value=m.value,
                unit=unit_part,
                suffix=suffix,
            )
        )
    for c in macro.correlations[:5]:
        if c.corr_recent_20d is None:
            continue
        facts.append(
            localize(
                "research.evidence.macro.correlation",
                language,
                label=c.label,
                corr20=c.corr_recent_20d,
                corr120=c.corr_baseline_120d or 0,
                drawdown=c.drawdown_from_high_pct or 0,
            )
        )
    if macro.data_gaps:
        facts.append(
            localize("research.evidence.macro.uncached", language, count=len(macro.data_gaps))
        )
    card = ResearchEvidenceCard(
        card_id="ev_macro_regime",
        kind="macro_regime",
        title=localize("research.evidence.macro.title", language),
        summary=macro.summary,
        severity=sev,
        alert_badge=macro.pressure if sev != "info" else None,
        as_of=macro.as_of,
        source_label=localize("research.evidence.macro.source_label", language),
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
        label=localize("research.evidence.macro.prov_label", language),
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
    language: str,
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    facts: list[str] = []
    if cycle.close is not None and vp.current_price is not None:
        if abs(cycle.close - vp.current_price) / max(vp.current_price, 1e-9) < 0.002:
            facts.append(
                localize(
                    "research.evidence.vp.ref_close_same",
                    language,
                    price=fmt_price(vp.current_price),
                )
            )
        else:
            facts.append(
                localize(
                    "research.evidence.vp.close_and_spot",
                    language,
                    close=fmt_price(cycle.close),
                    timeframe=vp.timeframe,
                    spot=fmt_price(vp.current_price),
                )
            )
    elif vp.current_price is not None:
        facts.append(
            localize(
                "research.evidence.vp.ref_spot",
                language,
                price=fmt_price(vp.current_price),
            )
        )
    elif cycle.close is not None:
        facts.append(
            localize(
                "research.evidence.vp.latest_close",
                language,
                price=fmt_price(cycle.close),
            )
        )

    if cycle.ma200 is not None and cycle.ma200_deviation_pct is not None:
        facts.append(
            localize(
                "research.evidence.vp.cycle_ma200",
                language,
                ma200=fmt_price(cycle.ma200),
                dev=cycle.ma200_deviation_pct,
                drawdown=cycle.drawdown_from_high_pct or 0,
                rv=cycle.realized_vol_20d_pct or "-",
            )
        )
    if vp.status == "ok":
        facts.append(
            localize(
                "research.evidence.vp.poc_va",
                language,
                poc=fmt_price(vp.poc_price),
                va=fmt_range(vp.val_price, vp.vah_price),
            )
        )
        for b in vp.hvn_bands[:2]:
            facts.append(
                localize(
                    "research.evidence.vp.hvn",
                    language,
                    range=fmt_range(b.price_low, b.price_high),
                    share=b.volume_share_pct,
                )
            )
        for b in vp.lvn_bands[:2]:
            facts.append(
                localize(
                    "research.evidence.vp.lvn",
                    language,
                    range=fmt_range(b.price_low, b.price_high),
                    share=b.volume_share_pct,
                )
            )
        summary = localize(
            "research.evidence.vp.summary",
            language,
            price=fmt_price(vp.current_price),
            poc=fmt_price(vp.poc_price),
            count=len(vp.lvn_bands),
        )
    else:
        st = fmt_status_label(vp.status, language=language)
        facts.append(
            localize(
                "research.evidence.vp.status",
                language,
                status=st,
                bars=vp.bars_scanned,
            )
        )
        summary = localize("research.evidence.vp.unavailable", language, status=st)

    card = ResearchEvidenceCard(
        card_id="ev_volume_profile",
        kind="volume_profile",
        title=localize(
            "research.evidence.vp.title",
            language,
            sym=sym,
            days=lookback_days,
        ),
        summary=summary,
        severity="warning" if vp.current_in_lvn else "info",
        alert_badge="in_lvn" if vp.current_in_lvn else None,
        as_of=vp.end_at,
        source_label=localize(
            "research.evidence.vp.source_label", language, timeframe=vp.timeframe
        ),
        facts=facts,
        chart_type="volume_profile",
        chart_data=_as_json_obj(vp.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="local_operator",
        label=localize(
            "research.evidence.vp.prov_label",
            language,
            sym=sym,
            timeframe=vp.timeframe,
            bars=vp.bars_scanned,
        ),
        retrieved_at=now,
    )
    return card, prov


def build_session_flow_evidence(
    sym: str, sf: SessionFlowSummary, *, now: datetime, language: str
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    facts = [
        localize(
            "research.evidence.sf.fact",
            language,
            label=s.label,
            hours=s.utc_hours,
            net=fmt_signed_qty(s.net_base),
            buy_pct=f"{(s.buy_ratio or 0) * 100:.1f}",
        )
        for s in sf.sessions
    ]
    if sf.status != "ok":
        st = fmt_status_label(sf.status, language=language)
        facts.append(
            localize(
                "research.evidence.sf.status",
                language,
                status=st,
                coverage=sf.taker_coverage_pct,
            )
        )
    side_text = fmt_flow_side(sf.dominant_side, language=language)
    card = ResearchEvidenceCard(
        card_id="ev_session_flow",
        kind="session_flow",
        title=localize("research.evidence.sf.title", language, sym=sym),
        summary=localize(
            "research.evidence.sf.summary",
            language,
            session=sf.dominant_session or "-",
            side=side_text,
            coverage=sf.taker_coverage_pct,
        ),
        severity="info",
        as_of=sf.end_at,
        source_label=localize(
            "research.evidence.sf.source_label", language, timeframe=sf.timeframe
        ),
        facts=facts,
        chart_type="session_flow",
        chart_data=_as_json_obj(sf.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="local_operator",
        label=localize(
            "research.evidence.sf.prov_label",
            language,
            sym=sym,
            bars=sf.bars_scanned,
        ),
        retrieved_at=now,
    )
    return card, prov


def build_analogs_evidence(
    sym: str, an: HistoricalAnalogSummary, *, now: datetime, language: str
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    facts = [localize("research.evidence.an.rule", language, rule=an.rule_description)]
    days_text = _days_text(an.history_days_covered, language)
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
        facts.append(
            localize(
                "research.evidence.an.path30",
                language,
                win=win30,
                med=med30,
                retest=retest30,
                mae=mae30,
            )
        )
        facts.append(
            localize(
                "research.evidence.an.path90",
                language,
                win=win90,
                med=med90,
                mfe=mfe90,
            )
        )
        if an.failed_sample_dates:
            facts.append(
                localize(
                    "research.evidence.an.failed_dates",
                    language,
                    dates=localize("format.list_separator", language).join(an.failed_sample_dates),
                )
            )
        summary = localize(
            "research.evidence.an.summary_ok",
            language,
            count=an.sample_count,
            days=days_text,
            win30=win30,
            win90=win90,
        )
    else:
        st = fmt_status_label(an.status, language=language)
        facts.append(
            localize(
                "research.evidence.an.status_fact",
                language,
                status=st,
                days=days_text,
                count=an.sample_count,
            )
        )
        summary = localize(
            "research.evidence.an.status_summary",
            language,
            status=st,
            days=days_text,
        )
    card = ResearchEvidenceCard(
        card_id="ev_historical_analogs",
        kind="historical_analogs",
        title=localize("research.evidence.an.title", language, sym=sym),
        summary=summary,
        severity="warning" if an.status != "ok" else "info",
        alert_badge=an.status if an.status != "ok" else None,
        as_of=an.as_of,
        source_label=localize("research.evidence.an.source_label", language),
        facts=facts,
        chart_type="none",
        chart_data=_as_json_obj(an.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="local_operator",
        label=localize(
            "research.evidence.an.prov_label",
            language,
            sym=sym,
            days=days_text,
        ),
        retrieved_at=now,
    )
    return card, prov


def build_option_wall_evidence(
    opt: DeribitOptionWallSnapshot, *, now: datetime, language: str
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    facts: list[str] = []
    if opt.status in {"ok", "cached"}:
        summary = localize(
            "research.evidence.opt.summary_ok",
            language,
            call=fmt_int(opt.total_call_oi),
            put=fmt_int(opt.total_put_oi),
            ratio=opt.put_call_ratio,
            iv=opt.avg_mark_iv,
        )
        if opt.underlying_price:
            facts.append(
                localize(
                    "research.evidence.opt.underlying",
                    language,
                    price=fmt_price(opt.underlying_price),
                )
            )
        sep = localize("format.list_separator", language)
        if opt.top_put_strikes:
            put_str = sep.join(
                localize(
                    "research.evidence.opt.wall_item",
                    language,
                    strike=fmt_price(w.strike),
                    oi=fmt_int(w.put_oi),
                )
                for w in opt.top_put_strikes[:3]
            )
            facts.append(localize("research.evidence.opt.put_walls", language, items=put_str))
        if opt.top_call_strikes:
            call_str = sep.join(
                localize(
                    "research.evidence.opt.wall_item",
                    language,
                    strike=fmt_price(w.strike),
                    oi=fmt_int(w.call_oi),
                )
                for w in opt.top_call_strikes[:3]
            )
            facts.append(localize("research.evidence.opt.call_walls", language, items=call_str))
        if opt.major_expiries:
            exp_str = sep.join(
                localize(
                    "research.evidence.opt.wall_item",
                    language,
                    strike=e.expiry_date,
                    oi=fmt_int(e.total_oi),
                )
                for e in opt.major_expiries[:3]
            )
            facts.append(localize("research.evidence.opt.expiries", language, items=exp_str))
    else:
        st = fmt_status_label(opt.status, language=language)
        summary = st
        facts.append(localize("research.evidence.opt.status", language, status=st))
    card = ResearchEvidenceCard(
        card_id="ev_option_wall",
        kind="option_wall",
        title=localize("research.evidence.opt.title", language, currency=opt.currency),
        summary=summary,
        severity="warning" if opt.status == "region_restricted" else "info",
        alert_badge=opt.status if opt.status not in {"ok", "cached"} else None,
        as_of=opt.captured_at,
        source_label=localize("research.evidence.opt.source_label", language),
        facts=facts,
        chart_type="option_wall",
        chart_data=_as_json_obj(opt.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="deribit",
        label=localize(
            "research.evidence.opt.prov_label",
            language,
            currency=opt.currency,
            status=fmt_status_label(opt.status, language=language),
        ),
        retrieved_at=now,
    )
    return card, prov


def build_market_breadth_evidence(
    br: MarketBreadthSummary, *, now: datetime, language: str
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    facts: list[str] = []
    if br.status == "ok":
        facts.append(
            localize(
                "research.evidence.br.fact",
                language,
                size=br.universe_size,
                advancing=br.advancing_pct,
                median=br.median_change_24h_pct,
                btc_share=br.btc_volume_share_pct,
            )
        )
        for cand in br.candidates[:6]:
            tag_text = fmt_breadth_tag(cand.tag, language=language)
            wl_text = localize(
                "research.evidence.br.wl.in"
                if cand.in_watchlist
                else "research.evidence.br.wl.out",
                language,
            )
            facts.append(
                localize(
                    "research.evidence.br.candidate",
                    language,
                    symbol=cand.symbol,
                    tag=tag_text,
                    wl=wl_text,
                    change=cand.change_24h_pct,
                    rs7=cand.rs_7d_vs_btc_pct,
                    rvol=cand.rvol_20d,
                )
            )
        summary = br.regime_note or fmt_status_label(br.status, language=language)
    else:
        st = fmt_status_label(br.status, language=language)
        summary = st
        facts.append(localize("research.evidence.br.unavailable", language, status=st))
    card = ResearchEvidenceCard(
        card_id="ev_market_breadth",
        kind="market_breadth",
        title=localize("research.evidence.br.title", language),
        summary=summary,
        severity="warning" if br.status != "ok" else "info",
        alert_badge=br.status if br.status != "ok" else None,
        as_of=br.captured_at,
        source_label=localize("research.evidence.br.source_label", language),
        facts=facts,
        chart_type="breadth_rank",
        chart_data=_as_json_obj(br.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="local_operator",
        label=localize(
            "research.evidence.br.prov_label",
            language,
            status=fmt_status_label(br.status, language=language),
            prefix=f"top-{br.universe_size} " if is_english_output(language) else "",
        ),
        retrieved_at=now,
    )
    return card, prov


def build_report_review_evidence(
    rev: ReportOutcomeAggregate, *, now: datetime, language: str
) -> tuple[ResearchEvidenceCard, ResearchProvenanceEntry]:
    ov = rev.overall
    facts = [
        localize(
            "research.evidence.review.fact_overall",
            language,
            total=rev.total_reports,
            evaluated=ov.evaluated,
            triggered=ov.triggered,
            wins=ov.wins,
            losses=ov.losses,
            missed=ov.missed,
        ),
        localize(
            "research.evidence.review.fact_stats",
            language,
            win_rate=ov.win_rate_pct,
            avg_r=ov.avg_realized_r,
            avg_mfe=ov.avg_mfe_r,
            avg_mae=ov.avg_mae_r,
        ),
    ]
    for grp in rev.by_user_decision:
        bucket_label = localize(
            f"research.evidence.review.decision.{grp.bucket}",
            language,
            fallback=grp.bucket,
        )
        facts.append(
            localize(
                "research.evidence.review.fact_decision",
                language,
                bucket=bucket_label,
                total=grp.total,
                triggered=grp.triggered,
                win_rate=grp.win_rate_pct,
                avg_r=grp.avg_realized_r,
            )
        )
    card = ResearchEvidenceCard(
        card_id="ev_report_review",
        kind="report_review",
        title=localize("research.evidence.review.title", language),
        summary=facts[1],
        severity="warning" if (ov.avg_realized_r is not None and ov.avg_realized_r < 0) else "info",
        as_of=rev.as_of,
        source_label=localize("research.evidence.review.source_label", language),
        facts=facts,
        chart_type="review_comparison",
        chart_data=_as_json_obj(rev.model_dump(mode="json")),
    )
    prov = ResearchProvenanceEntry(
        source_kind="local_operator",
        label=localize("research.evidence.review.prov_label", language, total=rev.total_reports),
        retrieved_at=now,
    )
    return card, prov


def build_report_diff_evidence(diff: ReportToNowDiff, *, language: str) -> ResearchEvidenceCard:
    raw_outcome = diff.outcome_status or "not_applicable"
    outcome_text = fmt_outcome_status(raw_outcome, language=language)
    raw_dir = diff.report_direction or "neutral"
    direction_text = localize(
        f"research.evidence.diff.direction.{raw_dir}", language, fallback=raw_dir
    )
    facts = [
        localize(
            "research.evidence.diff.fact_main",
            language,
            symbol=diff.symbol,
            timeframe=diff.timeframe,
            direction=direction_text,
            report_price=diff.report_price,
            current_price=diff.current_price,
            change=diff.price_change_pct,
        ),
        localize(
            "research.evidence.diff.fact_outcome",
            language,
            outcome=outcome_text,
            bars=diff.closed_bars_elapsed,
            realized=diff.realized_r,
            mfe=diff.mfe_r,
            mae=diff.mae_r,
        ),
    ]
    separator = localize("format.sentence_separator", language)
    if diff.intrabar_breached_structures:
        facts.append(
            localize(
                "research.evidence.diff.breached",
                language,
                items=separator.join(diff.intrabar_breached_structures[:3]),
            )
        )
    if diff.derivatives_changes:
        facts.append(
            localize(
                "research.evidence.diff.derivatives",
                language,
                items=separator.join(diff.derivatives_changes),
            )
        )
    return ResearchEvidenceCard(
        card_id="ev_report_diff",
        kind="report_diff",
        title=localize("research.evidence.diff.title", language),
        summary=facts[1],
        severity="alert" if diff.outcome_status == "invalidated" else "info",
        alert_badge=outcome_text,
        as_of=diff.as_of,
        source_label=localize("research.evidence.diff.source_label", language),
        facts=facts,
        chart_type="none",
        chart_data=_as_json_obj(diff.model_dump(mode="json")),
    )
