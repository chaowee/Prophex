"""C 的 reference_context 只装 B 自己的有界卡片。

旧形状（summary + bundle + comparison + reference_provenance）已退役：卡片不含 B.reference、
不含 comparison，也没有 reference_edge。这里锁死卡片的载荷槽位与"无卡片就没有这一层"。
"""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, cast

from prophex_gateway.models.prompting import (
    HistoricalReferenceCard,
    PromptBuildResult,
    ReferenceCardSummary,
    ReferenceCardTruncation,
)
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.prompt_builder.sections import format_reference_context_note

_TS = datetime(2026, 8, 13, tzinfo=timezone.utc)


def _card() -> HistoricalReferenceCard:
    return HistoricalReferenceCard(
        report_id="rpt_previous",
        symbol="BTCUSDT",
        status="partial",
        partial_reason="stage_failed",
        failed_stage="evaluator",
        degraded_stages=["evaluator"],
        generated_at=_TS,
        content_scope="current_only",
        summary=ReferenceCardSummary(
            direction="long",
            confidence="45%",
            thesis="上一份报告的结论。",
        ),
        truncated=ReferenceCardTruncation(thesis=True),
    )


def _payload(card: HistoricalReferenceCard | None) -> dict[str, Any] | None:
    prompt = cast(PromptBuildResult, SimpleNamespace(reference_card=card))
    return PromptBuilderService._history_reference_payload(prompt)


def test_the_card_reaches_the_prompt_layer() -> None:
    payload = _payload(_card())

    assert payload is not None
    assert set(payload) == {"history_reference"}
    reference = payload["history_reference"]
    assert reference["report_id"] == "rpt_previous"
    assert reference["content_scope"] == "current_only"
    assert reference["status"] == "partial"
    assert reference["partial_reason"] == "stage_failed"
    assert reference["failed_stage"] == "evaluator"
    assert reference["summary"] == {
        "direction": "long",
        "confidence": "45%",
        "thesis": "上一份报告的结论。",
    }
    assert reference["truncated"]["thesis"] is True
    assert "reference" not in reference
    assert "reference_edge" not in reference
    assert "comparison_summary" not in reference


def test_no_card_produces_no_payload() -> None:
    assert _payload(None) is None


def test_the_payload_carries_exactly_the_card_slots() -> None:
    payload = _payload(_card())
    assert payload is not None
    reference = payload["history_reference"]

    assert set(reference) == {
        "report_id",
        "symbol",
        "output_language",
        "generated_at",
        "status",
        "content_scope",
        "partial_reason",
        "failed_stage",
        "degraded_stages",
        "summary",
        "structured_levels",
        "ruling_state",
        "selected_plan",
        "plan_map",
        "resting_plan",
        "resting_plan_map",
        "prior_plan_outcome",
        "quality",
        "truncated",
    }
    assert set(reference["summary"]) == {"direction", "confidence", "thesis"}
    assert "report_summary" not in reference
    assert "reference_provenance" not in reference
    assert "comparison_summary" not in reference


def test_reference_context_note_explains_the_scope_in_both_languages() -> None:
    current_zh = format_reference_context_note("zh-CN", "current_only")
    unknown_zh = format_reference_context_note("zh-CN", None)
    current_en = format_reference_context_note("en-US", "current_only")
    unknown_en = format_reference_context_note("en-US", None)

    assert "content_scope=current_only" in current_zh
    assert "只写那次分析本身" in current_zh
    assert "按未知处理" in unknown_zh
    assert "content_scope=current_only" in current_en
    assert "current-analysis-only" in current_en
    assert "treat it as unknown" in unknown_en
    for note in (current_zh, unknown_zh, current_en, unknown_en):
        assert "historical_comparison_summary" in note
        assert "report_summary_thesis" in note
