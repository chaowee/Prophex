"""C 引用 B 时的**有界报告卡**。

这张卡只回答"B 自己说了什么、选了哪张方案、质量如何"，不回答"B 当时引用了谁"。
因此它只读 `AnalysisReport` 自己的字段：`reference` 与 `digest.historical_comparison_summary`
都不进入卡片，也没有 `reference_edge` 指针。B 的自由文本（thesis/facts）仍可能转述 A——那是
内容级单跳的已知边界；卡片保证的是**不含 A 的记录**且大小有界。

上限不是装饰：没有上限时 B 的 facts 会一代代变长，C 的载荷跟着滚。所有截断都写进
`truncated`，不静默丢。
"""

from __future__ import annotations

from typing import Final

from prophex_gateway.localization import is_english_output, normalize_output_language
from prophex_gateway.models.prompting import (
    HistoricalReferenceCard,
    ReferenceCardDataQuality,
    ReferenceCardIssue,
    ReferenceCardLevels,
    ReferenceCardPlan,
    ReferenceCardPlanMap,
    ReferenceCardPlanOutcome,
    ReferenceCardQuality,
    ReferenceCardSummary,
    ReferenceCardTarget,
    ReferenceCardTruncation,
)
from prophex_gateway.models.report_outcome import ReportPlanOutcome
from prophex_gateway.models.reports import AnalysisReport, ExecutionPlan, PlanMap

MAX_THESIS_CHARS: Final = 600
MAX_THESIS_CHARS_EN: Final = 1200
MAX_QUALITY_ISSUES: Final = 8
MAX_ISSUE_DETAIL_CHARS: Final = 240
MAX_ISSUE_DETAIL_CHARS_EN: Final = 480
MAX_MISSING_SOURCES: Final = 8
MAX_DEGRADED_STAGES: Final = 8
MAX_PLAN_NOTES: Final = 6
MAX_PLAN_TARGETS: Final = 3
MAX_WATCH_ONLY_REASON_CHARS: Final = 240
MAX_WATCH_ONLY_REASON_CHARS_EN: Final = 480

_SEVERITY_RANK: Final[dict[str, int]] = {"error": 0, "warning": 1, "info": 2}
_ROLE_RANK: Final[dict[str, int]] = {"tp1": 0, "tp2": 1, "runner": 2}


def build_reference_card(
    report: AnalysisReport,
    *,
    plan_outcome: ReportPlanOutcome | None = None,
) -> HistoricalReferenceCard:
    """把 B 自己的字段压成一张有界卡片；不读 B.reference / B.digest。"""
    truncated = ReferenceCardTruncation()
    language = normalize_output_language(report.output_language)
    is_english = is_english_output(language)
    plan, plan_map = selected_plan_for_report(report)
    selected_plan = _plan_card(plan, plan_map, truncated, is_english=is_english)
    plan_card = _plan_map_card(plan_map, truncated)
    resting_raw, resting_map_raw = (
        resting_plan_for_report(report) if selected_plan is None else (None, None)
    )
    resting_plan = _plan_card(resting_raw, resting_map_raw, truncated, is_english=is_english)
    resting_map = _plan_map_card(resting_map_raw, truncated)
    ruling_state = report.execution_plans.ruling_state if report.execution_plans else None
    return HistoricalReferenceCard(
        report_id=report.report_id,
        symbol=report.symbol,
        output_language=language,
        generated_at=report.updated_at,
        status=report.status,
        content_scope=report.content_scope,
        partial_reason=report.partial_reason,
        failed_stage=report.failed_stage,
        degraded_stages=_cap_strings(
            report.degraded_stages, MAX_DEGRADED_STAGES, truncated, "degraded_stages"
        ),
        summary=_summary_card(report, truncated, is_english=is_english),
        structured_levels=_levels_card(report),
        ruling_state=ruling_state,
        selected_plan=selected_plan,
        plan_map=plan_card,
        resting_plan=resting_plan,
        resting_plan_map=resting_map,
        prior_plan_outcome=_outcome_card(plan_outcome),
        quality=_quality_card(report, truncated, is_english=is_english),
        truncated=truncated,
    )


def _outcome_card(outcome: ReportPlanOutcome | None) -> ReferenceCardPlanOutcome | None:
    if outcome is None or outcome.status in {"not_applicable", "no_post_data"}:
        return None
    return ReferenceCardPlanOutcome(
        status=outcome.status,
        timeframe=outcome.timeframe,
        direction=outcome.direction,
        setup=outcome.setup,
        bars_evaluated=outcome.bars_evaluated,
        invalidation_before_entry=outcome.invalidation_before_entry,
        tp1_reached=outcome.tp1_reached,
        entry_triggered_at=outcome.entry_triggered_at,
        resolved_at=outcome.resolved_at,
        realized_r=outcome.realized_r,
        unrealized_r=outcome.unrealized_r,
        mfe_r=outcome.mfe_r,
        mae_r=outcome.mae_r,
        note_code=outcome.note_code,
    )


def selected_plan_for_report(report: AnalysisReport) -> tuple[ExecutionPlan | None, PlanMap | None]:
    plans = report.execution_plans
    if plans is None:
        return None, None
    plan_map = plans.plan_map
    plan_id = plan_map.plan_id if plan_map is not None else plans.selected_plan
    slots = [plan for plan in (plans.long_plan, plans.short_plan) if plan is not None]
    plan = _find_plan(slots, plan_id)
    if plan is None and plan_id is not None:
        plan = _find_plan(plans.candidates, plan_id)
    if plan is None and plan_map is not None:
        plan = _find_plan_by_direction(slots, plan_map.direction)
        if plan is None:
            plan = _find_plan_by_direction(plans.candidates, plan_map.direction)
    if plan is None and plan_id is None and plans.selected_direction in ("long", "short"):
        plan = _find_plan_by_direction(slots, plans.selected_direction)
        if plan is None:
            plan = _find_plan_by_direction(plans.candidates, plans.selected_direction)
    return plan, plan_map


def resting_plan_for_report(report: AnalysisReport) -> tuple[ExecutionPlan | None, PlanMap | None]:
    """解析终审置空立即执行后保留的右侧挂单观察预案（与激活执行方案严格分离）。"""
    plans = report.execution_plans
    if plans is None:
        return None, None
    resting_map = plans.resting_plan_map
    if plans.resting_plan is not None:
        return plans.resting_plan, resting_map
    resting_id = plans.resting_plan_id or (resting_map.plan_id if resting_map else None)
    if not resting_id:
        return None, None
    slots = [plan for plan in (plans.long_plan, plans.short_plan) if plan is not None]
    plan = _find_plan(plans.candidates, resting_id) or _find_plan(slots, resting_id)
    if plan is None:
        return None, None
    return plan, resting_map


def _find_plan(plans: list[ExecutionPlan], plan_id: str | None) -> ExecutionPlan | None:
    if plan_id is None:
        return None
    return next((plan for plan in plans if plan.plan_id == plan_id), None)


def _find_plan_by_direction(plans: list[ExecutionPlan], direction: str) -> ExecutionPlan | None:
    return next((plan for plan in plans if plan.direction == direction), None)


def _summary_card(
    report: AnalysisReport,
    truncated: ReferenceCardTruncation,
    *,
    is_english: bool = False,
) -> ReferenceCardSummary | None:
    summary = report.summary
    if summary is None:
        return None
    limit = MAX_THESIS_CHARS_EN if is_english else MAX_THESIS_CHARS
    thesis, cut = _truncate(summary.thesis, limit, word_boundary=is_english)
    truncated.thesis = cut
    return ReferenceCardSummary(
        direction=summary.direction,
        confidence=summary.confidence,
        thesis=thesis,
    )


def _levels_card(report: AnalysisReport) -> ReferenceCardLevels | None:
    levels = report.structured_levels
    if levels is None:
        return None
    values = (
        levels.observation_zone,
        levels.invalidation_level,
        levels.target_level,
        levels.entry_hint,
    )
    if all(value is None for value in values):
        return None
    return ReferenceCardLevels(
        observation_zone=levels.observation_zone,
        invalidation_level=levels.invalidation_level,
        target_level=levels.target_level,
        entry_hint=levels.entry_hint,
    )


def _plan_card(
    plan: ExecutionPlan | None,
    plan_map: PlanMap | None,
    truncated: ReferenceCardTruncation,
    *,
    is_english: bool = False,
) -> ReferenceCardPlan | None:
    if plan is None:
        return None
    watch_only_reason = plan.watch_only_reason
    if watch_only_reason is not None:
        limit = MAX_WATCH_ONLY_REASON_CHARS_EN if is_english else MAX_WATCH_ONLY_REASON_CHARS
        watch_only_reason, cut = _truncate(watch_only_reason, limit, word_boundary=is_english)
        truncated.watch_only_reason = cut
    # 有 plan_map 时目标住 map；这里只保留旧报告的平铺目标梯。
    targets = (
        []
        if plan_map is not None
        else _cap_strings(plan.targets, MAX_PLAN_TARGETS, truncated, "plan_targets")
    )
    return ReferenceCardPlan(
        plan_id=plan.plan_id,
        direction=plan.direction,
        setup=plan.setup,
        entry_zone=plan.entry_zone,
        entry_price_hint=plan.entry_price_hint,
        invalidation_level=plan.invalidation_level,
        stop_loss=plan.stop_loss,
        selected_target=plan.selected_target,
        targets=targets,
        rr=plan.rr,
        grade=plan.grade,
        status=plan.status,
        trigger_price=plan.trigger_price,
        trigger_state=plan.trigger_state,
        watch_only_reason=watch_only_reason,
    )


def _plan_map_card(
    plan_map: PlanMap | None,
    truncated: ReferenceCardTruncation,
) -> ReferenceCardPlanMap | None:
    if plan_map is None:
        return None
    targets = sorted(plan_map.targets, key=lambda target: _ROLE_RANK.get(target.role, 3))
    kept = targets[:MAX_PLAN_TARGETS]
    truncated.plan_targets = max(len(targets) - len(kept), 0)
    notes = plan_map.notes[:MAX_PLAN_NOTES]
    truncated.plan_notes = max(len(plan_map.notes) - len(notes), 0)
    return ReferenceCardPlanMap(
        plan_id=plan_map.plan_id,
        direction=plan_map.direction,
        management_timeframe=plan_map.management_timeframe,
        objective_timeframe=plan_map.objective_timeframe,
        alignment=plan_map.alignment,
        targets=[
            ReferenceCardTarget(
                role=target.role,
                price=target.price,
                source=target.source,
                timeframe=target.timeframe,
                rr=target.rr,
            )
            for target in kept
        ],
        notes=notes,
    )


def _quality_card(
    report: AnalysisReport,
    truncated: ReferenceCardTruncation,
    *,
    is_english: bool = False,
) -> ReferenceCardQuality | None:
    score = report.quality_score
    issues = sorted(
        enumerate(report.quality_issues),
        key=lambda item: (_SEVERITY_RANK.get(item[1].severity, 3), item[0]),
    )
    kept = issues[:MAX_QUALITY_ISSUES]
    truncated.quality_issues = max(len(issues) - len(kept), 0)
    card_issues: list[ReferenceCardIssue] = []
    detail_cut = False
    detail_limit = MAX_ISSUE_DETAIL_CHARS_EN if is_english else MAX_ISSUE_DETAIL_CHARS
    for _index, issue in kept:
        detail, cut = _truncate(issue.detail, detail_limit, word_boundary=is_english)
        detail_cut = detail_cut or cut
        card_issues.append(
            ReferenceCardIssue(
                type=issue.type,
                severity=issue.severity,
                location=issue.location,
                detail=detail,
            )
        )
    truncated.issue_detail = detail_cut
    data_quality = report.data_quality
    data_card = None
    if data_quality is not None:
        missing = data_quality.missing_sources[:MAX_MISSING_SOURCES]
        truncated.missing_sources = max(len(data_quality.missing_sources) - len(missing), 0)
        data_card = ReferenceCardDataQuality(
            status=data_quality.status,
            completeness=data_quality.completeness,
            missing_sources=missing,
        )
    if score is None and data_card is None and not card_issues:
        return None
    return ReferenceCardQuality(
        score=score.overall if score is not None else None,
        dimensions=dict(score.dimensions) if score is not None else {},
        data_quality=data_card,
        issues=card_issues,
    )


def _cap_strings(
    values: list[str],
    limit: int,
    truncated: ReferenceCardTruncation,
    field: str,
) -> list[str]:
    kept = values[:limit]
    setattr(truncated, field, max(len(values) - len(kept), 0))
    return kept


def _truncate(value: str, limit: int, *, word_boundary: bool = False) -> tuple[str, bool]:
    if len(value) <= limit:
        return value, False
    window = value[:limit]
    if word_boundary and not value[limit].isspace():
        space_idx = window.rfind(" ")
        if space_idx >= limit // 2:
            window = window[:space_idx]
    return window.rstrip(" ,;:.，、；：") + "…", True
