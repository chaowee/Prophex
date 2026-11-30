"""英文报告的确定性文字（质量项、溯源兜底、事实兜底、数值审计）。

模型正文不在这一层翻译；但只要句子是网关自己写的，英文报告里就不该出现中文。
"""

from __future__ import annotations

import re

from _report_assembly_helpers import assemble_report, final_result

from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    PromptBuildResult,
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.reports import ExecutionPlan, ExecutionPlans
from prophex_gateway.models.technical import TechnicalFacts
from prophex_gateway.services.report.report_number_audit import audit_report_numbers

_CJK = re.compile(r"[\u4e00-\u9fff]")

_LONG_PLAN = ExecutionPlan(
    direction="long",
    entry_zone="80095.90 - 81233.94",
    entry_price_hint="81233.9427",
    stop_loss="79413.0744",
    invalidation_level="79413.0744",
    targets=["86247.0573"],
    rr="2.75",
    grade="A",
    status="actionable",
    current_price="82282.80",
)


def _deterministic_with_downgraded_plan() -> DeterministicAnalysisBundle:
    return DeterministicAnalysisBundle.model_construct(
        technical_assessment=TechnicalAssessmentBlock.model_construct(
            trend_bias="neutral",
            momentum_bias="bullish",
            data_quality="high",
        ),
        sentiment_assessment=SentimentAssessmentBlock.model_construct(
            flow_confirmation="confirmed_buying",
            crowding_longs_risk="unknown",
            crowding_shorts_risk="unknown",
        ),
        execution_plans=ExecutionPlans(selected_direction="long", long_plan=_LONG_PLAN),
    )


def test_english_report_deterministic_fields_contain_no_chinese() -> None:
    payload: dict[str, object] = {
        "report_summary_thesis": "Target 999",
        "report_digest": {
            "market_structure": ["**A** **B** **C**"],
            "bogus": 1,
        },
        "reference_report_id": "rpt_prior",
    }
    final = final_result(payload, direction="short")
    final.prompt = PromptBuildResult.model_construct(full_prompt="price 100.00")

    report = assemble_report(
        payload,
        final=final,
        deterministic_analysis=_deterministic_with_downgraded_plan(),
        technical_facts=TechnicalFacts.model_construct(multi_window_structure=[]),
        reference_report_id="rpt_prior",
        output_language="en-US",
    )

    details = "\n".join(issue.detail for issue in report.quality_issues)
    assert _CJK.findall(details) == [], details
    deterministic_text = "\n".join(
        [
            details,
            (report.reference.comparison_summary or "") if report.reference else "",
        ]
    )
    assert _CJK.findall(deterministic_text) == [], deterministic_text

    assert "The model conclusion is short" in details
    assert "emphasis budget" in details
    assert "could not be read in" in details
    assert "The long plan's grade" in details
    assert report.reference is not None
    assert report.reference.comparison_summary == "No historical comparison summary was generated."


def test_english_number_audit_names_the_location_in_english() -> None:
    findings = audit_report_numbers(
        payload={"report_summary_thesis": "Target 120.00"},
        source_text="price 100.00",
        language="en-US",
    )

    assert [(item.number, item.where) for item in findings] == [("120.00", "Analysis conclusion")]


def test_a_missing_thesis_is_reported_in_english() -> None:
    report = assemble_report(
        {"report_summary_thesis": ""},
        output_language="en-US",
    )

    issues = [issue for issue in report.quality_issues if issue.type == "report_thesis_missing"]
    assert len(issues) == 1
    assert _CJK.findall(issues[0].detail) == []
