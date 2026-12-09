"""英文报告的确定性文字（质量项、溯源兜底、事实兜底、数值审计）。

模型正文不在这一层翻译；但只要句子是网关自己写的，英文报告里就不该出现中文。
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from _report_assembly_helpers import assemble_report, final_result

from prophex_gateway.models.prompting import (
    DeterministicAnalysisBundle,
    EvaluatorIssue,
    PersonaPop,
    PersonaPopAnalysis,
    PromptBuildResult,
    SentimentAssessmentBlock,
    TechnicalAssessmentBlock,
)
from prophex_gateway.models.report_provenance import (
    ReportCanvasEvidence,
    ReportCanvasEvidenceEntry,
    ReportInputProvenance,
)
from prophex_gateway.models.reports import ExecutionPlan, ExecutionPlans, StructuredLevels
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    IndicatorSpec,
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    TechnicalFacts,
)
from prophex_gateway.services.analysis.pop_persona_validation import (
    validate_persona_specific_fields,
)
from prophex_gateway.services.analysis.workflow_helpers import _defect_location_root
from prophex_gateway.services.deterministic.price_volume import build_price_action
from prophex_gateway.services.report.price_ladder import build_price_ladder
from prophex_gateway.services.report.report_number_audit import audit_report_numbers
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService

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


def _synthetic_candles(count: int = 240) -> list[MarketSnapshotCandle]:
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    candles: list[MarketSnapshotCandle] = []
    price = 100.0
    for i in range(count):
        drift = 0.25 if i % 7 else -0.6
        open_p = price
        close_p = max(10.0, price + drift)
        high_p = max(open_p, close_p) + 0.8
        low_p = min(open_p, close_p) - 0.7
        candles.append(
            MarketSnapshotCandle(
                ts=start + timedelta(hours=i),
                open=f"{open_p:.2f}",
                high=f"{high_p:.2f}",
                low=f"{low_p:.2f}",
                close=f"{close_p:.2f}",
                volume=f"{1000 + (i % 9) * 150:.2f}",
            )
        )
        price = close_p
    return candles


def test_english_technical_price_action_ladder_and_assembler_have_no_chinese() -> None:
    snapshot = MarketAnalysisSnapshot(
        symbol="BTCUSDT", timeframe="1h", candles=_synthetic_candles()
    )
    specs = [
        IndicatorSpec(type="ema", params=[20, 50, 200]),
        IndicatorSpec(type="rsi", params=[14]),
        IndicatorSpec(type="dmi", params=[14, 14]),
        IndicatorSpec(type="boll", params=[20, 2]),
        IndicatorSpec(type="macd", params=[12, 26, 9]),
        IndicatorSpec(type="superTrend", params=[10, 3]),
        IndicatorSpec(type="ichimoku", params=[9, 26, 52]),
        IndicatorSpec(type="cvd", params=[]),
    ]
    facts = TechnicalAnalysisService().compute(snapshot, indicators=specs, output_language="en-US")
    assert facts.structure_context is not None
    assert _CJK.findall(facts.structure_context.state) == []
    for reading in facts.indicator_readings:
        assert _CJK.findall(reading.summary) == [], reading.summary

    price_action = build_price_action(snapshot, output_language="en-US")
    narrative = str(price_action.get("narrative") or "")
    assert narrative
    assert _CJK.findall(narrative) == []

    ladder = build_price_ladder(
        live_price="140.00",
        execution_plans=ExecutionPlans(
            ruling_state="resting_watch",
            resting_plan_id="long_watch",
            candidates=[
                ExecutionPlan(
                    plan_id="long_watch",
                    direction="long",
                    entry_zone="134.00 - 136.00",
                    entry_price_hint="135.00",
                    stop_loss="130.00",
                    targets=["145.00"],
                    rr="2.00",
                    grade="B",
                    status="watch_only",
                )
            ],
        ),
        structured_levels=StructuredLevels(
            observation_zone="132.00 - 135.00",
            invalidation_level="128.00",
        ),
        provenance=ReportInputProvenance(
            primary_timeframe="1h",
            canvas_evidence=ReportCanvasEvidence(
                entries=[
                    ReportCanvasEvidenceEntry(
                        asset_id="a1",
                        kind="ray",
                        readout="geometry",
                        readout_status="ok",
                        note="Demand shelf · proj 129.00",
                        reference_price="133.50",
                    )
                ]
            ),
        ),
        output_language="en-US",
    )
    hints = [item.label_hint or "" for item in ladder]
    assert "System structure" in hints
    assert all(not _CJK.findall(h) for h in hints), hints
    assert all("proj" not in h.lower() for h in hints), hints

    deriv = DerivativeMarketContext(
        symbol="BTCUSDT",
        collected_at=datetime(2026, 10, 24, tzinfo=timezone.utc),
        funding_rate="0.0001",
        premium_index="0.0005",
        sentiment_evidence=["旧中文证据"],
    )
    report = assemble_report(
        {
            "report_summary_thesis": (
                "Price respects 9be47f5a-e9c9-48d2-a932-cf85e24e4269 . Structure stays intact."
            )
        },
        derivatives_context=deriv,
        output_language="en-US",
    )
    assert report.summary is not None
    assert "9be47f5a" not in report.summary.thesis
    assert " ." not in report.summary.thesis
    assert report.derivatives_context is not None
    assert report.derivatives_context.sentiment_evidence
    assert all(not _CJK.findall(line) for line in report.derivatives_context.sentiment_evidence)


def test_negated_evaluator_info_is_not_fatal_and_location_root_splits_commas() -> None:
    pop = PersonaPop(
        persona="Evaluator",
        analysis=PersonaPopAnalysis(direction="long", confidence=0.8),
        consistency=0.85,
        data_accuracy=0.85,
        actionability=0.8,
        overall_score=0.83,
        is_passed=True,
        evaluation_summary="Verified against upstream data.",
        issues=[
            EvaluatorIssue(
                severity="info",
                location="summary",
                detail="No unauthorized reference or untraceable numbers detected.",
            )
        ],
        generated_at=datetime(2026, 10, 24, tzinfo=timezone.utc),
    )
    degraded: list[str] = []
    validate_persona_specific_fields(pop, degraded)
    assert degraded == []

    fatal_pop = pop.model_copy(
        update={
            "issues": [
                EvaluatorIssue(
                    issue_type="unauthorized_reference",
                    severity="warning",
                    location="summary",
                    detail="Cited an unauthorized prior report.",
                )
            ]
        }
    )
    fatal_degraded: list[str] = []
    validate_persona_specific_fields(fatal_pop, fatal_degraded)
    assert fatal_degraded == ["unauthorized_reference:summary"]

    assert (
        _defect_location_root("evidence_untraceable:FinalReporter.report_digest, execution_plans")
        == "FinalReporter"
    )
    assert _defect_location_root("unauthorized_reference:digest.summary、other") == "digest"
