from __future__ import annotations

from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.prompt_builder.pop_normalizer import normalize_summary_short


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
