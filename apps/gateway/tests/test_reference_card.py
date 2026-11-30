"""C 引用 B 时那张有界卡片的契约。

卡片只读 B 自己：不读 B.reference、不读 digest；facts/thesis/quality/plan 都有上限，
截断由 `truncated` 说破。这里钉的是"卡片里有什么、没有什么、被截断时怎么标记"。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Literal

from prophex_gateway.models.reports import (
    AnalysisReport,
    ExecutionPlan,
    ExecutionPlans,
    PlanMap,
    PlanMapTarget,
    QualityIssue,
    QualityScore,
    ReportDataQuality,
    ReportReference,
    ReportSummary,
    StructuredLevels,
)
from prophex_gateway.services.report.reference_card import (
    MAX_DEGRADED_STAGES,
    MAX_MISSING_SOURCES,
    MAX_PLAN_NOTES,
    MAX_PLAN_TARGETS,
    MAX_QUALITY_ISSUES,
    MAX_THESIS_CHARS,
    build_reference_card,
)

_TS = datetime(2026, 8, 13, tzinfo=timezone.utc)


def _plan(
    plan_id: str = "p1",
    direction: Literal["long", "short"] = "long",
    targets: list[str] | None = None,
    watch_only_reason: str | None = None,
) -> ExecutionPlan:
    return ExecutionPlan(
        direction=direction,
        plan_id=plan_id,
        setup="range_reversion",
        entry_zone="100 - 101",
        entry_price_hint="101",
        invalidation_level="95",
        stop_loss="95",
        targets=targets or ["110", "120"],
        selected_target="110",
        rr="2",
        grade="B",
        status="actionable",
        trigger_price="101",
        trigger_state="waiting",
        watch_only_reason=watch_only_reason,
    )


def _plan_map(
    targets: list[PlanMapTarget] | None = None, notes: list[str] | None = None
) -> PlanMap:
    return PlanMap(
        plan_id="p1",
        direction="long",
        management_timeframe="1d",
        objective_timeframe="1w",
        entry_price="101",
        stop_loss="95",
        targets=targets
        or [
            PlanMapTarget(role="tp1", price="110", source="range_structure"),
            PlanMapTarget(role="tp2", price="120", source="reference_timeframe"),
            PlanMapTarget(role="runner", price="140", source="wide_structure"),
        ],
        alignment="aligned",
        notes=notes or [],
    )


def _report(**overrides: object) -> AnalysisReport:
    base: dict[str, object] = {
        "report_id": "rpt_b",
        "task_id": "task_b",
        "symbol": "BTCUSDT",
        "status": "completed",
        "updated_at": _TS,
        "summary": ReportSummary(direction="long", confidence="62%", thesis="B 自己的结论。"),
        "structured_levels": StructuredLevels(
            observation_zone="100 - 101", invalidation_level="95"
        ),
    }
    base.update(overrides)
    return AnalysisReport.model_validate(base)


def test_card_uses_only_b_own_fields_and_drops_the_reference_edge() -> None:
    report = _report(
        reference=ReportReference(
            report_id="rpt_a",
            comparison_summary="A 的对比摘要。",
        ),
    )

    card = build_reference_card(report)
    dumped = json.dumps(card.model_dump(mode="json"), ensure_ascii=False)

    assert card.report_id == "rpt_b"
    assert card.summary is not None and card.summary.thesis == "B 自己的结论。"
    assert "rpt_a" not in dumped
    assert "A 的对比摘要" not in dumped
    assert "reference" not in dumped
    assert "reference_edge" not in dumped
    assert "comparison_summary" not in dumped


def test_card_carries_the_report_content_scope() -> None:
    current = build_reference_card(_report(content_scope="current_only"))
    unknown = build_reference_card(_report())

    assert current.content_scope == "current_only"
    assert unknown.content_scope is None


def test_card_marks_thesis_truncation() -> None:
    report = _report(
        summary=ReportSummary(
            direction="long", confidence="62%", thesis="题" * (MAX_THESIS_CHARS + 1)
        ),
    )

    card = build_reference_card(report)

    assert card.summary is not None
    assert card.summary.thesis.endswith("…")
    assert card.truncated.thesis is True


def test_card_caps_quality_degraded_and_plan_metadata() -> None:
    issues = [
        QualityIssue(type=f"issue-{index}", severity="info", detail="细节" * 200)
        for index in range(MAX_QUALITY_ISSUES + 2)
    ]
    report = _report(
        status="partial",
        partial_reason="stage_failed",
        failed_stage="evaluator",
        degraded_stages=[f"stage-{index}" for index in range(MAX_DEGRADED_STAGES + 2)],
        quality_score=QualityScore(overall=40, dimensions={"consistency": 30}),
        quality_issues=issues,
        data_quality=ReportDataQuality(
            status="partial",
            missing_sources=[f"source-{index}" for index in range(MAX_MISSING_SOURCES + 2)],
        ),
        execution_plans=ExecutionPlans(
            selected_direction="long",
            selected_plan="p1",
            long_plan=_plan(),
            plan_map=_plan_map(
                targets=[
                    PlanMapTarget(role="tp1", price="110", source="range_structure"),
                    PlanMapTarget(role="tp2", price="120", source="reference_timeframe"),
                    PlanMapTarget(role="runner", price="140", source="wide_structure"),
                    PlanMapTarget(role="tp1", price="150", source="range_structure"),
                    PlanMapTarget(role="tp2", price="160", source="reference_timeframe"),
                ],
                notes=[f"note-{index}" for index in range(MAX_PLAN_NOTES + 2)],
            ),
        ),
    )

    card = build_reference_card(report)

    assert card.status == "partial"
    assert card.partial_reason == "stage_failed"
    assert card.failed_stage == "evaluator"
    assert len(card.degraded_stages) == MAX_DEGRADED_STAGES
    assert card.truncated.degraded_stages == 2
    assert card.quality is not None
    assert card.quality.score == 40
    assert len(card.quality.issues) == MAX_QUALITY_ISSUES
    assert card.truncated.quality_issues == 2
    assert card.truncated.issue_detail is True
    assert card.quality.data_quality is not None
    assert len(card.quality.data_quality.missing_sources) == MAX_MISSING_SOURCES
    assert card.truncated.missing_sources == 2
    assert card.plan_map is not None
    assert len(card.plan_map.targets) == MAX_PLAN_TARGETS
    assert card.truncated.plan_targets == 2
    assert len(card.plan_map.notes) == MAX_PLAN_NOTES
    assert card.truncated.plan_notes == 2


def test_selected_plan_uses_the_slot_and_plan_map_not_the_candidate_menu() -> None:
    report = _report(
        execution_plans=ExecutionPlans(
            selected_direction="long",
            selected_plan="p1",
            long_plan=_plan("p1", "long", ["110", "120"]),
            candidates=[_plan("candidate-1", "long"), _plan("candidate-2", "short")],
            plan_map=_plan_map(),
        ),
    )

    card = build_reference_card(report)

    assert card.selected_plan is not None
    assert card.selected_plan.plan_id == "p1"
    assert card.selected_plan.targets == []
    assert card.plan_map is not None
    assert [target.role for target in card.plan_map.targets] == ["tp1", "tp2", "runner"]
    dumped = json.dumps(card.model_dump(mode="json"), ensure_ascii=False)
    assert "current_price" not in dumped
    assert "current_rr" not in dumped
    assert "current_grade" not in dumped


def test_no_plan_map_falls_back_to_the_flat_target_ladder() -> None:
    report = _report(
        execution_plans=ExecutionPlans(
            selected_direction="long",
            selected_plan="p1",
            long_plan=_plan("p1", "long", ["110", "120", "130", "140"]),
        ),
    )

    card = build_reference_card(report)

    assert card.selected_plan is not None
    assert card.selected_plan.targets == ["110", "120", "130"]
    assert card.truncated.plan_targets == 1
    assert card.plan_map is None


def test_old_report_without_summary_plan_or_quality_keeps_nulls() -> None:
    report = _report(summary=None, structured_levels=None)

    card = build_reference_card(report)

    assert card.summary is None
    assert card.structured_levels is None
    assert card.selected_plan is None
    assert card.plan_map is None
    assert card.quality is None
    dumped = json.dumps(card.model_dump(mode="json"), ensure_ascii=False)
    assert "未评估" not in dumped
    assert "旧版报告无可用摘要" not in dumped


def test_quality_issues_sort_by_severity_before_the_cap() -> None:
    report = _report(
        quality_issues=[
            QualityIssue(type="info", severity="info", detail="info"),
            QualityIssue(type="warning", severity="warning", detail="warning"),
            QualityIssue(type="error", severity="error", detail="error"),
        ],
    )

    card = build_reference_card(report)

    assert card.quality is not None
    assert [issue.type for issue in card.quality.issues] == ["error", "warning", "info"]


def test_resting_watch_ruling_preserves_resting_plan_without_faking_selected_plan() -> None:
    report = _report(
        execution_plans=ExecutionPlans(
            selected_direction="neutral",
            ruling_state="resting_watch",
            selected_plan=None,
            plan_map=None,
            resting_plan_id="short_resting",
            resting_plan_map=_plan_map().model_copy(
                update={"plan_id": "short_resting", "direction": "short"}
            ),
            candidates=[_plan("short_resting", "short", ["61956.30"])],
        ),
    )

    card = build_reference_card(report)

    assert card.ruling_state == "resting_watch"
    assert card.selected_plan is None
    assert card.plan_map is None
    assert card.resting_plan is not None
    assert card.resting_plan.plan_id == "short_resting"
    assert card.resting_plan_map is not None
    assert card.resting_plan_map.plan_id == "short_resting"
