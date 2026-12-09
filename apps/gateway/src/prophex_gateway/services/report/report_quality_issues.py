"""报告装配边界的质量项。"""

from __future__ import annotations

from typing import Any

from prophex_gateway.localization import normalize_output_language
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
from prophex_gateway.services.report import report_copy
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
            detail=(
                report_copy.unsourced_number(finding.where, finding.number)
                if normalize_output_language(language) == "en-US"
                else (
                    f"{finding.where}里出现 {finding.number}，但这次发给模型的输入里"
                    "找不到这个数字。四舍五入不算新数；请核对它的来源。"
                )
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
            detail=(
                report_copy.thesis_missing()
                if normalize_output_language(language) == "en-US"
                else "终稿没有给出核心结论句（report_summary_thesis）：「分析结论」那格只显示占位句。"
            ),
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
            detail=(
                report_copy.direction_conflict(summary.direction, plan_direction)
                if normalize_output_language(language) == "en-US"
                else (
                    f"模型结论方向是 {summary.direction}，而系统执行方案是 "
                    f"{plan_direction}；两者不一致，请对照执行方案阅读。"
                )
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
    english = normalize_output_language(language) == "en-US"
    return [
        QualityIssue(
            type="structured_levels_rejected",
            severity="warning",
            detail=(
                report_copy.dropped_levels(levels_drop)
                if english
                else f"关键价位结构不符合形状要求，已被系统丢弃：{levels_drop}。"
            ),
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
            detail=(
                report_copy.emphasis_exceeded()
                if normalize_output_language(language) == "en-US"
                else (
                    "终稿的强调标记超出了预算（加粗全文 ≤6 且每章 ≤2，三种语义色各 ≤3），"
                    "超限部分已剥掉标记、保留原文——正文因此比要求平淡一档。"
                )
            ),
            location="digest",
        )
    ]


def _digest_dropped_issues(
    digest_drops: list[str],
    language: str = "zh-CN",
) -> list[QualityIssue]:
    if not digest_drops:
        return []
    english = normalize_output_language(language) == "en-US"
    return [
        QualityIssue(
            type="digest_sections_dropped",
            severity="warning",
            detail=(
                report_copy.digest_dropped("; ".join(digest_drops))
                if english
                else (
                    "报告正文有内容没能读进来："
                    f"{'；'.join(digest_drops)}。其余各章照常显示——"
                    "缺失的那章在这份报告里就是不存在的，不是空章。"
                )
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
            detail=(
                report_copy.trigger_breaks_grade(
                    direction,
                    plan.entry_price_hint or "",
                    gap.reference_rr,
                    gap.reference_grade,
                    str(current_price),
                    gap.trigger_rr,
                    gap.trigger_grade,
                )
                if normalize_output_language(language) == "en-US"
                else (
                    f"{direction} 方案的评级是在参考价 {plan.entry_price_hint} 上算出来的"
                    f"（盈亏比 {gap.reference_rr:.2f}，评级 {gap.reference_grade}），"
                    f"而按下分析时的现价是 {current_price}；按现价成交时同一组止损与目标只有"
                    f"盈亏比 {gap.trigger_rr:.2f}（评级 {gap.trigger_grade}）。"
                    "也就是说这个评级建立在一个方案自己的确认规则并不保证你能成交的价位上。"
                )
            ),
            location=f"execution_plans.{direction}_plan.entry_price_hint",
        )
    ]
