"""报告输入快照：共享紧凑输入、存储 roundtrip、缺失/损坏/删除语义。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from _analysis_orchestrator_harness import (
    START,
    AnalysisHarness,
    StubPersonaRunner,
    reports_for_task,
)

from prophex_gateway.models.chart_objects import ChartAnchor, ChartAssetCreateRequest
from prophex_gateway.models.report_inputs import ReportInputSnapshot
from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.report.report_service import ReportService


def _run_with_one_asset(
    tmp_path: Path,
) -> tuple[AnalysisHarness, AnalysisReport, ReportInputSnapshot]:
    harness = AnalysisHarness(tmp_path, StubPersonaRunner())
    ChartAssetService(harness.storage).create_asset(
        ChartAssetCreateRequest(
            symbol="BTCUSDT",
            kind="horizontal_line",
            anchors=[ChartAnchor(time=START, price="90")],
        )
    )
    task_id = harness.run()
    report = reports_for_task(harness, task_id)[0]
    view = harness.report_service.get_inputs(report.report_id)
    assert view.available and view.snapshot is not None
    return harness, report, view.snapshot


def _retarget(snapshot: ReportInputSnapshot, report: AnalysisReport) -> ReportInputSnapshot:
    return snapshot.model_copy(
        update={
            "report_id": report.report_id,
            "task_id": report.task_id,
            "captured_at": report.updated_at,
        }
    )


@pytest.fixture(scope="module")
def harness_and_snapshot(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[AnalysisReport, ReportInputSnapshot]:
    """一次真链路运行，供存储/删除用例复用；不重复跑分析。"""
    tmp_path = tmp_path_factory.mktemp("report_inputs_fixture")
    _, report, snapshot = _run_with_one_asset(tmp_path)
    return report, snapshot


def test_snapshot_contains_shared_inputs_without_raw_series(tmp_path: Path) -> None:
    harness, report, snapshot = _run_with_one_asset(tmp_path)

    assert snapshot.schema_version == 3
    assert snapshot.report_id == report.report_id
    assert snapshot.task_id == report.task_id
    assert snapshot.timeframe == "1d"
    assert snapshot.reference_timeframes == ["4h"]
    assert snapshot.objective_timeframe == "1w"
    assert snapshot.captured_at == report.updated_at
    assert snapshot.as_of is not None
    assert snapshot.risk_per_trade is not None

    assert [item["kind"] for item in snapshot.chart_content] == ["horizontal_line"]
    assert [item["kind"] for item in snapshot.geometry_readouts] == ["horizontal_line"]
    assert snapshot.fibonacci_readouts == []

    assert snapshot.market_facts.symbol == "BTCUSDT"
    assert snapshot.market_facts.backgrounds
    assert snapshot.technical_facts.price_structure["indicator_mode"] == "preset"
    assert len(snapshot.technical_facts.indicator_readings) == 8
    assert [item["timeframe"] for item in snapshot.reference_timeframe_summaries] == ["4h"]
    assert snapshot.deterministic_analysis.execution_plans is not None
    assert snapshot.market_regime_summary is not None
    assert snapshot.reference_card is None

    payload = json.loads(snapshot.model_dump_json())
    for forbidden in (
        "snapshot",
        "reference_snapshots",
        "objective_snapshot",
        "prior_persona_summaries",
        "full_prompt",
        "raw_provider_output",
        "normalized_payload",
    ):
        assert forbidden not in payload
    # 唯一保留的 OHLCV 是模型实际看到的 5 根派生行，不是完整 K 线序列。
    assert len(payload["market_facts"]["price_action"]["recent_candles"]) == 5
    assert len(json.dumps(payload, ensure_ascii=False)) < 400_000

    with harness.storage.read_connection() as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM report_inputs WHERE report_id = ?", (report.report_id,)
        ).fetchone()[0]
    assert count == 1


def test_snapshot_round_trips_and_can_be_replaced_or_cleared(
    tmp_path: Path, harness_and_snapshot: tuple[AnalysisReport, ReportInputSnapshot]
) -> None:
    report, snapshot = harness_and_snapshot
    storage = SQLiteStorage(tmp_path / "report_inputs_roundtrip.db")
    storage.initialize()
    service = ReportService(storage)
    current = _retarget(snapshot, report)

    service.save(report, inputs=current)
    view = service.get_inputs(report.report_id)
    assert view.available and view.snapshot is not None
    assert view.snapshot.report_id == report.report_id
    assert view.snapshot.chart_content == current.chart_content

    replaced = current.model_copy(update={"chart_content": []})
    service.save(report, inputs=replaced)
    view = service.get_inputs(report.report_id)
    assert view.available and view.snapshot is not None
    assert view.snapshot.chart_content == []

    service.save(report)
    view = service.get_inputs(report.report_id)
    assert view.available is False
    assert view.unavailable_reason == "not_captured"

    service.save(report, inputs=current)
    with storage.write_connection() as connection:
        connection.execute(
            "UPDATE report_inputs SET payload_json = ? WHERE report_id = ?",
            ("{not-json", report.report_id),
        )
        connection.commit()
    view = service.get_inputs(report.report_id)
    assert view.available is False
    assert view.unavailable_reason == "unreadable"


def test_deleting_a_report_deletes_its_input_snapshot(
    tmp_path: Path, harness_and_snapshot: tuple[AnalysisReport, ReportInputSnapshot]
) -> None:
    report, snapshot = harness_and_snapshot
    storage = SQLiteStorage(tmp_path / "report_inputs_delete.db")
    storage.initialize()
    service = ReportService(storage)
    service.save(report, inputs=_retarget(snapshot, report))

    service.delete(report.report_id)

    assert storage.get_report_input(report.report_id) is None
    assert service.get_inputs(report.report_id).unavailable_reason == "not_captured"


def test_historical_v2_report_input_snapshot_with_legacy_core_auxiliary_loads_cleanly(
    tmp_path: Path, harness_and_snapshot: tuple[AnalysisReport, ReportInputSnapshot]
) -> None:
    report, snapshot = harness_and_snapshot
    storage = SQLiteStorage(tmp_path / "report_inputs_legacy_v2.db")
    storage.initialize()
    service = ReportService(storage)
    current = _retarget(snapshot, report)
    service.save(report, inputs=current)

    raw_v2 = json.loads(current.model_dump_json())
    raw_v2["schema_version"] = 2
    raw_v2["technical_facts"] = {
        "core": {"trend_context": {"price": "100"}},
        "auxiliary": {"bollinger": {"mid": "99"}},
    }
    with storage.write_connection() as connection:
        connection.execute(
            "UPDATE report_inputs SET payload_json = ? WHERE report_id = ?",
            (json.dumps(raw_v2), report.report_id),
        )
        connection.commit()

    view = service.get_inputs(report.report_id)
    assert view.available is True
    assert view.snapshot is not None
    assert view.snapshot.schema_version == 2
