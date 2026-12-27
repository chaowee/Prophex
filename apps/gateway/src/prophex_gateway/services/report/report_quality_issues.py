"""报告装配边界的质量项。"""

from __future__ import annotations

from typing import Any

from prophex_gateway.localization import localize
from prophex_gateway.models.prompting import DeterministicAnalysisBundle, PersonaExecutionResult
from prophex_gateway.models.reports import (
    TRADE_SIDES,
    QualityIssue,
    ReportDigest,
    ReportSummary,
    StructuredLevels,
)
from prophex_gateway.models.technical import TechnicalFacts
from prophex_gateway.services.deterministic.plans import (
    execution_plan_trigger_gap,
    plan_alignment_flags,
    plan_structure_penalty_for,
)
from prophex_gateway.services.deterministic.values import to_float
from prophex_gateway.services.report.report_number_audit import audit_report_numbers


def build_quality_issues(
    *,
    payload: dict[str, Any],
    final: PersonaExecutionResult | None,
    evaluator: PersonaExecutionResult | None,
    summary: ReportSummary | None,
    digest: ReportDigest | None = None,
    deterministic: DeterministicAnalysisBundle | None,
    levels: StructuredLevels | None = None,
    levels_drop: str | None = None,
    technical_facts: TechnicalFacts | None,
    emphasis_exceeded: bool,
    digest_drops: list[str],
    language: str,
) -> list[QualityIssue]:
    issues = _evaluator_issues(evaluator)
    issues.extend(_deterministic_issues(deterministic, technical_facts, language))
    issues.extend(
        _unsourced_number_issues(payload, final, levels, language, summary=summary, digest=digest)
    )
    issues.extend(_thesis_missing_issues(summary, language))
    issues.extend(_direction_conflict_issues(summary, deterministic, language))
    issues.extend(_dropped_levels_issues(levels_drop, language))
    issues.extend(_emphasis_issue(emphasis_exceeded, language))
    issues.extend(_digest_dropped_issues(digest_drops, language))
    return issues


def _evaluator_issues(evaluator: PersonaExecutionResult | None) -> list[QualityIssue]:
    if evaluator is None:
        return []
    return [
        QualityIssue(
            type=item.issue_type or "quality",
            severity=item.severity,
            detail=item.detail,
            location=item.location,
        )
        for item in evaluator.validation.pop.issues
    ]


def _unsourced_number_issues(
    payload: dict[str, Any],
    final: PersonaExecutionResult | None,
    levels: StructuredLevels | None,
    language: str,
    *,
    summary: ReportSummary | None = None,
    digest: ReportDigest | None = None,
) -> list[QualityIssue]:
    source_text = getattr(getattr(final, "prompt", None), "full_prompt", "")
    if final is None or not isinstance(source_text, str) or not source_text.strip():
        return []
    allowed_levels = (
        levels.model_dump(mode="json")
        if levels is not None
        else payload.get("report_structured_levels")
    )
    audit_payload: dict[str, Any] = dict(payload)
    if summary is not None:
        audit_payload["report_summary_thesis"] = summary.thesis
    if digest is not None:
        audit_payload["report_digest"] = digest.model_dump(mode="json", exclude_none=True)
    return [
        QualityIssue(
            type="unsourced_number",
            severity=finding.severity,
            detail=localize(
                "report.quality.unsourced_number",
                language,
                where=finding.where,
                number=finding.number,
            ),
            location=finding.location,
        )
        for finding in audit_report_numbers(
            payload=audit_payload,
            source_text=source_text,
            structured_levels=allowed_levels,
            language=language,
        )
    ]


def _thesis_missing_issues(
    summary: ReportSummary | None, language: str = "zh-CN"
) -> list[QualityIssue]:
    if summary is None or summary.thesis.strip():
        return []
    return [
        QualityIssue(
            type="report_thesis_missing",
            severity="info",
            detail=localize("report.quality.thesis_missing", language),
            location="summary",
        )
    ]


def _direction_conflict_issues(
    summary: ReportSummary | None,
    deterministic_analysis: DeterministicAnalysisBundle | None,
    language: str = "zh-CN",
) -> list[QualityIssue]:
    if summary is None or deterministic_analysis is None:
        return []
    plan_direction = deterministic_analysis.execution_plans.selected_direction
    if not (
        summary.direction in TRADE_SIDES
        and plan_direction in TRADE_SIDES
        and summary.direction != plan_direction
    ):
        return []
    return [
        QualityIssue(
            type="direction_conflict",
            severity="warning",
            detail=localize(
                "report.quality.direction_conflict",
                language,
                model_direction=summary.direction,
                plan_direction=plan_direction,
            ),
            location="summary",
        )
    ]


def _dropped_levels_issues(
    levels_drop: str | None,
    language: str = "zh-CN",
) -> list[QualityIssue]:
    if levels_drop is None:
        return []
    return [
        QualityIssue(
            type="structured_levels_rejected",
            severity="warning",
            detail=localize("report.quality.dropped_levels", language, reason=levels_drop),
            location="structured_levels",
        )
    ]


def _emphasis_issue(emphasis_exceeded: bool, language: str = "zh-CN") -> list[QualityIssue]:
    if not emphasis_exceeded:
        return []
    return [
        QualityIssue(
            type="emphasis_budget_exceeded",
            severity="warning",
            detail=localize("report.quality.emphasis_exceeded", language),
            location="digest",
        )
    ]


def _digest_dropped_issues(
    digest_drops: list[str],
    language: str = "zh-CN",
) -> list[QualityIssue]:
    if not digest_drops:
        return []
    separator = localize("format.sentence_separator", language)
    return [
        QualityIssue(
            type="digest_sections_dropped",
            severity="warning",
            detail=localize(
                "report.quality.digest_dropped",
                language,
                drops=separator.join(digest_drops),
            ),
            location="digest",
        )
    ]


def _deterministic_issues(
    deterministic: DeterministicAnalysisBundle | None,
    technical_facts: TechnicalFacts | None,
    language: str = "zh-CN",
) -> list[QualityIssue]:
    if deterministic is None or technical_facts is None:
        return []
    plans = deterministic.execution_plans
    direction = plans.selected_direction
    if direction == "neutral":
        return []
    plan = plans.long_plan if direction == "long" else plans.short_plan
    if plan is None or plan.status != "actionable":
        return []
    current_price = to_float(plan.current_price or "")
    if current_price is None:
        return []
    alignment, opposite_flow, crowding_high = plan_alignment_flags(
        direction=direction,
        technical_assessment=deterministic.technical_assessment,
        sentiment_assessment=deterministic.sentiment_assessment,
        windows=technical_facts.multi_window_structure,
    )
    gap = execution_plan_trigger_gap(
        plan,
        trigger_price=current_price,
        directional_alignment=alignment,
        opposite_flow=opposite_flow,
        crowding_high=crowding_high,
        structure_penalty_steps=plan_structure_penalty_for(
            plan=plan, technical_facts=technical_facts
        ).steps,
    )
    if gap is None or not gap.downgraded:
        return []
    return [
        QualityIssue(
            type="derived.trigger_breaks_grade",
            severity="warning",
            detail=localize(
                "report.quality.trigger_breaks_grade",
                language,
                direction=direction,
                reference_price=plan.entry_price_hint or "",
                reference_rr=gap.reference_rr,
                reference_grade=gap.reference_grade,
                current_price=str(current_price),
                trigger_rr=gap.trigger_rr,
                trigger_grade=gap.trigger_grade,
            ),
            location=f"execution_plans.{direction}_plan.entry_price_hint",
        )
    ]
