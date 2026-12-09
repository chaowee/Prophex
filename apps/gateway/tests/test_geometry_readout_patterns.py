"""折线族读数：谐波、形态轮廓、艾略特。

谐波只量比例与交替方向；形态轮廓把两条边界投影到 as_of；艾略特只给相邻点价差。
"""

from __future__ import annotations

from datetime import timedelta

from _geometry_readout_harness import START, asset, bar_time, one, snapshot


def test_harmonic_ratios_and_bullish_alternation() -> None:
    readout = one(
        asset(
            "harmonic",
            [
                (bar_time(0), "100.00"),
                (bar_time(1), "200.00"),
                (bar_time(2), "150.00"),
                (bar_time(3), "180.00"),
                (bar_time(4), "160.00"),
            ],
        ),
        snapshot(["100", "200", "150", "180", "160"]),
    )

    assert readout["values"] == {
        "domain": "polyline",
        "ratios": {
            "ab_xa": 0.5,
            "bc_ab": 0.6,
            "cd_bc": 0.6667,
            "ad_xa": 0.4,
            "cd_xc": 0.25,
        },
        "bullish": True,
    }
    assert "unavailable_reason" not in readout
    assert "family" not in readout["values"]
    assert "prz" not in readout["values"]
    assert "reference" not in readout


def test_harmonic_non_alternating_points_have_no_direction() -> None:
    readout = one(
        asset(
            "harmonic",
            [
                (bar_time(0), "100.00"),
                (bar_time(1), "200.00"),
                (bar_time(2), "150.00"),
                (bar_time(3), "140.00"),
                (bar_time(4), "160.00"),
            ],
        ),
        snapshot(["100", "200", "150", "140", "160"]),
    )

    assert readout["values"]["bullish"] is None
    assert readout["values"]["ratios"]["cd_bc"] == 2.0
    assert "unavailable_reason" not in readout


def test_harmonic_zero_leg_is_named() -> None:
    readout = one(
        asset(
            "harmonic",
            [
                (bar_time(0), "100.00"),
                (bar_time(1), "100.00"),
                (bar_time(2), "150.00"),
                (bar_time(3), "180.00"),
                (bar_time(4), "160.00"),
            ],
        ),
        snapshot(["100", "100", "150", "180", "160"]),
    )

    assert readout["values"]["ratios"]["ab_xa"] is None
    assert readout["values"]["ratios"]["ad_xa"] is None
    assert readout["values"]["ratios"]["bc_ab"] == 0.6
    assert readout["values"]["bullish"] is None
    assert readout["unavailable_reason"] == "zero_leg"


def test_harmonic_does_not_need_anchor_times() -> None:
    readout = one(
        asset(
            "harmonic",
            [
                (None, "100.00"),
                (None, "200.00"),
                (None, "150.00"),
                (None, "180.00"),
                (None, "160.00"),
            ],
        ),
        snapshot(["105"]),
    )

    assert readout["values"]["ratios"]["ab_xa"] == 0.5
    assert "unavailable_reason" not in readout


def test_pattern_outline_projects_both_boundaries_to_as_of() -> None:
    readout = one(
        asset(
            "pattern_outline",
            [
                (bar_time(0), "100.00"),
                (bar_time(2), "110.00"),
                (bar_time(0), "90.00"),
                (bar_time(2), "94.00"),
            ],
        ),
        snapshot(["100", "101", "102", "103", "105"]),
    )

    assert readout["values"] == {
        "domain": "polyline",
        "upper_line_price": "120.00",
        "lower_line_price": "98.00",
        "width": "22.00",
        "position": "inside",
        "upper_slope_per_bar": "5.00000000",
        "lower_slope_per_bar": "2.00000000",
    }
    assert "unavailable_reason" not in readout


def test_pattern_outline_position_can_be_above_or_below() -> None:
    above = one(
        asset(
            "pattern_outline",
            [
                (bar_time(0), "100.00"),
                (bar_time(2), "110.00"),
                (bar_time(0), "90.00"),
                (bar_time(2), "94.00"),
            ],
        ),
        snapshot(["100", "100", "100", "100", "125"]),
    )
    below = one(
        asset(
            "pattern_outline",
            [
                (bar_time(0), "100.00"),
                (bar_time(2), "110.00"),
                (bar_time(0), "90.00"),
                (bar_time(2), "94.00"),
            ],
        ),
        snapshot(["100", "100", "100", "100", "95"]),
    )

    assert above["values"]["position"] == "above"
    assert below["values"]["position"] == "below"


def test_pattern_outline_same_bar_boundary_uses_the_time_space_slope() -> None:
    readout = one(
        asset(
            "pattern_outline",
            [
                (bar_time(0, 9), "100.00"),
                (bar_time(0, 15), "110.00"),
                (bar_time(0), "90.00"),
                (bar_time(2), "94.00"),
            ],
        ),
        snapshot(["100", "101", "102"]),
    )

    assert readout["values"]["upper_slope_per_bar"] == "40.00000000"
    assert readout["values"]["upper_line_price"] == "165.00"
    assert readout["values"]["lower_line_price"] == "94.00"
    assert readout["time_span_collapsed"] is True
    assert readout["readout_status"] == "ok"
    assert "unavailable_reason" not in readout


def test_pattern_outline_outside_window_is_named() -> None:
    market_snapshot = snapshot(["100", "101"])
    market_snapshot.candles[0].ts = START + timedelta(days=3)
    market_snapshot.candles[1].ts = START + timedelta(days=4)
    readout = one(
        asset(
            "pattern_outline",
            [
                (bar_time(0), "100.00"),
                (bar_time(2), "110.00"),
                (bar_time(0), "90.00"),
                (bar_time(2), "94.00"),
            ],
        ),
        market_snapshot,
    )

    assert readout["values"] == {}
    assert readout["unavailable_reason"] == "anchor_outside_window"


def test_pattern_outline_missing_time_is_unreadable() -> None:
    readout = one(
        asset(
            "pattern_outline",
            [
                (None, "100.00"),
                (bar_time(2), "110.00"),
                (bar_time(0), "90.00"),
                (bar_time(2), "94.00"),
            ],
        ),
        snapshot(["100", "101", "102"]),
    )

    assert readout["values"] == {}
    assert readout["unavailable_reason"] == "unreadable_anchor"


def test_elliott_impulse_legs() -> None:
    readout = one(
        asset(
            "elliott_impulse",
            [
                (bar_time(0), "100"),
                (bar_time(1), "110"),
                (bar_time(2), "105"),
                (bar_time(3), "120"),
                (bar_time(4), "115"),
            ],
        ),
        snapshot(["100", "110", "105", "120", "115"]),
    )

    assert readout["values"] == {
        "domain": "polyline",
        "legs": [
            {"from": "1", "to": "2", "delta": "10"},
            {"from": "2", "to": "3", "delta": "-5"},
            {"from": "3", "to": "4", "delta": "15"},
            {"from": "4", "to": "5", "delta": "-5"},
        ],
    }
    assert "unavailable_reason" not in readout


def test_elliott_correction_legs_ignore_times() -> None:
    readout = one(
        asset(
            "elliott_correction",
            [(None, "100.00"), (None, "110.00"), (None, "105.00")],
        ),
        snapshot(["105"]),
    )

    assert readout["values"]["legs"] == [
        {"from": "A", "to": "B", "delta": "10.00"},
        {"from": "B", "to": "C", "delta": "-5.00"},
    ]
    assert "unavailable_reason" not in readout


def test_pattern_outline_rising_wedge_past_apex_uses_same_x_reference() -> None:
    """上升楔形两条边界终点不在同一时间戳时，必须在同 x 坐标判初始张口，避免假阳性与假阴性。"""
    # 上轨: (0, 110) -> (4, 130) 斜率 +5；下轨: (2, 100) -> (10, 148) 斜率 +6；交点在 bar 22 (220)。
    wedge = asset(
        "pattern_outline",
        [
            (bar_time(0), "110.00"),
            (bar_time(4), "130.00"),
            (bar_time(2), "100.00"),
            (bar_time(10), "148.00"),
        ],
    )
    # bar 12 未越过 Apex（上轨 170 > 下轨 160）：不得误判 past_apex。
    before_apex = one(wedge, snapshot(["165"] * 13))
    assert before_apex["readout_status"] == "ok"
    assert "unavailable_reason" not in before_apex
    assert before_apex["values"]["position"] == "inside"

    # bar 25 已越过 Apex 发生倒挂（上轨 235 < 下轨 238）：必须诚实判 past_apex。
    after_apex = one(wedge, snapshot(["236"] * 26))
    assert after_apex["readout_status"] == "partial"
    assert after_apex["unavailable_reason"] == "past_apex"
    assert after_apex["values"]["position"] is None
