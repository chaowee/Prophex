"""盒子族读数：矩形、测量、风险收益比。

价格型工具不要求锚点时间在窗口里；测量的根数是唯一的时间性字段，拿不到就置空并说明原因。
"""

from __future__ import annotations

from datetime import timedelta

from _geometry_readout_harness import START, asset, bar_time, one, snapshot


def test_rectangle_bounds_and_position() -> None:
    readout = one(
        asset("rectangle", [(bar_time(0), "100.00"), (bar_time(2), "102.00")]),
        snapshot(["100", "101", "102", "103", "105"]),
    )

    assert readout["values"] == {
        "domain": "box",
        "upper_price": "102.00",
        "lower_price": "100.00",
        "height": "2.00",
        "position": "above",
    }
    assert "unavailable_reason" not in readout


def test_rectangle_corner_order_does_not_change_the_geometry() -> None:
    readout = one(
        asset("rectangle", [(bar_time(2), "102.00"), (bar_time(0), "100.00")]),
        snapshot(["101"]),
    )

    assert readout["values"]["upper_price"] == "102.00"
    assert readout["values"]["lower_price"] == "100.00"
    assert readout["values"]["position"] == "inside"


def test_rectangle_is_price_only_and_ignores_anchor_times() -> None:
    readout = one(
        asset("rectangle", [(bar_time(0), "100.00"), (bar_time(2), "102.00")]),
        snapshot(["99"]),
    )

    assert readout["values"]["position"] == "below"
    assert "unavailable_reason" not in readout


def test_measure_price_delta_percent_and_bar_span() -> None:
    readout = one(
        asset("measure", [(bar_time(0), "100.00"), (bar_time(2), "102.00")]),
        snapshot(["100", "101", "102", "103", "105"]),
    )

    assert readout["values"] == {
        "domain": "segment",
        "start_price": "100.00",
        "end_price": "102.00",
        "price_delta": "2.00",
        "change_pct": 2.0,
        "bar_span": 2,
    }
    assert "unavailable_reason" not in readout


def test_measure_reversed_endpoints_keep_the_sign() -> None:
    readout = one(
        asset("measure", [(bar_time(2), "102.00"), (bar_time(0), "100.00")]),
        snapshot(["100", "101", "102"]),
    )

    assert readout["values"]["price_delta"] == "-2.00"
    assert readout["values"]["change_pct"] == -1.96
    assert readout["values"]["bar_span"] == 2


def test_measure_with_zero_start_price_has_no_percent() -> None:
    readout = one(
        asset("measure", [(bar_time(0), "0.00"), (bar_time(2), "2.00")]),
        snapshot(["0", "1", "2"]),
    )

    assert readout["values"]["price_delta"] == "2.00"
    assert readout["values"]["change_pct"] is None
    assert readout["values"]["bar_span"] == 2
    assert "unavailable_reason" not in readout


def test_measure_time_outside_the_window_keeps_the_price_readout() -> None:
    market_snapshot = snapshot(["100", "101"])
    market_snapshot.candles[0].ts = START + timedelta(days=3)
    market_snapshot.candles[1].ts = START + timedelta(days=4)
    readout = one(
        asset("measure", [(bar_time(0), "100.00"), (bar_time(2), "102.00")]),
        market_snapshot,
    )

    assert readout["values"]["price_delta"] == "2.00"
    assert readout["values"]["change_pct"] == 2.0
    assert readout["values"]["bar_span"] is None
    assert readout["unavailable_reason"] == "anchor_outside_window"


def test_measure_missing_time_names_the_missing_bar_span() -> None:
    readout = one(
        asset("measure", [(None, "100.00"), (bar_time(2), "102.00")]),
        snapshot(["100", "101", "102"]),
    )

    assert readout["values"]["price_delta"] == "2.00"
    assert readout["values"]["bar_span"] is None
    assert readout["unavailable_reason"] == "unreadable_anchor"


def test_measure_on_the_same_bar_has_a_zero_span() -> None:
    readout = one(
        asset("measure", [(bar_time(0, 9), "100.00"), (bar_time(0, 15), "102.00")]),
        snapshot(["100", "101"]),
    )

    assert readout["values"]["bar_span"] == 0
    assert readout["time_span_collapsed"] is True
    assert readout["readout_status"] == "ok"
    assert "unavailable_reason" not in readout


def test_risk_reward_long_and_short() -> None:
    long_readout = one(
        asset(
            "risk_reward",
            [(bar_time(0), "100.00"), (bar_time(2), "110.00"), (bar_time(2), "95.00")],
        ),
        snapshot(["105"]),
    )
    short_readout = one(
        asset(
            "risk_reward",
            [(bar_time(0), "100.00"), (bar_time(2), "90.00"), (bar_time(2), "105.00")],
        ),
        snapshot(["95"]),
    )

    assert long_readout["values"] == {
        "domain": "box",
        "entry_price": "100.00",
        "target_price": "110.00",
        "stop_price": "95.00",
        "direction": "long",
        "reward": "10.00",
        "risk": "5.00",
        "rr": 2.0,
    }
    assert short_readout["values"]["direction"] == "short"
    assert short_readout["values"]["rr"] == 2.0


def test_risk_reward_with_zero_risk_has_no_ratio() -> None:
    readout = one(
        asset(
            "risk_reward",
            [(bar_time(0), "100.00"), (bar_time(2), "110.00"), (bar_time(2), "100.00")],
        ),
        snapshot(["105"]),
    )

    assert readout["values"]["risk"] == "0.00"
    assert readout["values"]["rr"] is None
    assert readout["unavailable_reason"] == "zero_risk"


def test_risk_reward_with_target_at_entry_has_no_direction() -> None:
    readout = one(
        asset(
            "risk_reward",
            [(bar_time(0), "100.00"), (bar_time(2), "100.00"), (bar_time(2), "95.00")],
        ),
        snapshot(["105"]),
    )

    assert readout["values"]["direction"] is None
    assert readout["values"]["reward"] == "0.00"
    assert readout["values"]["rr"] is None
    assert readout["unavailable_reason"] == "zero_reward"


def test_risk_reward_ignores_anchor_times() -> None:
    readout = one(
        asset(
            "risk_reward",
            [(None, "100.00"), (None, "110.00"), (None, "95.00")],
        ),
        snapshot(["105"]),
    )

    assert readout["values"]["rr"] == 2.0
    assert "unavailable_reason" not in readout
