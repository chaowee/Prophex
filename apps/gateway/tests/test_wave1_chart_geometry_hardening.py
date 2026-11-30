"""Wave 1 后端十进制精度、几何读数边界、画布资产约束与 KDJ 口径回归测试。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from _geometry_readout_harness import START, asset, bar_time, one, snapshot

from prophex_gateway.models.chart_objects import ChartAnchor, ChartAssetCreateRequest
from prophex_gateway.services.chart.chart_object_service import ChartAssetService
from prophex_gateway.services.chart.fibonacci_readout import fibonacci_readouts_for
from prophex_gateway.services.infra.price_decimal import decimal_quantum, plain_decimal_str
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.prompt_builder.sections import APPENDIX_INDICATOR_NOTES


def test_decimal_quantum_handles_sub_micro_scientific_notation_without_zeroing() -> None:
    """`< 1e-6` 的价格（`Decimal('1.5E-7')` / `Decimal('1E-7')`）计算最小刻度时不归零。"""
    q1 = decimal_quantum([Decimal("1E-7"), Decimal("1.5E-7")])
    assert q1 == Decimal("0.00000001")
    assert plain_decimal_str(Decimal("1.5E-7")) == "0.00000015"

    fib = fibonacci_readouts_for(
        [
            {
                "asset_id": "pepe-fib",
                "kind": "fibonacci_retracement",
                "anchors": [
                    {"time": "2026-08-01T00:00:00Z", "price": "0.00000010"},
                    {"time": "2026-08-02T00:00:00Z", "price": "0.00000020"},
                ],
            }
        ],
        basis_price="0.00000015",
    )[0]
    assert fib["readout_status"] == "ok"
    prices = {entry["ratio"]: entry["price"] for entry in fib["levels"]}
    assert prices[0.382] == "0.00000016"
    assert prices[0.5] == "0.00000015"
    assert prices[0.618] == "0.00000014"


def test_risk_reward_rejects_same_side_stop() -> None:
    """止损与目标位于入场价同一侧时，返回 `invalid_stop_side` 且 `rr=None`。"""
    readout = one(
        asset(
            "risk_reward",
            [(bar_time(0), "100.00"), (bar_time(2), "120.00"), (bar_time(2), "110.00")],
        ),
        snapshot(["105"]),
    )
    assert readout["values"]["direction"] == "long"
    assert readout["values"]["rr"] is None
    assert readout["unavailable_reason"] == "invalid_stop_side"


def test_fan_family_guards_outside_ray_domain_and_non_contiguous_collapse() -> None:
    """江恩/斐波扇形在尺度点位于原点左侧时报 `outside_ray_domain`，同 bar 断档报 `non_contiguous_snapshot`。"""
    reversed_fan = one(
        asset("fibonacci_fan", [(bar_time(2), "100.00"), (bar_time(0), "110.00")]),
        snapshot(["100", "105", "110", "115"]),
    )
    assert reversed_fan["unavailable_reason"] == "outside_ray_domain"
    assert reversed_fan["values"]["lines"] == []

    gapped = snapshot(["100", "105", "110"])
    gapped.candles[2].ts = START + timedelta(days=5)
    collapsed_gapped = one(
        asset("gann_fan", [(bar_time(0, 2), "100.00"), (bar_time(0, 8), "110.00")]),
        gapped,
    )
    assert collapsed_gapped["unavailable_reason"] == "non_contiguous_snapshot"


def test_pattern_outline_past_apex_and_harmonic_non_monotonic_anchors() -> None:
    """收敛形态越过交点后标 `past_apex`；谐波锚点时间乱序时置 `bullish=None` 并标 `non_monotonic_anchors`。"""
    crossed = one(
        asset(
            "pattern_outline",
            [
                (bar_time(0), "110.00"),
                (bar_time(1), "106.00"),
                (bar_time(0), "90.00"),
                (bar_time(1), "94.00"),
            ],
        ),
        snapshot(["100", "100", "100", "100", "100"]),
    )
    assert crossed["unavailable_reason"] == "past_apex"
    assert crossed["values"]["position"] is None

    tangled = one(
        asset(
            "harmonic",
            [
                (bar_time(0), "100.00"),
                (bar_time(1), "200.00"),
                (bar_time(2), "150.00"),
                (bar_time(3), "180.00"),
                (bar_time(1), "160.00"),
            ],
        ),
        snapshot(["100", "200", "150", "180", "160"]),
    )
    assert tangled["values"]["bullish"] is None
    assert tangled["unavailable_reason"] == "non_monotonic_anchors"


def test_chart_asset_request_rejects_non_positive_price_and_invalid_timeframes(
    tmp_path: Path,
) -> None:
    now = datetime(2026, 8, 5, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="chart_asset_invalid_anchors"):
        ChartAssetCreateRequest(
            symbol="BTCUSDT",
            kind="horizontal_line",
            anchors=[ChartAnchor(time=now, price="0")],
        )
    with pytest.raises(ValueError, match="chart_asset_invalid_anchors"):
        ChartAssetCreateRequest(
            symbol="BTCUSDT",
            kind="horizontal_line",
            anchors=[ChartAnchor(time=now, price="-12.5")],
        )
    with pytest.raises(ValueError, match="chart_asset_invalid_visibility_timeframe"):
        ChartAssetCreateRequest(
            symbol="BTCUSDT",
            kind="horizontal_line",
            anchors=[ChartAnchor(time=now, price="100")],
            visibility_mode="timeframe_restricted",
            visibility_timeframes=["15m", "invalid_tf"],
        )

    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    service = ChartAssetService(storage)
    assert service.is_layers_globally_hidden() is False
    with storage.write_connection() as conn:
        conn.execute(
            "INSERT INTO ui_preferences(preference_key, payload_json, updated_at) VALUES (?, ?, ?)",
            ("chart_layer_view", '{"hidden": true}', now.isoformat()),
        )
        conn.commit()
    assert service.is_layers_globally_hidden() is True


def test_kdj_appendix_note_matches_non_50_seeded_implementation() -> None:
    kdj_note = next(note for note in APPENDIX_INDICATOR_NOTES if note.key == "indicator_readings")
    assert "不以 50 硬播种" in kdj_note.zh
    assert "rather than seeded at 50" in kdj_note.en
