"""报告列表与保留策略：列表口径、坏载荷跳过、被引用的报告不被清理。"""

from __future__ import annotations

from pathlib import Path

import pytest

from prophex_gateway.models.reports import AnalysisReport, ReportReference
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.report.report_service import ReportService


def test_report_list_skips_malformed_payloads_and_reports_decodable_total(
    tmp_path: Path,
) -> None:
    # `total` 与列表**同源**（DR-7a 已被推翻）：坏载荷行既不进列表也不进计数。
    # 旧口径让 total 走一条独立 SQL COUNT，于是"共 3 份"与"翻不出第 3 份"能同时成立——
    # 数量与列表静默差一格，而两侧各自的测试都还是绿的。
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    reports = ReportService(storage)
    first = AnalysisReport(
        report_id="rpt_valid_first",
        task_id="task_valid_first",
        symbol="BTCUSDT",
        status="completed",
    )
    second = AnalysisReport(
        report_id="rpt_valid_second",
        task_id="task_valid_second",
        symbol="BTCUSDT",
        status="completed",
    )
    reports.save(first)
    storage.upsert_report_payload(
        report_id="rpt_invalid",
        task_id="task_invalid",
        symbol="BTCUSDT",
        status="completed",
        payload_json="{",
    )
    reports.save(second)

    items, total = reports.list(symbol="BTCUSDT", limit=1, offset=1)
    assert total == 2, "total 必须只数解得出来的行——坏载荷既翻不出来也不该被算进总数"
    assert [item.report_id for item in items] == [first.report_id]


def test_report_retention_preserves_reports_referenced_by_later_reports(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    reports = ReportService(storage)
    referenced = AnalysisReport(
        report_id="rpt_reference",
        task_id="task_reference",
        symbol="BTCUSDT",
        status="completed",
    )
    reports.save(referenced)
    reports.save(
        AnalysisReport(
            report_id="rpt_follow_up",
            task_id="task_follow_up",
            symbol="BTCUSDT",
            status="completed",
            reference=ReportReference(report_id=referenced.report_id),
        )
    )

    storage.delete_report_and_history(referenced.report_id)

    assert reports.get(referenced.report_id).report_id == referenced.report_id


def test_storage_delete_removes_the_input_snapshot(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    reports = ReportService(storage)
    report = AnalysisReport(
        report_id="rpt_inputs_delete",
        task_id="task_inputs_delete",
        symbol="BTCUSDT",
        status="completed",
    )
    reports.save(report)
    with storage.write_connection() as connection:
        connection.execute(
            "INSERT INTO report_inputs (report_id, symbol, payload_json, created_at, updated_at)"
            " VALUES ('rpt_inputs_delete', 'BTCUSDT', '{}',"
            " '2026-08-05T00:00:00+00:00', '2026-08-05T00:00:00+00:00')"
        )
        connection.commit()

    storage.delete_report_and_history(report.report_id)

    assert storage.get_report_input(report.report_id) is None


def test_report_list_reads_the_payloads_once_and_totals_from_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`total` 与分页来自**同一趟**轻量投影查询，且不读取全表完整 `payload_json`。"""
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    reports = ReportService(storage)
    for index in range(3):
        reports.save(
            AnalysisReport(
                report_id=f"rpt_{index}",
                task_id=f"task_{index}",
                symbol="BTCUSDT",
                status="completed",
            )
        )

    calls: list[str] = []
    original_page = storage.list_report_page

    def spy_page(
        *, limit: int, offset: int, symbol: str | None = None
    ) -> tuple[list[tuple[str, str]], int]:
        calls.append("list_report_page")
        return original_page(limit=limit, offset=offset, symbol=symbol)

    monkeypatch.setattr(storage, "list_report_page", spy_page)
    items, total = reports.list(symbol="BTCUSDT", limit=2, offset=0)

    assert total == 3
    assert len(items) == 2
    assert calls == ["list_report_page"], f"分页列表应只走单趟投影查询，实际调用 {calls}"
    assert not hasattr(storage, "list_report_payloads")
    assert not hasattr(reports, "list_reports")
    assert not hasattr(storage, "count_report_payloads"), (
        "total 的独立 COUNT 仍被禁止；总数与分页共享同一 WHERE summary_json IS NOT NULL 窗口。"
    )
