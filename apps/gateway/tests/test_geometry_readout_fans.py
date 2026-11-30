"""射线族读数：江恩角度线、斐波那契扇形。

钉的是每根射线在 as_of 的线价、base/mirror 两束与档位表；不承诺屏幕角度。
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from _geometry_readout_harness import START, asset, bar_time, one, snapshot


def _line(
    lines: list[dict[str, Any]],
    *,
    label: str | None = None,
    branch: str | None = None,
    level: str | None = None,
) -> dict[str, Any]:
    for line in lines:
        if label is not None and line.get("label") != label:
            continue
        if branch is not None and line.get("branch") != branch:
            continue
        if level is not None and line.get("level") != level:
            continue
        return line
    raise AssertionError(f"line not found: label={label} branch={branch} level={level}")


def test_gann_fan_has_eighteen_lines_and_1x1_passes_the_scale_point() -> None:
    readout = one(
        asset("gann_fan", [(bar_time(0), "100.00"), (bar_time(2), "110.00")]),
        snapshot(["100", "101", "102", "103", "105"]),
    )
    values = readout["values"]

    assert values["domain"] == "fan"
    assert values["origin_price"] == "100.00"
    assert values["base_slope_per_bar"] == "5.00000000"
    assert len(values["lines"]) == 18
    base = _line(values["lines"], label="1×1", branch="base")
    mirror = _line(values["lines"], label="1×1", branch="mirror")
    assert base["line_price"] == "120.00"
    assert base["slope_per_bar"] == "5.00000000"
    assert base["distance_pct"] == 12.5
    assert base["side"] == "below"
    assert mirror["line_price"] == "80.00"
    assert mirror["slope_per_bar"] == "-5.00000000"
    assert mirror["side"] == "above"


def test_gann_fan_1x1_goes_through_the_scale_point_at_its_own_bar() -> None:
    readout = one(
        asset("gann_fan", [(bar_time(0), "100.00"), (bar_time(2), "110.00")]),
        snapshot(["100", "105", "110"]),
    )

    base = _line(readout["values"]["lines"], label="1×1", branch="base")
    assert base["line_price"] == "110.00"
    assert base["distance_pct"] == 0.0
    assert base["side"] == "at"


def test_gann_fan_same_bar_origin_and_scale_uses_the_time_space_slope() -> None:
    readout = one(
        asset("gann_fan", [(bar_time(0, 9), "100.00"), (bar_time(0, 15), "110.00")]),
        snapshot(["100", "101"]),
    )

    assert readout["values"]["base_slope_per_bar"] == "40.00000000"
    assert len(readout["values"]["lines"]) == 18
    assert readout["time_span_collapsed"] is True
    assert readout["readout_status"] == "ok"
    assert "unavailable_reason" not in readout


def test_fibonacci_fan_has_six_levels_and_100pct_is_the_trend_line() -> None:
    readout = one(
        asset("fibonacci_fan", [(bar_time(0), "100.00"), (bar_time(2), "110.00")]),
        snapshot(["100", "101", "102", "103", "105"]),
    )
    values = readout["values"]

    assert values["domain"] == "fan"
    assert values["base_slope_per_bar"] == "5.00000000"
    assert [line["level"] for line in values["lines"]] == [
        "0.236",
        "0.382",
        "0.5",
        "0.618",
        "0.786",
        "1",
    ]
    trend = _line(values["lines"], level="1")
    assert trend["label"] == "100.0%"
    assert trend["line_price"] == "120.00"
    assert trend["distance_pct"] == 12.5
    assert trend["side"] == "below"
    assert _line(values["lines"], level="0.236")["line_price"] == "104.72"


def test_fibonacci_fan_100pct_passes_the_trend_point_at_its_own_bar() -> None:
    readout = one(
        asset("fibonacci_fan", [(bar_time(0), "100.00"), (bar_time(2), "110.00")]),
        snapshot(["100", "105", "110"]),
    )

    trend = _line(readout["values"]["lines"], level="1")
    assert trend["line_price"] == "110.00"
    assert trend["distance_pct"] == 0.0
    assert trend["side"] == "at"


def test_fibonacci_fan_same_bar_origin_and_trend_uses_the_time_space_slope() -> None:
    readout = one(
        asset("fibonacci_fan", [(bar_time(0, 9), "100.00"), (bar_time(0, 15), "110.00")]),
        snapshot(["100", "101"]),
    )

    assert readout["values"]["base_slope_per_bar"] == "40.00000000"
    assert _line(readout["values"]["lines"], level="1")["line_price"] == "125.00"
    assert readout["time_span_collapsed"] is True
    assert readout["readout_status"] == "ok"
    assert "unavailable_reason" not in readout


def test_gann_fan_outside_window_is_named() -> None:
    market_snapshot = snapshot(["100", "101"])
    market_snapshot.candles[0].ts = START + timedelta(days=3)
    market_snapshot.candles[1].ts = START + timedelta(days=4)
    readout = one(
        asset("gann_fan", [(bar_time(0), "100.00"), (bar_time(2), "110.00")]),
        market_snapshot,
    )

    assert readout["values"] == {}
    assert readout["unavailable_reason"] == "anchor_outside_window"


def test_fibonacci_fan_zero_line_price_has_no_distance() -> None:
    readout = one(
        asset("fibonacci_fan", [(bar_time(0), "0.00"), (bar_time(2), "0.00")]),
        snapshot(["0", "0", "0", "0", "0"]),
    )

    assert readout["values"]["base_slope_per_bar"] == "0.00000000"
    assert all(line["line_price"] == "0.00" for line in readout["values"]["lines"])
    assert all(line["distance_pct"] is None for line in readout["values"]["lines"])
