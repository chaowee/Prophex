"""引用报告的对比摘要必须从契约真正放它的地方取。

FinalReporter 的契约把 `historical_comparison_summary` 嵌在 `report_digest` **里面**
（见 `prompt_builder/templates.py`），而 `ReportAssemblerService._reference` 一度读的是 payload
**顶层**那一个键——它从不存在，于是那句兜底文案「未生成历史对比摘要。」会在
**模型确实写了对比**的报告上显示，而同一份报告的 digest 里就摆着那段正文。
"""

from __future__ import annotations

from _report_assembly_helpers import assemble_report

from prophex_gateway.models.reports import ReportDigest
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService


def _digest_with(comparison: str | None) -> ReportDigest:
    return ReportDigest.model_validate({"historical_comparison_summary": comparison})


def test_reference_reads_the_comparison_summary_from_the_digest_not_the_top_level() -> None:
    reference = ReportAssemblerService._reference(
        "rpt_old", _digest_with("上一份的方向被延续，但关键位已失效。")
    )
    assert reference is not None
    assert reference.report_id == "rpt_old"
    assert reference.comparison_summary == "上一份的方向被延续，但关键位已失效。"


def test_a_missing_comparison_still_says_so_instead_of_passing_null_through() -> None:
    # 反方向也要钉住：digest 里确实是 null 时，那句"没生成"是诚实的兜底，不是 bug。
    reference = ReportAssemblerService._reference("rpt_old", _digest_with(None))
    assert reference is not None
    assert reference.comparison_summary == "未生成历史对比摘要。"


def test_no_reference_id_means_no_reference_block() -> None:
    assert ReportAssemblerService._reference(None, None) is None
    assert ReportAssemblerService._reference("   ", _digest_with("不应生效")) is None


def test_unvalidated_model_payload_reference_report_id_is_rejected() -> None:
    report = assemble_report(
        {
            "reference_report_id": "rpt_model_invented",
            "report_digest": {"historical_comparison_summary": "自报引用"},
        },
        reference_report_id=None,
    )
    assert report.reference is None


def test_the_top_level_key_is_no_longer_a_source() -> None:
    report = assemble_report(
        {
            "historical_comparison_summary": "顶层的、契约外的来源",
        },
        reference_report_id="rpt_old",
    )
    assert report.reference is not None
    assert report.reference.report_id == "rpt_old"
    assert report.reference.comparison_summary == "未生成历史对比摘要。"
