"""锚定 VWAP（`anchored_vwap`）契约校验、几何读数与画布执行方案候选测试。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from prophex_gateway.models.chart_objects import ChartAnchor, ChartAssetCreateRequest
from prophex_gateway.models.prompting import SentimentAssessmentBlock, TechnicalAssessmentBlock
from prophex_gateway.models.technical import (
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    MultiWindowStructure,
    NumericIndicator,
    RangeZone,
    StructureContext,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.canvas_plans import build_canvas_plans
from prophex_gateway.services.geometry_readout import geometry_readouts_for

_BASE_TS = datetime(2026, 8, 1, 0, 0, tzinfo=UTC)


def _snapshot(volumes: list[str] | None = None) -> MarketAnalysisSnapshot:
    vols = volumes or ["10", "30", "60"]
    prices = [
        ("99", "102", "96", "102"),  # TP = (102+96+102)/3 = 100
        ("102", "114", "102", "114"),  # TP = (114+102+114)/3 = 110
        ("114", "126", "114", "120"),  # TP = (126+114+120)/3 = 120
    ]
    candles = [
        MarketSnapshotCandle(
            ts=_BASE_TS + timedelta(hours=idx),
            open=open_p,
            high=high_p,
            low=low_p,
            close=close_p,
            volume=vols[idx],
        )
        for idx, (open_p, high_p, low_p, close_p) in enumerate(prices)
    ]
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=candles,
    )


def test_anchored_vwap_requires_exactly_one_anchor() -> None:
    req = ChartAssetCreateRequest(
        symbol="BTCUSDT",
        kind="anchored_vwap",
        anchors=[ChartAnchor(time=_BASE_TS, price="100")],
    )
    assert req.kind == "anchored_vwap"

    with pytest.raises(ValidationError):
        ChartAssetCreateRequest(
            symbol="BTCUSDT",
            kind="anchored_vwap",
            anchors=[
                ChartAnchor(time=_BASE_TS, price="100"),
                ChartAnchor(time=_BASE_TS + timedelta(hours=1), price="110"),
            ],
        )


def test_anchored_vwap_computes_exact_cumulative_typical_price_vwap_and_bands() -> None:
    # Bar 1 (anchor): TP=110, V=30; Bar 2: TP=120, V=60
    # VWAP = (110*30 + 120*60) / 90 = (3300 + 7200) / 90 = 10500 / 90 = 116.67
    snap = _snapshot()
    assets = [
        {
            "asset_id": "avwap-1",
            "kind": "anchored_vwap",
            "anchors": [{"time": (_BASE_TS + timedelta(hours=1)).isoformat(), "price": "102.00"}],
        }
    ]
    readouts = geometry_readouts_for(assets, snapshot=snap, current_price="120.00")

    assert len(readouts) == 1
    item = readouts[0]
    assert item["readout_status"] == "ok"
    vals = item["values"]
    assert vals["domain"] == "anchored_vwap"
    assert vals["vwap_price"] == "116.67"
    assert vals["bars_accumulated"] == 2
    assert vals["side"] == "above"
    assert vals["distance_pct"] == 2.85
    assert float(vals["upper_band"]) > float(vals["vwap_price"])
    assert float(vals["lower_band"]) < float(vals["vwap_price"])


def test_anchored_vwap_reports_honest_reasons_on_zero_volume_and_out_of_window() -> None:
    zero_vol_snap = _snapshot(volumes=["0", "0", "0"])
    in_window_asset = [
        {
            "asset_id": "avwap-zero",
            "kind": "anchored_vwap",
            "anchors": [{"time": _BASE_TS.isoformat(), "price": "100"}],
        }
    ]
    zero_readout = geometry_readouts_for(
        in_window_asset, snapshot=zero_vol_snap, current_price="120"
    )[0]
    assert zero_readout["readout_status"] == "unavailable"
    assert zero_readout["unavailable_reason"] == "zero_volume"
    assert zero_readout["values"] == {}

    before_window_asset = [
        {
            "asset_id": "avwap-old",
            "kind": "anchored_vwap",
            "anchors": [{"time": (_BASE_TS - timedelta(hours=5)).isoformat(), "price": "100"}],
        }
    ]
    old_readout = geometry_readouts_for(
        before_window_asset, snapshot=_snapshot(), current_price="120"
    )[0]
    assert old_readout["readout_status"] == "unavailable"
    assert old_readout["unavailable_reason"] == "anchor_outside_window"

    future_asset = [
        {
            "asset_id": "avwap-future",
            "kind": "anchored_vwap",
            "anchors": [{"time": (_BASE_TS + timedelta(hours=5)).isoformat(), "price": "120"}],
        }
    ]
    future_readout = geometry_readouts_for(future_asset, snapshot=_snapshot(), current_price="120")[
        0
    ]
    assert future_readout["readout_status"] == "unavailable"
    assert future_readout["unavailable_reason"] == "outside_vwap_domain"


def test_anchored_vwap_participates_in_canvas_plan_generation() -> None:
    support_zone = RangeZone(lower="98", upper="99")
    resistance_zone = RangeZone(lower="110", upper="112")
    facts = TechnicalFacts(
        symbol="BTCUSDT",
        timeframe="1h",
        generated_at=_BASE_TS + timedelta(hours=2),
        price="101",
        atr=NumericIndicator(value="2.0", previous="2.0", direction="flat", available=True),
        structure_context=StructureContext(
            state="rising",
            state_code="rising_structure",
            support_zone=support_zone,
            resistance_zone=resistance_zone,
        ),
        multi_window_structure=[
            MultiWindowStructure(
                window=20,
                role="near",
                support_zone=support_zone,
                resistance_zone=resistance_zone,
                range_position_pct="25.0",
                atr="2.0",
                volatility_buffer="0.5",
                breakout_state="inside",
            )
        ],
    )
    tech_assess = TechnicalAssessmentBlock(
        trend_bias="bullish",
        structure_state="rising_structure",
        momentum_bias="bullish",
        volatility_regime="normal",
        volume_confirmation="confirmed",
        breakout_validity="range_bound",
        data_quality="high",
    )
    sent_assess = SentimentAssessmentBlock(
        sentiment_bias="bullish",
        crowding_longs_risk="low",
        crowding_shorts_risk="low",
        price_oi_state="new_longs",
        flow_confirmation="confirmed_buying",
        data_quality="high",
    )
    chart_content = [{"asset_id": "avwap-long", "kind": "anchored_vwap"}]
    readouts = [
        {
            "asset_id": "avwap-long",
            "kind": "anchored_vwap",
            "readout_status": "ok",
            "values": {"vwap_price": "100", "distance_pct": 1.0, "side": "above"},
        }
    ]
    plans = build_canvas_plans(
        technical_facts=facts,
        technical_assessment=tech_assess,
        sentiment_assessment=sent_assess,
        chart_content=chart_content,
        geometry_readouts=readouts,
        atr=2.0,
        current_price=101.0,
    )
    long_plan = next((p for p in plans if p.direction == "long"), None)
    assert long_plan is not None
    assert long_plan.plan_id == "long_canvas"
    assert long_plan.setup == "canvas_level"
    assert float(long_plan.entry_price_hint or "0") == 100.0
