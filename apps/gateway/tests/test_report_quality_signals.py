from __future__ import annotations

from _report_assembly_helpers import assemble_report, final_result

from prophex_gateway.contracts.generated import (
    TradeBias,
)
from prophex_gateway.models.prompting import DeterministicAnalysisBundle, TechnicalAssessmentBlock
from prophex_gateway.models.reports import (
    ExecutionPlans,
    StructuredLevels,
)
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService


def _bundle(direction: TradeBias) -> DeterministicAnalysisBundle:
    return DeterministicAnalysisBundle.model_construct(
        technical_assessment=TechnicalAssessmentBlock.model_construct(),
        structured_levels=StructuredLevels(),
        execution_plans=ExecutionPlans(selected_direction=direction),
    )


def test_a_report_without_final_or_deterministic_has_no_summary() -> None:
    report = ReportAssemblerService().assemble(
        task_id="task_report_assembly",
        symbol="BTCUSDT",
        status="completed",
        persona_results=[],
        deterministic_analysis=None,
        derivatives_context=None,
        technical_facts=None,
        reference_report_id=None,
        output_language="zh-CN",
    )
    assert report.summary is None


def test_an_invalid_confidence_is_not_printed_as_zero_percent() -> None:
    report = assemble_report(
        {"report_summary_thesis": "结论句。"},
        final=final_result(
            {"report_summary_thesis": "结论句。"},
            confidence=0.0,
            degraded_reason="invalid_confidence",
        ),
    )
    assert report.summary is not None
    assert report.summary.confidence == "未评估"


def test_a_direction_conflict_with_the_system_plan_is_visible() -> None:
    report = assemble_report(
        {"report_summary_thesis": "结论句。"},
        deterministic_analysis=_bundle("short"),
    )
    assert report.summary is not None
    assert report.summary.direction == "long"
    assert any(issue.type == "direction_conflict" for issue in report.quality_issues)


def test_an_aligned_direction_does_not_add_a_conflict_issue() -> None:
    report = assemble_report(
        {"report_summary_thesis": "结论句。"},
        deterministic_analysis=_bundle("long"),
    )
    assert not any(issue.type == "direction_conflict" for issue in report.quality_issues)
