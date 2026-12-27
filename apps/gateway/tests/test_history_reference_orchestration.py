"""结构单跳：C 引用 B 时只加载 B，B 引用过 A 不等于 C 能拿到 A。

A→B→C 的三份报告都真落库；C 的请求只指 B。断言两件事：
1. 每个 persona 的 prompt 里有 B 自己的摘要/事实，没有 A 的 report_id / thesis / facts / 对比；
2. C 的运行过程里 `report_service.get` 从未请求 A。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from _analysis_orchestrator_harness import (
    AnalysisHarness,
    StubPersonaRunner,
    reports_for_task,
)

from prophex_gateway.contracts.generated import (
    ReportContentScope,
)
from prophex_gateway.models.reports import (
    AnalysisReport,
    ReportReference,
    ReportSummary,
)
from prophex_gateway.services.report.report_service import ReportService


def _report(
    report_id: str,
    task_id: str,
    *,
    thesis: str,
    reference: ReportReference | None = None,
    content_scope: ReportContentScope | None = None,
) -> AnalysisReport:
    return AnalysisReport(
        report_id=report_id,
        task_id=task_id,
        symbol="BTCUSDT",
        status="completed",
        content_scope=content_scope,
        summary=ReportSummary(direction="long", confidence="62%", thesis=thesis),
        reference=reference,
    )


def test_c_never_loads_the_report_b_itself_referenced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness = AnalysisHarness(tmp_path, StubPersonaRunner())
    harness.report_service.save(
        _report(
            "rpt_hop_a",
            "task_hop_a",
            thesis="A_THESIS_UNIQUE",
        )
    )
    harness.report_service.save(
        _report(
            "rpt_hop_b",
            "task_hop_b",
            thesis="B_THESIS_UNIQUE",
            reference=ReportReference(
                report_id="rpt_hop_a",
                comparison_summary="A_COMPARISON_UNIQUE",
            ),
            content_scope="current_only",
        )
    )

    loaded: list[str] = []
    original_get = ReportService.get

    def recording_get(service: ReportService, report_id: str) -> AnalysisReport:
        loaded.append(report_id)
        return original_get(service, report_id)

    monkeypatch.setattr(ReportService, "get", recording_get)

    request = harness.request().model_copy(update={"reference_report_id": "rpt_hop_b"})
    task_id = harness.task_service.create_task(request).task_id
    harness.orchestrator.execute(harness.task_service, task_id)

    prompts = harness.runner.prompts
    assert prompts
    for prompt in prompts:
        assert "B_THESIS_UNIQUE" in prompt
        assert "A_THESIS_UNIQUE" not in prompt
        assert "A_COMPARISON_UNIQUE" not in prompt
        assert "rpt_hop_a" not in prompt
        assert "current_only" in prompt

    assert "rpt_hop_b" in loaded
    assert "rpt_hop_a" not in loaded

    report = reports_for_task(harness, task_id)[0]
    assert report.reference is not None
    assert report.reference.report_id == "rpt_hop_b"

    inputs = harness.report_service.get_inputs(report.report_id)
    assert inputs.available and inputs.snapshot is not None
    assert inputs.snapshot.reference_card is not None
    assert inputs.snapshot.reference_card.report_id == "rpt_hop_b"
    assert inputs.snapshot.reference_card.content_scope == "current_only"
