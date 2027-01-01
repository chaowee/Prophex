"""0-Token 确定性研究态势舱聚合与四透镜物证卡打包器。"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from datetime import UTC, datetime

from prophex_gateway.contracts.generated import (
    AnalogPresetId,
    ResearchLensId,
)
from prophex_gateway.localization import is_english_output, localize
from prophex_gateway.models.research import (
    CyclePositionSummary,
    HistoricalAnalogSummary,
    MacroRegimeSnapshot,
    MarketBreadthSummary,
    ResearchCockpitResponse,
    ResearchCoordinateItem,
    ResearchEvidenceCard,
    ResearchProvenanceEntry,
    ResearchSuggestedTopic,
    SessionFlowSummary,
    VolumeProfileSummary,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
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


def _macro_drain_topic(
    macro: MacroRegimeSnapshot, *, language: str
) -> ResearchSuggestedTopic | None:
    if macro.pressure == "credit_stress" or macro.regime == "cross_asset_drain":
        rationale = macro.summary or localize(
            "research.cockpit.macro.rationale",
            language,
            regime=macro.regime if is_english_output(language) else "",
            pressure=macro.pressure if is_english_output(language) else "",
        )
        return ResearchSuggestedTopic(
            topic_id="topic_macro_drain",
            pillar="macro",
            title=localize("research.cockpit.macro.title", language),
            rationale=rationale,
            lens="panoramic_macro",
            prompt=localize("research.cockpit.macro.prompt", language),
        )
    return None


def _poc_vacuum_topic(
    symbol: str,
    vp: VolumeProfileSummary,
    sf: SessionFlowSummary,
    *,
    language: str,
) -> ResearchSuggestedTopic | None:
    if vp.status == "ok" and vp.poc_price and vp.current_price:
        poc_gap_pct = (vp.current_price - vp.poc_price) / vp.poc_price * 100.0
        if vp.current_in_lvn or poc_gap_pct <= -10.0:
            gap_key = "below" if poc_gap_pct < 0 else "above"
            gap_dir = localize(f"research.cockpit.topic.gap.{gap_key}", language)
            extra_key = (
                "research.cockpit.topic.vp.extra_lvn"
                if vp.current_in_lvn
                else "research.cockpit.topic.vp.extra_sell"
                if sf.status == "ok" and sf.dominant_side == "sell"
                else None
            )
            extra = localize(extra_key, language) if extra_key is not None else ""
            return ResearchSuggestedTopic(
                topic_id="topic_vp_vacuum",
                pillar="structure",
                title=localize(
                    "research.cockpit.topic.vp.title",
                    language,
                    symbol=symbol,
                    gap_dir=gap_dir,
                    pct=abs(poc_gap_pct),
                    extra=extra,
                ),
                rationale=localize(
                    "research.cockpit.topic.vp.rationale",
                    language,
                    poc=fmt_price(vp.poc_price),
                    spot=fmt_price(vp.current_price),
                ),
                lens="structure_base_rate",
                prompt=localize(
                    "research.cockpit.topic.vp.prompt",
                    language,
                    symbol=symbol,
                    gap=poc_gap_pct,
                ),
            )
    return None


def _analog_retest_topic(
    symbol: str, analogs: HistoricalAnalogSummary, *, language: str
) -> ResearchSuggestedTopic | None:
    if (
        analogs.status == "ok"
        and analogs.retest_rate_30d_pct is not None
        and analogs.retest_rate_30d_pct >= 65.0
    ):
        return ResearchSuggestedTopic(
            topic_id="topic_analog_retest",
            pillar="analogs",
            title=localize(
                "research.cockpit.topic.analog.title",
                language,
                retest=analogs.retest_rate_30d_pct,
            ),
            rationale=localize(
                "research.cockpit.topic.analog.rationale",
                language,
                count=analogs.sample_count,
                win=analogs.win_rate_90d_pct,
            ),
            lens="panoramic_macro",
            prompt=localize(
                "research.cockpit.topic.analog.prompt",
                language,
                symbol=symbol,
                count=analogs.sample_count,
                retest=analogs.retest_rate_30d_pct,
            ),
        )
    return None


def _rotation_topic(
    breadth: MarketBreadthSummary, *, language: str
) -> ResearchSuggestedTopic | None:
    if breadth.status == "ok" and breadth.universe_size > 0:
        return ResearchSuggestedTopic(
            topic_id="topic_rotation",
            pillar="breadth",
            title=localize(
                "research.cockpit.topic.rotation.title",
                language,
                advancing=breadth.advancing_pct,
            ),
            rationale=breadth.regime_note
            or localize(
                "research.cockpit.topic.rotation.rationale",
                language,
                size=breadth.universe_size,
            ),
            lens="market_rotation",
            prompt=localize("research.cockpit.topic.rotation.prompt", language),
        )
    return None


def _cycle_ma200_topic(
    symbol: str, cycle: CyclePositionSummary, *, language: str
) -> ResearchSuggestedTopic | None:
    if cycle.ma200_deviation_pct is not None and abs(cycle.ma200_deviation_pct) >= 15.0:
        return ResearchSuggestedTopic(
            topic_id="topic_cycle_ma200",
            pillar="structure",
            title=localize(
                "research.cockpit.topic.cycle.title",
                language,
                symbol=symbol,
                dev=cycle.ma200_deviation_pct,
            ),
            rationale=localize(
                "research.cockpit.topic.cycle.rationale",
                language,
                close=fmt_price(cycle.close),
                ma200=fmt_price(cycle.ma200),
            ),
            lens="panoramic_macro",
            prompt=localize(
                "research.cockpit.topic.cycle.prompt",
                language,
                symbol=symbol,
                dev=cycle.ma200_deviation_pct,
            ),
        )
    return None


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
    topics: list[ResearchSuggestedTopic] = []

    macro_topic = _macro_drain_topic(macro, language=language)
    if macro_topic is not None:
        topics.append(macro_topic)
    vp_topic = _poc_vacuum_topic(symbol, vp, sf, language=language)
    if vp_topic is not None:
        topics.append(vp_topic)
    analog_topic = _analog_retest_topic(symbol, analogs, language=language)
    if analog_topic is not None:
        topics.append(analog_topic)
    if len(topics) < 3:
        rotation_topic = _rotation_topic(breadth, language=language)
        if rotation_topic is not None:
            topics.append(rotation_topic)
    if not topics:
        cycle_topic = _cycle_ma200_topic(symbol, cycle, language=language)
        if cycle_topic is not None:
            topics.append(cycle_topic)

    return topics[:3]


class ResearchCockpitService:
    """纯确定性聚合 0-Token 态势舱与各研究透镜所需的标准化物证卡。"""

    def __init__(
        self,
        facts: ResearchFactsService,
        anchors: StrategicAnchorService,
        *,
        now_fn: Callable[[], datetime] | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._facts = facts
        self._anchors = anchors
        self._now_fn = now_fn or clock.now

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

        tripped_notice: str | None = None
        if tripped is not None:
            reason_detail = tripped.guardrail_reason or localize(
                "research.cockpit.tripped.reason_fallback", language
            )
            tripped_notice = localize(
                "research.cockpit.tripped.notice",
                language,
                title=tripped.title,
                reason=reason_detail,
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
                self._facts.macro_regime(language=language), now=now, language=language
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
                language=language,
            )
            cards.append(card)
            provenance.append(prov)

        if "session_flow" in ops:
            card, prov = build_session_flow_evidence(
                sym,
                self._facts.session_flow(sym, lookback_days=30, language=language),
                now=now,
                language=language,
            )
            cards.append(card)
            provenance.append(prov)

        if "historical_analogs" in ops:
            card, prov = build_analogs_evidence(
                sym,
                self._facts.historical_analogs(sym, preset=analog_preset, language=language),
                now=now,
                language=language,
            )
            cards.append(card)
            provenance.append(prov)

        if "option_wall" in ops:
            card, prov = build_option_wall_evidence(
                self._facts.option_wall(sym), now=now, language=language
            )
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
                language=language,
            )
            cards.append(card)
            provenance.append(prov)

        if "report_review" in ops:
            card, prov = build_report_review_evidence(
                self._facts.report_review_aggregate(limit=50), now=now, language=language
            )
            cards.append(card)
            provenance.append(prov)

        if "report_diff" in ops and reference_report_id:
            with contextlib.suppress(KeyError):
                diff = self._facts.diff_report_to_now(reference_report_id, language=language)
                cards.append(build_report_diff_evidence(diff, language=language))

        return cards, provenance

    def build_lens_coordinates(
        self,
        *,
        lens: ResearchLensId,
        symbol: str,
        analog_preset: AnalogPresetId = "extreme_oversold_volume",
        lookback_days: int = 180,
        language: str = "zh-CN",
    ) -> list[ResearchCoordinateItem]:
        """直接从结构化宏观、筹码与历史基率对象提炼研报顶层坐标，彻底避免前端正则刮取文案。"""
        sym = symbol.upper()
        coords: list[ResearchCoordinateItem] = []

        if lens in {"panoramic_macro", "macro_regime", "market_rotation", "custom_deep_dive"}:
            macro = self._facts.macro_regime(language=language)
            valued_metrics = [
                m for m in macro.metrics if m.value is not None and str(m.value).strip() != ""
            ]
            headline_metric = next(
                (m for m in valued_metrics if m.series_id in {"FED_NET_LIQ", "DFII10", "WALCL"}),
                valued_metrics[0] if valued_metrics else None,
            )
            if headline_metric is not None:
                unit = (
                    f" {headline_metric.unit}"
                    if headline_metric.unit and headline_metric.unit != "%"
                    else (headline_metric.unit or "")
                )
                coords.append(
                    ResearchCoordinateItem(
                        kind="macro",
                        value=f"{headline_metric.label} {headline_metric.value}{unit}",
                    )
                )
            elif macro.summary:
                coords.append(ResearchCoordinateItem(kind="macro", value=macro.summary))

        if lens != "market_rotation":
            vp = self._facts.volume_profile(sym, lookback_days=lookback_days)
            if vp.status == "ok" and vp.poc_price is not None:
                coords.append(
                    ResearchCoordinateItem(
                        kind="volume_profile",
                        value=f"POC {fmt_price(vp.poc_price)}",
                    )
                )

        if lens in {"panoramic_macro", "structure_base_rate", "custom_deep_dive"}:
            analogs = self._facts.historical_analogs(sym, preset=analog_preset, language=language)
            if analogs.status == "ok" and analogs.sample_count > 0:
                win = (
                    f"{analogs.win_rate_30d_pct:.0f}%"
                    if analogs.win_rate_30d_pct is not None
                    else "--"
                )
                med = (
                    f"{analogs.median_return_30d_pct:+.1f}%"
                    if analogs.median_return_30d_pct is not None
                    else "--"
                )
                val = (
                    f"30D win {win} · med {med} (N={analogs.sample_count})"
                    if is_english_output(language)
                    else f"30日胜率 {win} · 中位 {med}（N={analogs.sample_count}）"
                )
                coords.append(ResearchCoordinateItem(kind="historical_analogs", value=val))

        return coords
