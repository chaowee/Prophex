"""报告正文（`report_digest`）的收敛解析：形状坏掉只影响那一格，不丢整份报告。

`ReportDigest` 是 `extra="forbid"`，而终稿跑完（钱花了）之后只要装配抛错，这一份报告
**一个字都落不了库**（检查点路径的装配在 try 之外，兜底路径的装配也在 try 之外）——
模型在 `report_digest` 里多写一个键，用户看到的就是一段 pydantic 原文。
处置修正为：能读的照读、读不出的**说得出名字**（照 既定纪律）。
"""

from __future__ import annotations

from _report_assembly_helpers import assemble_report

from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.services.prompt_builder.templates import PERSONA_DESCRIPTIONS


def _digest_drops(report: AnalysisReport) -> list[str]:
    return [
        issue.detail for issue in report.quality_issues if issue.type == "digest_sections_dropped"
    ]


def test_an_extra_digest_key_no_longer_kills_the_report() -> None:
    """多写一个键 → 丢掉那个键、其余照读，报告落库，并在质量项里点名。"""
    report = assemble_report(
        {
            "report_summary_thesis": "结论。",
            "report_digest": {
                "market_structure": ["结构第一节。"],
                "technical_summary": ["编造的键。"],
            },
        }
    )

    assert report.digest is not None
    assert report.digest.market_structure == ["结构第一节。"]
    drops = _digest_drops(report)
    assert len(drops) == 1
    assert "technical_summary" in drops[0]
    assert {
        issue.location for issue in report.quality_issues if issue.type == "digest_sections_dropped"
    } == {"digest"}


def test_a_broken_digest_section_is_dropped_and_the_rest_survives() -> None:
    """一章的形状坏 → 只丢那一章：其余照读，理由里点名是哪一章。"""
    report = assemble_report(
        {
            "report_digest": {
                "market_structure": ["结构第一节。"],
                "execution_and_risk": [{"oops": "不是字符串"}],
            },
        }
    )

    assert report.digest is not None
    assert report.digest.market_structure == ["结构第一节。"]
    assert report.digest.execution_and_risk is None
    drops = _digest_drops(report)
    assert len(drops) == 1
    assert "execution_and_risk" in drops[0]


def test_a_wholly_unreadable_digest_becomes_none_with_a_trace() -> None:
    """整格都救不回来 → 正文整格为 None，且不留白：理由照写。"""
    report = assemble_report({"report_digest": {"whatever": 1}})

    assert report.digest is None
    drops = _digest_drops(report)
    assert len(drops) == 1
    assert "whatever" in drops[0]


def test_a_missing_digest_is_not_a_drop() -> None:
    """模型本就没写正文 ≠ 被丢弃：不记质量项（少一节与被丢一节必须分得开）。"""
    report = assemble_report({"report_summary_thesis": "结论。"})

    assert report.digest is None
    assert _digest_drops(report) == []


def test_the_final_reporter_contract_names_the_real_digest_sections() -> None:
    """英文契约点名真实四章键名。"""
    text = PERSONA_DESCRIPTIONS["FinalReporter"]

    assert "technical, sentiment, debate, synthesis" not in text
    assert "market_structure" in text
    assert "execution_and_risk" in text
