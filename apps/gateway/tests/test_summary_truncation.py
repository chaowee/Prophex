from __future__ import annotations

from datetime import datetime, timezone

from prophex_gateway.models.reports import AnalysisReport, QualityIssue, ReportSummary
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.prompt_builder.pop_normalizer import normalize_summary_short
from prophex_gateway.services.report.reference_card import (
    MAX_THESIS_CHARS_EN,
    build_reference_card,
)


def test_summary_cuts_at_last_complete_sentence_within_limit() -> None:
    text = "第一句说完了。" + "后面的内容" * 30
    result = normalize_summary_short(text, "")

    assert result.endswith("。")
    assert len(result) <= 120
    assert "…" not in result


def test_summary_without_a_complete_sentence_marks_the_cut() -> None:
    text = "没有句号的连续文字" * 20
    result = normalize_summary_short(text, "")

    assert result.endswith("…")
    assert len(result) <= 121


def test_missing_summary_falls_back_to_narrative_start_without_a_degradation() -> None:
    narrative = "模型没写摘要，但正文开头有这一句。" + "补充" * 60 + "。下一句。"
    result = normalize_summary_short(None, narrative)

    assert result == "模型没写摘要，但正文开头有这一句。"


def test_missing_summary_does_not_make_the_persona_degraded() -> None:
    validation = PopValidatorService().validate(
        {
            "persona": "Long",
            "analysis": {
                "direction": "long",
                "confidence": 0.5,
                "key_points": [{"point": "正文首句。第二句。", "evidence": "market_facts"}],
                "risks": ["跌破前低"],
            },
            "data_gaps": [],
            "data_sources_used": ["market_facts"],
            "generated_at": "2026-10-24T00:00:00Z",
        }
    )

    assert validation.pop.summary_short == "正文首句。第二句。"
    assert validation.degraded_reason is None


def test_english_summary_respects_280_char_limit_decimal_prices_and_word_boundaries() -> None:
    decimal_prose = (
        "BTC holds 65120.75 while volume confirms buyers at 64800.50. "
        + "Momentum stays constructive across higher timeframes and structure remains intact. " * 4
    )
    cut_sentence = normalize_summary_short(decimal_prose, "", output_language="en-US")
    assert "65120.75" in cut_sentence
    assert cut_sentence.endswith(".")
    assert len(cut_sentence) <= 280
    assert "…" not in cut_sentence

    unpunctuated = " ".join(f"token{i}" for i in range(60))
    cut_word = normalize_summary_short(unpunctuated, "")
    assert cut_word.endswith("…")
    assert 200 < len(cut_word) <= 281
    assert not cut_word[:-1].endswith("token")


def test_reference_card_records_english_output_language_and_word_boundary_truncation() -> None:
    thesis_medium = " ".join(["structure"] * 80)
    assert 600 < len(thesis_medium) < MAX_THESIS_CHARS_EN
    report_medium = AnalysisReport(
        report_id="rpt_en_med",
        task_id="task_en_med",
        symbol="BTCUSDT",
        status="completed",
        output_language="en-US",
        updated_at=datetime(2026, 10, 24, tzinfo=timezone.utc),
        summary=ReportSummary(direction="long", confidence="78%", thesis=thesis_medium),
    )
    card_medium = build_reference_card(report_medium)
    assert card_medium.output_language == "en-US"
    assert card_medium.summary is not None
    assert card_medium.summary.thesis == thesis_medium
    assert card_medium.truncated.thesis is False

    thesis_long = " ".join(f"segment{i}" for i in range(200))
    report_long = report_medium.model_copy(
        update={
            "report_id": "rpt_en_long",
            "summary": ReportSummary(direction="long", confidence="78%", thesis=thesis_long),
            "quality_issues": [
                QualityIssue(
                    type="number_audit",
                    severity="warning",
                    detail=" ".join(f"detail{i}" for i in range(100)),
                    location="summary",
                )
            ],
        }
    )
    card_long = build_reference_card(report_long)
    assert card_long.summary is not None
    assert card_long.truncated.thesis is True
    assert card_long.summary.thesis.endswith("…")
    assert len(card_long.summary.thesis) <= MAX_THESIS_CHARS_EN + 1
    assert card_long.quality is not None
    assert card_long.truncated.issue_detail is True
    assert card_long.quality.issues[0].detail.endswith("…")
