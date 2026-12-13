"""0-Token 确定性研究态势舱聚合与四透镜物证卡打包器。"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from datetime import UTC, datetime

from prophex_gateway.models.research import (
    AnalogPresetId,
    CyclePositionSummary,
    HistoricalAnalogSummary,
    MacroRegimeSnapshot,
    MarketBreadthSummary,
    ResearchCockpitResponse,
    ResearchEvidenceCard,
    ResearchLensId,
    ResearchProvenanceEntry,
    ResearchSuggestedTopic,
    SessionFlowSummary,
    VolumeProfileSummary,
)
from prophex_gateway.services.research.evidence_formatter import (
    build_analogs_evidence,
    build_macro_evidence,
    build_market_breadth_evidence,
    build_option_wall_evidence,
    build_report_diff_evidence,
    build_report_review_evidence,
    build_session_flow_evidence,
    build_volume_profile_evidence,
    fmt_price,
)
from prophex_gateway.services.research.strategic_anchor_service import StrategicAnchorService
from prophex_gateway.services.research_facts.research_facts_service import ResearchFactsService


def _build_suggested_topics(
    *,
    symbol: str,
    macro: MacroRegimeSnapshot,
    cycle: CyclePositionSummary,
    vp: VolumeProfileSummary,
    sf: SessionFlowSummary,
    analogs: HistoricalAnalogSummary,
    breadth: MarketBreadthSummary,
    language: str,
) -> list[ResearchSuggestedTopic]:
    """0-Token 规则：从当前真实盘面异动提炼 1–3 条可直接点击运行的战略课题。"""
    en = language == "en-US"
    topics: list[ResearchSuggestedTopic] = []

    if macro.pressure == "credit_stress" or macro.regime == "cross_asset_drain":
        topics.append(
            ResearchSuggestedTopic(
                topic_id="topic_macro_drain",
                pillar="macro",
                title=(
                    "Macro liquidity & credit pressure alert"
                    if en
                    else "宏观流动性与信用风压触发预警"
                ),
                rationale=(
                    macro.summary or f"Regime {macro.regime}, pressure {macro.pressure}."
                    if en
                    else (macro.summary or "宏观风压进入警戒区间。")
                ),
                lens="panoramic_macro",
                prompt=(
                    "Assess whether macro credit/liquidity pressure implies defensive positioning or a capitulation base."
                    if en
                    else "结合美联储净流动性、实际利率、高收益信用利差与 BTC 大周期筹码，评估当下是系统性防御期还是恐慌出清窗口。"
                ),
            )
        )

    if vp.status == "ok" and vp.poc_price and vp.current_price:
        poc_gap_pct = (vp.current_price - vp.poc_price) / vp.poc_price * 100.0
        if vp.current_in_lvn or poc_gap_pct <= -10.0:
            gap_dir_zh = "低于" if poc_gap_pct < 0 else "高于"
            gap_dir_en = "below" if poc_gap_pct < 0 else "above"
            extra_zh = (
                " · 处于 LVN 真空带"
                if vp.current_in_lvn
                else " · 近 30 日偏卖压"
                if sf.status == "ok" and sf.dominant_side == "sell"
                else ""
            )
            extra_en = (
                " · inside LVN vacuum"
                if vp.current_in_lvn
                else " · net 30D sell flow"
                if sf.status == "ok" and sf.dominant_side == "sell"
                else ""
            )
            topics.append(
                ResearchSuggestedTopic(
                    topic_id="topic_vp_vacuum",
                    pillar="structure",
                    title=(
                        f"{symbol} trades {abs(poc_gap_pct):.1f}% {gap_dir_en} long-range POC{extra_en}"
                        if en
                        else f"{symbol} 现价{gap_dir_zh}长周期 POC {abs(poc_gap_pct):.1f}%{extra_zh}"
                    ),
                    rationale=(
                        f"POC {fmt_price(vp.poc_price)} · spot {fmt_price(vp.current_price)}"
                        if en
                        else f"核心筹码峰 {fmt_price(vp.poc_price)} · 现价 {fmt_price(vp.current_price)}"
                    ),
                    lens="structure_base_rate",
                    prompt=(
                        f"Analyze {symbol} long-range volume profile deviation ({poc_gap_pct:+.1f}% vs POC), session flow, and cycle base rate to judge continuation vs bottoming."
                        if en
                        else f"深度拆解 {symbol} 现价偏离长周期 POC（{poc_gap_pct:+.1f}%）、LVN 真空带与亚欧美时段主动流，判断当前属于中继承压还是底部换手。"
                    ),
                )
            )

    if (
        analogs.status == "ok"
        and analogs.retest_rate_30d_pct is not None
        and analogs.retest_rate_30d_pct >= 65.0
    ):
        topics.append(
            ResearchSuggestedTopic(
                topic_id="topic_analog_retest",
                pillar="analogs",
                title=(
                    f"Historical analogs show {analogs.retest_rate_30d_pct:.0f}% 30D retest rate"
                    if en
                    else f"同类历史样本 30D 二次回踩率达 {analogs.retest_rate_30d_pct:.0f}%"
                ),
                rationale=(
                    f"{analogs.sample_count} samples · 90D win {analogs.win_rate_90d_pct}%"
                    if en
                    else f"{analogs.sample_count} 次样本 · 90D 胜率 {analogs.win_rate_90d_pct}%"
                ),
                lens="panoramic_macro",
                prompt=(
                    f"Evaluate {symbol} historical analog base rate ({analogs.sample_count} samples, {analogs.retest_rate_30d_pct:.0f}% 30D retest) alongside macro liquidity and options walls."
                    if en
                    else f"结合 {symbol} 历史同类样本（{analogs.sample_count} 次，30 日二探率 {analogs.retest_rate_30d_pct:.0f}%）、长周期筹码与宏观水龙头，制定大周期分批与耐心等待节奏。"
                ),
            )
        )

    if breadth.status == "ok" and breadth.universe_size > 0 and len(topics) < 3:
        topics.append(
            ResearchSuggestedTopic(
                topic_id="topic_rotation",
                pillar="breadth",
                title=(
                    f"Market breadth {breadth.advancing_pct}% advancing"
                    if en
                    else f"全市场上涨占比 {breadth.advancing_pct}%"
                ),
                rationale=breadth.regime_note
                or (
                    f"{breadth.universe_size} liquid perps scanned"
                    if en
                    else f"已扫描 {breadth.universe_size} 个高流动性合约"
                ),
                lens="market_rotation",
                prompt=(
                    "Evaluate cross-market breadth, BTC volume share, and resilient divergence leaders."
                    if en
                    else "评估当前全市场资金广度、BTC 成交占比与逆势抗跌龙头，判断资金是否已具备外溢轮动条件。"
                ),
            )
        )

    if (
        not topics
        and cycle.ma200_deviation_pct is not None
        and abs(cycle.ma200_deviation_pct) >= 15.0
    ):
        topics.append(
            ResearchSuggestedTopic(
                topic_id="topic_cycle_ma200",
                pillar="structure",
                title=(
                    f"{symbol} deviates {cycle.ma200_deviation_pct:+.1f}% from MA200"
                    if en
                    else f"{symbol} 相对 MA200 偏离 {cycle.ma200_deviation_pct:+.1f}%"
                ),
                rationale=(
                    f"Close {fmt_price(cycle.close)} · MA200 {fmt_price(cycle.ma200)}"
                    if en
                    else f"日线收盘 {fmt_price(cycle.close)} · MA200 {fmt_price(cycle.ma200)}"
                ),
                lens="panoramic_macro",
                prompt=(
                    f"Assess {symbol} macro cycle position ({cycle.ma200_deviation_pct:+.1f}% vs MA200) across liquidity, volume profile, and options."
                    if en
                    else f"结合 {symbol} 相对 MA200 偏离（{cycle.ma200_deviation_pct:+.1f}%）、宏观水龙头与长周期筹码，校准未来 2–8 周的战略总基调。"
                ),
            )
        )

    return topics[:3]


class ResearchCockpitService:
    """纯确定性聚合 0-Token 态势舱与各研究透镜所需的标准化物证卡。"""

    def __init__(
        self,
        facts: ResearchFactsService,
        anchors: StrategicAnchorService,
        *,
        now_fn: Callable[[], datetime] | None = None,
    ) -> None:
        self._facts = facts
        self._anchors = anchors
        self._now_fn = now_fn or (lambda: datetime.now(UTC))

    def build_cockpit(
        self,
        *,
        symbol: str = "BTCUSDT",
        analog_preset: AnalogPresetId = "extreme_oversold_volume",
        lookback_days: int = 180,
        language: str = "zh-CN",
    ) -> ResearchCockpitResponse:
        sym = symbol.upper()
        now = self._now_fn().astimezone(UTC)
        macro = self._facts.macro_regime(language=language)
        cycle = self._facts.cycle_position(sym)
        vp = self._facts.volume_profile(sym, lookback_days=lookback_days)
        sf = self._facts.session_flow(sym, lookback_days=30, language=language)
        analogs = self._facts.historical_analogs(sym, preset=analog_preset, language=language)
        opt = self._facts.option_wall(sym)
        breadth = self._facts.cached_market_breadth(language=language)
        active_anchor, tripped = self._anchors.get_effective_anchor(
            sym, macro=macro, language=language
        )
        suggested_topics = _build_suggested_topics(
            symbol=sym,
            macro=macro,
            cycle=cycle,
            vp=vp,
            sf=sf,
            analogs=analogs,
            breadth=breadth,
            language=language,
        )

        en = language == "en-US"
        tripped_notice: str | None = None
        if tripped is not None:
            reason_detail = tripped.guardrail_reason or (
                "Mechanical guardrail triggered." if en else "已触及机械失效红线。"
            )
            tripped_notice = (
                f'Active strategic anchor "{tripped.title}" was auto-disabled: {reason_detail}'
                if en
                else f"此前生效的战略基线「{tripped.title}」已自动停用：{reason_detail}"
            )

        return ResearchCockpitResponse(
            as_of=now,
            symbol=sym,
            macro=macro,
            cycle_position=cycle,
            volume_profile=vp,
            session_flow=sf,
            historical_analogs=analogs,
            option_wall=opt,
            market_breadth=breadth,
            report_review=None,
            active_anchor=active_anchor,
            tripped_anchor_notice=tripped_notice,
            suggested_topics=suggested_topics,
        )

    def collect_lens_evidence(
        self,
        *,
        lens: ResearchLensId,
        symbol: str,
        reference_report_id: str | None = None,
        analog_preset: AnalogPresetId = "extreme_oversold_volume",
        lookback_days: int = 180,
        extra_operators: list[str] | None = None,
        allow_live_breadth: bool = True,
        language: str = "zh-CN",
    ) -> tuple[list[ResearchEvidenceCard], list[ResearchProvenanceEntry]]:
        """按研究透镜确定性打包全套双语物证卡与来源台账（供模型综合与前端 SVG 渲染）。"""
        sym = symbol.upper()
        now = self._now_fn().astimezone(UTC)
        en = language == "en-US"
        ops = set(extra_operators or [])
        if not ops:
            if lens == "panoramic_macro":
                ops = {
                    "macro_regime",
                    "volume_profile",
                    "session_flow",
                    "historical_analogs",
                    "option_wall",
                    "market_breadth",
                }
            elif lens == "macro_regime":
                ops = {"macro_regime", "option_wall", "volume_profile"}
            elif lens == "structure_base_rate":
                ops = {"volume_profile", "session_flow", "historical_analogs", "option_wall"}
            elif lens == "market_rotation":
                ops = {"market_breadth", "macro_regime"}
            elif lens == "report_review":
                ops = {"report_review", "volume_profile", "session_flow"}
                if reference_report_id:
                    ops.add("report_diff")
            else:
                ops = {"macro_regime", "volume_profile", "session_flow", "historical_analogs"}
                if reference_report_id:
                    ops.add("report_diff")

        cards: list[ResearchEvidenceCard] = []
        provenance: list[ResearchProvenanceEntry] = []

        if "macro_regime" in ops:
            card, prov = build_macro_evidence(
                self._facts.macro_regime(language=language), now=now, en=en
            )
            cards.append(card)
            provenance.append(prov)

        if "volume_profile" in ops:
            card, prov = build_volume_profile_evidence(
                sym,
                self._facts.volume_profile(sym, lookback_days=lookback_days),
                self._facts.cycle_position(sym),
                lookback_days=lookback_days,
                now=now,
                en=en,
            )
            cards.append(card)
            provenance.append(prov)

        if "session_flow" in ops:
            card, prov = build_session_flow_evidence(
                sym,
                self._facts.session_flow(sym, lookback_days=30, language=language),
                now=now,
                en=en,
            )
            cards.append(card)
            provenance.append(prov)

        if "historical_analogs" in ops:
            card, prov = build_analogs_evidence(
                sym,
                self._facts.historical_analogs(sym, preset=analog_preset, language=language),
                now=now,
                en=en,
            )
            cards.append(card)
            provenance.append(prov)

        if "option_wall" in ops:
            card, prov = build_option_wall_evidence(self._facts.option_wall(sym), now=now, en=en)
            cards.append(card)
            provenance.append(prov)

        if "market_breadth" in ops:
            breadth_summary = (
                self._facts.market_breadth(top_n=50, force=False, language=language)
                if allow_live_breadth
                else self._facts.cached_market_breadth(language=language)
            )
            card, prov = build_market_breadth_evidence(
                breadth_summary,
                now=now,
                en=en,
            )
            cards.append(card)
            provenance.append(prov)

        if "report_review" in ops:
            card, prov = build_report_review_evidence(
                self._facts.report_review_aggregate(limit=50), now=now, en=en
            )
            cards.append(card)
            provenance.append(prov)

        if "report_diff" in ops and reference_report_id:
            with contextlib.suppress(KeyError):
                diff = self._facts.diff_report_to_now(reference_report_id, language=language)
                cards.append(build_report_diff_evidence(diff, en=en))

        return cards, provenance
