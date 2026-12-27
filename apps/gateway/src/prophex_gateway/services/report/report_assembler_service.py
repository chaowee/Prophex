from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast
from uuid import uuid4

from pydantic import ValidationError

from prophex_gateway.contracts.generated import (
    PartialReason,
    ReportStatus,
)
from prophex_gateway.localization import is_english_output, localize, normalize_output_language
from prophex_gateway.models.prompting import DeterministicAnalysisBundle, PersonaExecutionResult
from prophex_gateway.models.report_provenance import ReportInputProvenance
from prophex_gateway.models.reports import (
    CURRENT_ONLY_CONTENT_SCOPE,
    PERSONA_VIEW_ORDER,
    REPORT_DIGEST_CHAPTER_KEYS,
    AnalysisReport,
    PersonaView,
    PersonaViewPoint,
    PositionResult,
    QualityScore,
    ReportDataQuality,
    ReportDigest,
    ReportReference,
    ReportSummary,
    SignalEvent,
    StructuredLevels,
    parse_report_digest,
)
from prophex_gateway.models.research import StrategicAnchorCard
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    SentimentStates,
    TechnicalFacts,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.evidence_text import sentiment_evidence_lines
from prophex_gateway.services.prompt_builder.pop_normalizer import enforce_final_report_emphasis
from prophex_gateway.services.report.price_ladder import build_price_ladder
from prophex_gateway.services.report.report_quality_issues import build_quality_issues

logger = logging.getLogger(__name__)

_UUID_PATTERN = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_MULTI_SPACE_PATTERN = re.compile(r" {2,}")
_REPLACEMENT_CHAR_PATTERN = re.compile("\ufffd+")


def first_validation_message(exc: ValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return str(exc)
    return str(errors[0].get("msg") or str(exc)).removeprefix("Value error, ")


def _sanitize_prose_uuids(
    text: str,
    note_by_asset_id: Mapping[str, str],
    language: str = "zh-CN",
) -> str:
    """剥离模型误写入正文的裸 UUID 与流式残余替换符；已知图层带备注且句中未出现时补成括号备注。"""
    if not text:
        return text
    cleaned = _REPLACEMENT_CHAR_PATTERN.sub("", text) if "\ufffd" in text else text
    if "-" not in cleaned:
        return cleaned.strip()

    def _replace(match: re.Match[str]) -> str:
        raw_uuid = match.group(0)
        note = note_by_asset_id.get(raw_uuid) or note_by_asset_id.get(raw_uuid.lower())
        if note and note not in cleaned:
            return localize("report.asset_note_parentheses", language, note=note)
        return ""

    cleaned = _UUID_PATTERN.sub(_replace, cleaned)
    cleaned = _MULTI_SPACE_PATTERN.sub(" ", cleaned)
    cleaned = re.sub(localize("validation.trailing_punctuation_regex", language), "", cleaned)
    return cleaned.strip()


def _build_asset_note_map(provenance: ReportInputProvenance | None) -> dict[str, str]:
    if provenance is None:
        return {}
    notes: dict[str, str] = {}
    for entry in provenance.canvas_evidence.entries:
        if entry.asset_id and entry.note and entry.note.strip():
            notes[entry.asset_id] = entry.note.strip()
            notes[entry.asset_id.lower()] = entry.note.strip()
    return notes


class ReportAssemblerService:
    def __init__(self, *, clock: Clock = SYSTEM_CLOCK) -> None:
        self._clock = clock

    def assemble(
        self,
        *,
        task_id: str,
        symbol: str,
        primary_timeframe: str | None = None,
        reference_timeframes: list[str] | None = None,
        persona_results: list[PersonaExecutionResult],
        deterministic_analysis: DeterministicAnalysisBundle | None = None,
        status: str,
        report_id: str | None = None,
        output_language: str = "zh-CN",
        reference_report_id: str | None = None,
        position_result: PositionResult | None = None,
        quality_score: QualityScore | None = None,
        derivatives_context: DerivativeMarketContext | None = None,
        signal_events: list[SignalEvent] | None = None,
        partial_reason: str | None = None,
        failed_stage: str | None = None,
        degraded_stages: list[str] | None = None,
        technical_facts: TechnicalFacts | None = None,
        provenance: ReportInputProvenance | None = None,
        live_price: str | None = None,
        live_price_at: datetime | None = None,
        strategic_anchor: StrategicAnchorCard | None = None,
        strategic_anchor_invalidated_reason: str | None = None,
    ) -> AnalysisReport:
        now = self._clock.now()
        final, evaluator, payload, emphasis_exceeded = self._prepare_payload(persona_results)
        asset_notes = _build_asset_note_map(provenance)
        summary = self._summary(
            payload,
            deterministic_analysis,
            final,
            primary_timeframe,
            reference_timeframes,
            output_language,
            asset_notes,
        )
        has_reference = bool(reference_report_id and reference_report_id.strip())
        digest, digest_drops = self._digest(
            payload, output_language, asset_notes, has_reference=has_reference
        )
        levels, levels_drop = self._levels(payload, deterministic_analysis, output_language)
        quality_issues = build_quality_issues(
            payload=payload,
            final=final,
            evaluator=evaluator,
            summary=summary,
            digest=digest,
            deterministic=deterministic_analysis,
            levels=levels,
            levels_drop=levels_drop,
            technical_facts=technical_facts,
            emphasis_exceeded=emphasis_exceeded,
            digest_drops=digest_drops,
            language=output_language,
        )
        persona_views = self._persona_views(persona_results, asset_notes, output_language)
        sentiment_states = self._sentiment_states(persona_results, derivatives_context)
        reference = self._reference(reference_report_id, digest, output_language)
        data_quality = self._data_quality(deterministic_analysis, derivatives_context)
        execution_plans = (
            deterministic_analysis.execution_plans if deterministic_analysis is not None else None
        )
        segment_context = (
            deterministic_analysis.segment_context if deterministic_analysis is not None else None
        )
        price_ladder = build_price_ladder(
            live_price=live_price,
            technical_facts=technical_facts,
            execution_plans=execution_plans,
            structured_levels=levels,
            segment_context=segment_context,
            provenance=provenance,
            output_language=output_language,
        )
        normalized_lang = normalize_output_language(output_language)
        strategic_tension = self._strategic_tension(
            strategic_anchor=strategic_anchor,
            invalidated_reason=strategic_anchor_invalidated_reason,
            tactical_direction=summary.direction if summary is not None else "neutral",
            language=normalized_lang,
        )
        localized_derivatives = self._localized_derivatives(derivatives_context, normalized_lang)
        return AnalysisReport(
            report_id=report_id or f"rpt_{uuid4().hex[:12]}",
            task_id=task_id,
            symbol=symbol,
            status=cast(ReportStatus, status),
            output_language=normalized_lang,
            content_scope=CURRENT_ONLY_CONTENT_SCOPE if final is not None else None,
            created_at=now,
            updated_at=now,
            summary=summary,
            digest=digest,
            structured_levels=levels,
            price_ladder=price_ladder,
            signal_events=signal_events or [],
            persona_views=persona_views,
            sentiment_states=sentiment_states,
            execution_plans=execution_plans,
            segment_context=segment_context,
            timeframe_alignment=deterministic_analysis.technical_assessment.timeframe_alignment
            if deterministic_analysis
            else None,
            position_result=position_result,
            quality_score=quality_score,
            quality_issues=quality_issues,
            data_quality=data_quality,
            derivatives_context=localized_derivatives,
            reference=reference,
            partial_reason=cast(PartialReason | None, partial_reason),
            failed_stage=failed_stage,
            degraded_stages=degraded_stages or [],
            provenance=provenance,
            live_price=live_price,
            live_price_at=live_price_at,
            strategic_anchor_id=strategic_anchor.anchor_id
            if strategic_anchor is not None
            else None,
            strategic_anchor_title=strategic_anchor.title if strategic_anchor is not None else None,
            strategic_anchor_bias=(
                strategic_anchor.strategic_bias if strategic_anchor is not None else None
            ),
            strategic_tension=strategic_tension,
        )

    @staticmethod
    def _prepare_payload(
        persona_results: list[PersonaExecutionResult],
    ) -> tuple[
        PersonaExecutionResult | None,
        PersonaExecutionResult | None,
        dict[str, Any],
        bool,
    ]:
        final = next(
            (item for item in reversed(persona_results) if item.persona == "FinalReporter"), None
        )
        evaluator = next(
            (item for item in reversed(persona_results) if item.persona == "Evaluator"), None
        )
        payload = final.normalized_payload if final is not None else {}
        emphasis_exceeded = False
        if final is not None:
            payload = dict(payload)
            cleaned_thesis, cleaned_digest, emphasis_exceeded = enforce_final_report_emphasis(
                payload.get("report_summary_thesis"), payload.get("report_digest")
            )
            payload["report_summary_thesis"] = cleaned_thesis
            payload["report_digest"] = cleaned_digest
        return final, evaluator, payload, emphasis_exceeded

    @staticmethod
    def _localized_derivatives(
        derivatives_context: DerivativeMarketContext | None,
        normalized_lang: str,
    ) -> DerivativeMarketContext | None:
        if derivatives_context is None or not is_english_output(normalized_lang):
            return derivatives_context
        return derivatives_context.model_copy(
            update={
                "sentiment_evidence": sentiment_evidence_lines(derivatives_context, normalized_lang)
            }
        )

    @staticmethod
    def _summary(
        payload: dict[str, Any],
        deterministic: DeterministicAnalysisBundle | None,
        final: PersonaExecutionResult | None,
        primary: str | None,
        references: list[str] | None,
        language: str = "zh-CN",
        asset_notes: Mapping[str, str] | None = None,
    ) -> ReportSummary | None:
        thesis = payload.get("report_summary_thesis")
        if not isinstance(thesis, str):
            thesis = ""
        thesis = _sanitize_prose_uuids(thesis, asset_notes or {}, language)
        final_analysis = final.validation.pop.analysis if final is not None else None
        if final_analysis is None and deterministic is None:
            return None
        direction = str(
            (final_analysis.direction if final_analysis else None)
            or (deterministic.execution_plans.selected_direction if deterministic else "neutral")
        )
        invalid_confidence = final is not None and "invalid_confidence" in (
            final.validation.degraded_reason or ""
        )
        confidence = (
            f"{final_analysis.confidence * 100:.0f}%"
            if final_analysis is not None and not invalid_confidence
            else localize("report.confidence_unassessed", language)
        )
        return ReportSummary(
            direction=direction,
            confidence=confidence,
            thesis=thesis.strip(),
            primary_timeframe=primary,
            reference_timeframes=references or [],
        )

    @staticmethod
    def _digest(
        payload: dict[str, Any],
        language: str = "zh-CN",
        asset_notes: Mapping[str, str] | None = None,
        *,
        has_reference: bool = True,
    ) -> tuple[ReportDigest | None, list[str]]:
        digest, drops = parse_report_digest(payload.get("report_digest"), language)
        if digest is None:
            return None, drops
        notes = asset_notes or {}
        updates: dict[str, Any] = {}
        for key in REPORT_DIGEST_CHAPTER_KEYS:
            items = getattr(digest, key, None)
            if isinstance(items, list):
                updates[key] = [_sanitize_prose_uuids(item, notes, language) for item in items]
        if not has_reference:
            if digest.historical_comparison_summary is not None:
                updates["historical_comparison_summary"] = None
        elif isinstance(digest.historical_comparison_summary, str):
            updates["historical_comparison_summary"] = _sanitize_prose_uuids(
                digest.historical_comparison_summary, notes, language
            )
        return (digest.model_copy(update=updates) if updates else digest), drops

    @staticmethod
    def _levels(
        payload: dict[str, Any],
        deterministic: DeterministicAnalysisBundle | None,
        language: str = "zh-CN",
    ) -> tuple[StructuredLevels | None, str | None]:
        if deterministic is not None:
            return deterministic.structured_levels, None
        value = payload.get("report_structured_levels")
        if value is None:
            return None, None
        if not isinstance(value, dict):
            reason = localize("report.digest.not_object", language)
            logger.warning("Ignoring report_structured_levels: %s", reason)
            return None, reason
        try:
            return StructuredLevels.model_validate(value), None
        except ValidationError as exc:
            reason = first_validation_message(exc)
            logger.warning("Ignoring report_structured_levels: %s", exc)
            return None, reason

    @staticmethod
    def _persona_views(
        persona_results: list[PersonaExecutionResult],
        asset_notes: Mapping[str, str] | None = None,
        language: str = "zh-CN",
    ) -> list[PersonaView]:
        notes = asset_notes or {}
        order = PERSONA_VIEW_ORDER
        by_persona: dict[str, PersonaExecutionResult] = {}
        for item in reversed(persona_results):
            if item.persona not in order:
                continue
            if item.validation.pop.analysis is None:
                continue
            by_persona.setdefault(item.persona, item)
        views: list[PersonaView] = []
        for persona in order:
            candidate = by_persona.get(persona)
            if candidate is None:
                continue
            pop = candidate.validation.pop
            analysis = pop.analysis
            views.append(
                PersonaView(
                    persona=persona,
                    direction=analysis.direction,
                    confidence=analysis.confidence,
                    summary_short=_sanitize_prose_uuids(pop.summary_short, notes, language)
                    if pop.summary_short
                    else None,
                    key_points=[
                        PersonaViewPoint(
                            point=_sanitize_prose_uuids(key.point, notes, language),
                            evidence=_REPLACEMENT_CHAR_PATTERN.sub("", key.evidence).strip()
                            if "\ufffd" in key.evidence
                            else key.evidence,
                        )
                        for key in analysis.key_points[:3]
                    ],
                    risks=[
                        _sanitize_prose_uuids(risk, notes, language) for risk in analysis.risks[:3]
                    ],
                    cited_asset_ids=list(analysis.cited_asset_ids),
                    winner=pop.winner if persona == "Judge" else None,
                    selected_plan=pop.selected_plan if persona == "Judge" else None,
                    reasoning=_sanitize_prose_uuids(pop.reasoning, notes, language)
                    if (persona == "Judge" and pop.reasoning)
                    else None,
                    bull_fatal_flaw=_sanitize_prose_uuids(pop.bull_fatal_flaw, notes, language)
                    if (persona == "Judge" and pop.bull_fatal_flaw)
                    else None,
                    bear_fatal_flaw=_sanitize_prose_uuids(pop.bear_fatal_flaw, notes, language)
                    if (persona == "Judge" and pop.bear_fatal_flaw)
                    else None,
                )
            )
        return views

    @staticmethod
    def _sentiment_states(
        persona_results: list[PersonaExecutionResult],
        derivatives_context: DerivativeMarketContext | None,
    ) -> SentimentStates | None:
        sentiment = next(
            (item for item in reversed(persona_results) if item.persona == "Sentiment"), None
        )
        if sentiment is None:
            return None
        states = sentiment.validation.pop.sentiment_states
        if states is None:
            return None
        if derivatives_context is None or derivatives_context.crowding_state is None:
            return states
        return states.model_copy(update={"crowding_state": derivatives_context.crowding_state})

    @staticmethod
    def _reference(
        reference_report_id: str | None,
        digest: ReportDigest | None,
        language: str = "zh-CN",
    ) -> ReportReference | None:
        if not isinstance(reference_report_id, str) or not reference_report_id.strip():
            return None
        reference_id = reference_report_id.strip()
        payload_comparison = digest.historical_comparison_summary if digest is not None else None
        comparison = (
            payload_comparison.strip()
            if isinstance(payload_comparison, str) and payload_comparison.strip()
            else localize("report.reference_missing", language)
        )
        return ReportReference(report_id=reference_id, comparison_summary=comparison)

    @staticmethod
    def _data_quality(
        deterministic: DeterministicAnalysisBundle | None,
        derivatives_context: DerivativeMarketContext | None,
    ) -> ReportDataQuality | None:
        missing: list[str] = []
        if derivatives_context is not None:
            missing.extend(derivatives_context.sentiment_missing_sources)
        if deterministic is not None:
            for attr in ("technical_assessment", "sentiment_assessment"):
                assessment = getattr(deterministic, attr, None)
                data_profile = getattr(assessment, "data_profile", None)
                if isinstance(data_profile, Mapping):
                    raw_missing = data_profile.get("missing_sources", [])
                    if isinstance(raw_missing, list):
                        missing.extend(item for item in raw_missing if isinstance(item, str))
        deduped = list(dict.fromkeys(missing))
        if derivatives_context is None:
            if not deduped:
                return None
            return ReportDataQuality(status="partial", missing_sources=deduped)
        status = derivatives_context.sentiment_collection_status
        if deduped and status == "complete":
            status = "partial"
        return ReportDataQuality(
            status=status,
            completeness=derivatives_context.sentiment_data_completeness,
            missing_sources=deduped,
        )

    @staticmethod
    def _strategic_tension(
        *,
        strategic_anchor: StrategicAnchorCard | None,
        invalidated_reason: str | None,
        tactical_direction: str,
        language: str,
    ) -> str | None:
        if strategic_anchor is None:
            if invalidated_reason:
                return localize(
                    "report.strategic_tension.invalidated", language, reason=invalidated_reason
                )
            return None
        bias = strategic_anchor.strategic_bias
        tactical = tactical_direction.lower()
        bias_label = localize(f"report.strategic_bias.{bias}", language, fallback=bias)
        tactical_label = localize(f"report.tactical_bias.{tactical}", language, fallback=tactical)
        opposing = (bias == "bullish" and tactical == "short") or (
            bias == "bearish" and tactical == "long"
        )
        aligned = (bias == "bullish" and tactical == "long") or (
            bias == "bearish" and tactical == "short"
        )
        params = {
            "title": strategic_anchor.title,
            "bias": bias_label,
            "tactical": tactical_label,
        }
        if opposing:
            return localize("report.strategic_tension.conflict", language, **params)
        if aligned:
            return localize("report.strategic_tension.aligned", language, **params)
        return localize("report.strategic_tension.referenced", language, **params)
