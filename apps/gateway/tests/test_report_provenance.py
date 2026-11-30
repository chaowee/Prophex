from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from prophex_gateway.models.report_provenance import ReportInputProvenance
from prophex_gateway.models.reports import AnalysisReport
from prophex_gateway.services.analysis.orchestrator_finalizer import AnalysisReportFinalizer
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.report.report_assembler_service import ReportAssemblerService
from prophex_gateway.services.report.report_provenance import build_input_provenance
from prophex_gateway.services.report.structure_account import build_chart_content_account


def _request() -> Any:
    return SimpleNamespace(
        timeframe="1d",
        reference_timeframes=["1w", "4h", "1h"],
    )


def _context() -> Any:
    return SimpleNamespace(
        chart_content=[{"asset_id": "a1"}, {"asset_id": "a2"}],
        derivatives_context=SimpleNamespace(
            sentiment_collection_status="unavailable",
            sentiment_missing_sources=["funding", "oi_stats"],
            sentiment_wait_ms=60016,
        ),
        backgrounds=[
            SimpleNamespace(
                timeframe="1d",
                roles=["analysis_main"],
                as_of="2026-10-22T00:00:00Z",
                data_source="live",
            ),
            SimpleNamespace(
                timeframe="1h",
                roles=["analysis_reference"],
                as_of="2026-10-22T00:00:00Z",
                data_source="live",
            ),
        ],
    )


def _persona_result(stage_id: str, reason: str | None) -> Any:
    return SimpleNamespace(
        prompt=SimpleNamespace(metadata={"stage_id": stage_id}),
        validation=SimpleNamespace(degraded_reason=reason),
        runtime_degraded_reason=None,
    )


def test_chart_content_account_counts_manual_assets() -> None:
    account = build_chart_content_account(_context().chart_content)

    assert account.total == 2


def test_provenance_records_chart_content_and_both_degradation_kinds() -> None:
    provenance = build_input_provenance(
        _request(),
        _context(),
        [_persona_result("short_round_1", "missing_sections")],
        ["short_round_1"],
    )

    assert provenance.primary_timeframe == "1d"
    assert provenance.reference_timeframes == ["1w", "4h", "1h"]
    assert provenance.chart_content.total == 2

    input_degradations = [item for item in provenance.degradations if item.kind == "input"]
    content_degradations = [item for item in provenance.degradations if item.kind == "content"]
    assert {item.reason for item in input_degradations} == {"market_derivatives_partial"}
    derivatives = next(
        item for item in input_degradations if item.reason == "market_derivatives_partial"
    )
    assert derivatives.missing_sources == 2
    assert derivatives.wait_ms == 60016
    assert len(input_degradations) == 1
    assert len(content_degradations) == 1
    assert content_degradations[0].stage_id == "short_round_1"
    assert content_degradations[0].reason == "missing_sections"


def test_content_stage_without_a_result_keeps_the_reason_unrecorded() -> None:
    provenance = build_input_provenance(
        _request(),
        _context(),
        [],
        ["long_round_1"],
    )

    content = [item for item in provenance.degradations if item.kind == "content"]
    assert [(item.stage_id, item.reason) for item in content] == [("long_round_1", None)]


def test_canvas_evidence_records_readout_status_and_explicit_citations() -> None:
    context = _context()
    context.chart_content = [
        {
            "asset_id": "a1",
            "kind": "trend_line",
            "anchors": [{"time": "2026-10-01T00:00:00Z", "price": "100"}],
            "note": "压不动的位置",
        },
        {"asset_id": "a2", "kind": "fibonacci_retracement", "anchors": []},
    ]
    context.geometry_readouts = [
        {
            "asset_id": "a1",
            "readout_status": "ok",
            "projected": True,
            "time_span_collapsed": False,
            "values": {
                "domain": "segment",
                "line_price": "105",
                "distance_pct": 1.09,
                "side": "above",
            },
        }
    ]
    context.fibonacci_readouts = [
        {
            "asset_id": "a2",
            "readout_status": "ok",
            "projected": False,
            "time_span_collapsed": False,
            "nearest": {
                "ratio": "0.382",
                "price": "101",
                "distance_pct": 1.38,
                "direction": "below",
            },
        }
    ]
    long_result: Any = SimpleNamespace(
        persona="Long",
        prompt=SimpleNamespace(metadata={"stage_id": "long_round_1"}),
        validation=SimpleNamespace(
            degraded_reason=None,
            pop=SimpleNamespace(
                analysis=SimpleNamespace(
                    cited_asset_ids=["a2"],
                    key_points=[
                        SimpleNamespace(evidence="fibonacci_readouts asset_id=a2 ratio=0.382")
                    ],
                )
            ),
        ),
        runtime_degraded_reason=None,
    )

    provenance = build_input_provenance(_request(), context, [long_result])

    entries = {entry.asset_id: entry for entry in provenance.canvas_evidence.entries}
    assert entries["a1"].readout == "geometry"
    assert entries["a1"].projected is True
    assert entries["a1"].anchor_count == 1
    assert entries["a1"].note == "压不动的位置"
    assert entries["a1"].readout_summary == "线价 105 · 距现价 1.09% · 现价在线上方"
    assert entries["a1"].citations == []
    assert entries["a2"].readout == "fibonacci"
    assert entries["a2"].anchor_count == 0
    assert entries["a2"].readout_summary == "最近 0.382 档 101 · 距现价 1.38% · 现价在线下方"
    assert [(item.persona, item.via) for item in entries["a2"].citations] == [
        ("Long", ["structured", "evidence"])
    ]
    assert provenance.canvas_evidence.uncited_asset_ids == ["a1"]


def test_canvas_account_lists_every_asset_and_never_invents_a_summary() -> None:
    """所有手画资产都进账；无几何读数与读数不可用只给状态，不编一句话。"""
    context = _context()
    context.chart_content = [
        {
            "asset_id": "a1",
            "kind": "text",
            "anchors": [{"time": "2026-10-01T00:00:00Z", "price": "100"}],
            "note": "这里是一段标注",
        },
        {"asset_id": "a2", "kind": "trend_line", "anchors": []},
    ]
    context.geometry_readouts = [
        {
            "asset_id": "a2",
            "readout_status": "unavailable",
            "unavailable_reason": "segment_not_started",
            "values": {},
        }
    ]
    context.fibonacci_readouts = []

    provenance = build_input_provenance(_request(), context, [])

    entries = {entry.asset_id: entry for entry in provenance.canvas_evidence.entries}
    assert entries["a1"].readout == "none"
    assert entries["a1"].readout_summary is None
    assert entries["a1"].note == "这里是一段标注"
    assert entries["a1"].anchor_count == 1
    assert entries["a2"].readout_status == "unavailable"
    assert entries["a2"].unavailable_reason == "segment_not_started"
    assert entries["a2"].readout_summary is None


def test_old_report_without_provenance_still_loads() -> None:
    report = AnalysisReport.model_validate(
        {
            "report_id": "r1",
            "task_id": "t1",
            "symbol": "BTCUSDT",
            "status": "completed",
        }
    )

    assert report.provenance is None


def test_finalizer_forwards_provenance_into_the_assembler() -> None:
    captured: dict[str, Any] = {}

    def assemble(**kwargs: object) -> object:
        captured.update(kwargs)
        return object()

    finalizer = AnalysisReportFinalizer(
        report_service=cast(Any, SimpleNamespace()),
        report_assembler_service=cast(ReportAssemblerService, SimpleNamespace(assemble=assemble)),
        pop_validator_service=cast(
            PopValidatorService,
            SimpleNamespace(compute_quality_score=lambda _: None),
        ),
    )
    request: Any = SimpleNamespace(
        symbol="BTCUSDT",
        output_language="zh-CN",
        timeframe="1d",
        reference_timeframes=["1w", "4h", "1h"],
        reference_report_id=None,
    )
    context = _context()
    context.final_position_result = None
    context.deterministic_analysis = object()

    finalizer.assemble_from_context(
        request,
        "task-1",
        [],
        context,
        "completed",
        "report-1",
        degraded_stages=["short_round_1"],
    )

    provenance = cast(ReportInputProvenance, captured["provenance"])
    assert provenance.primary_timeframe == "1d"
    assert provenance.chart_content.total == 2
    assert {item.kind for item in provenance.degradations} == {"input", "content"}


def test_provenance_consumes_structured_stage_degradations_for_input_and_failed_personas() -> None:
    provenance = build_input_provenance(
        _request(),
        _context(),
        [],
        ["position", "sentiment"],
        stage_degradations={
            "position": ("input", "position_risk_missing"),
            "sentiment": ("content", "provider_timeout"),
        },
    )

    by_stage = {item.stage_id: (item.kind, item.reason) for item in provenance.degradations}
    assert by_stage["position"] == ("input", "position_risk_missing")
    assert by_stage["sentiment"] == ("content", "provider_timeout")


def test_provenance_distinguishes_unrecorded_empty_and_populated_recognized_structures() -> None:
    unrecorded = build_input_provenance(_request(), _context(), [])
    assert unrecorded.recognized_structures is None

    empty_context = _context()
    empty_context.recognized_structures = []
    empty_prov = build_input_provenance(_request(), empty_context, [])
    assert empty_prov.recognized_structures == []

    populated_context = _context()
    populated_context.recognized_structures = [
        {
            "item_id": "rec_double_bottom",
            "category": "classic",
            "family": "double_bottom",
            "direction": "bullish",
            "state": "confirmed",
            "title": "双底颈线突破",
            "freshness_label": "2 根前确认",
            "bars_ago": 2,
            "score": 0.86,
            "reference_price": "98500",
            "confluence_note": "与 20 根支撑带共振",
        }
    ]
    populated_prov = build_input_provenance(_request(), populated_context, [])
    assert populated_prov.recognized_structures is not None
    assert len(populated_prov.recognized_structures) == 1
    entry = populated_prov.recognized_structures[0]
    assert entry.item_id == "rec_double_bottom"
    assert entry.title == "双底颈线突破"
    assert entry.reference_price == "98500"
    assert entry.confluence_note == "与 20 根支撑带共振"
