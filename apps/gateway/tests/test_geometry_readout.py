"""线族几何读数的契约：as_of、basis、每族 values 与不可用原因。

这里钉的是**算术与域**，不是前端 overlay 的像素：同一份锚点、同一份已收盘快照，必须得到
同一个价位与同一句不可用原因。覆盖 `horizontal_line` / `ray` / `trend_line` /
`parallel_channel` 四族。
"""

from __future__ import annotations

from datetime import timedelta

from _geometry_readout_harness import START, asset, bar_time, one, snapshot

from prophex_gateway.models.technical import MarketAnalysisSnapshot, MarketSnapshotCandle
from prophex_gateway.services.geometry_readout import geometry_readouts_for


def _snapshot_with_live_price(live_price: str | None) -> MarketAnalysisSnapshot:
    """现价基准显式可配的快照：分辨"距离按现价"与"距离按末根收盘"两个口径。"""
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1d",
        candles=[
            MarketSnapshotCandle(
                ts=START,
                open="105",
                high="105",
                low="105",
                close="105",
                volume="1",
            )
        ],
        live_price=live_price,
    )


def test_horizontal_line_readout_shape() -> None:
    readout = one(
        asset("horizontal_line", [(bar_time(0), "100")]),
        snapshot(["100", "101", "102", "103", "105"]),
    )

    assert set(readout) == {
        "asset_id",
        "kind",
        "as_of",
        "basis",
        "values",
        "readout_status",
        "projected",
        "time_span_collapsed",
    }
    assert readout["asset_id"] == "asset-1"
    assert readout["kind"] == "horizontal_line"
    assert readout["as_of"] == "2026-08-05T00:00:00Z"
    assert readout["readout_status"] == "ok"
    assert readout["projected"] is False
    assert readout["time_span_collapsed"] is False
    assert readout["basis"] == {
        "timeframe": "1d",
        "source": "analysis_main",
        "price": "105",
    }
    assert readout["values"] == {
        "domain": "horizontal",
        "price": "100",
        "distance_pct": 5.0,
        "side": "above",
    }


def test_horizontal_line_ignores_anchor_time() -> None:
    readout = one(
        asset("horizontal_line", [(None, "100")]),
        snapshot(["100", "101"]),
    )

    assert readout["values"]["price"] == "100"
    assert readout["values"]["side"] == "above"


def test_distance_measures_against_the_explicit_live_price_not_the_last_close() -> None:
    """距现价按显式给的现价算：现价 110、末根收盘 105、线在 100 → 10%，不是 5%。"""
    readout = geometry_readouts_for(
        [asset("horizontal_line", [(None, "100")])],
        snapshot=_snapshot_with_live_price("110"),
        current_price="110",
    )[0]

    assert readout["basis"]["price"] == "110"
    assert readout["values"]["distance_pct"] == 10.0
    assert readout["values"]["side"] == "above"


def test_distance_fields_are_omitted_with_no_basis_price_when_live_price_is_missing() -> None:
    """现价取不到就省略距现价字段并带原因；线价照给，不拿末根收盘价补位。"""
    readout = geometry_readouts_for(
        [asset("horizontal_line", [(None, "100")])],
        snapshot=_snapshot_with_live_price(None),
        current_price=None,
    )[0]

    assert readout["readout_status"] == "partial"
    assert readout["unavailable_reason"] == "no_basis_price"
    assert "price" not in readout["basis"]
    assert readout["values"]["price"] == "100"
    assert readout["values"]["distance_pct"] is None
    assert readout["values"]["side"] is None


def test_ray_readout_shape() -> None:
    readout = one(
        asset("ray", [(bar_time(0), "100.00"), (bar_time(2), "102.00")]),
        snapshot(["100", "101", "102", "103", "105"]),
    )

    assert readout["values"] == {
        "domain": "ray",
        "slope_per_bar": "1.00000000",
        "line_price": "104.00",
        "distance_pct": 0.96,
        "side": "above",
    }


def test_ray_pointing_left_is_outside_the_ray_domain() -> None:
    readout = one(
        asset("ray", [(bar_time(2), "102.00"), (bar_time(0), "100.00")]),
        snapshot(["100", "101", "102", "103", "105"]),
    )

    assert readout["values"]["slope_per_bar"] == "1.00000000"
    assert readout["values"]["line_price"] is None
    assert readout["unavailable_reason"] == "outside_ray_domain"


def test_trend_line_inside_the_segment() -> None:
    readout = one(
        asset("trend_line", [(bar_time(0), "100.00"), (bar_time(2), "102.00")]),
        snapshot(["100", "101", "102"]),
    )

    assert readout["values"] == {
        "domain": "segment",
        "slope_per_bar": "1.00000000",
        "start_price": "100.00",
        "end_price": "102.00",
        "line_price": "102.00",
        "distance_pct": 0.0,
        "side": "at",
    }


def test_trend_line_after_the_segment_does_not_extrapolate() -> None:
    readout = one(
        asset("trend_line", [(bar_time(0), "100.00"), (bar_time(2), "102.00")]),
        snapshot(["100", "101", "102", "103", "105"]),
    )

    assert readout["values"]["slope_per_bar"] == "1.00000000"
    assert readout["values"]["line_price"] is None
    assert readout["values"]["distance_pct"] is None
    assert readout["values"]["side"] is None
    assert readout["unavailable_reason"] == "segment_ended"


def test_parallel_channel_readout_shape() -> None:
    readout = one(
        asset(
            "parallel_channel",
            [(bar_time(0), "100.00"), (bar_time(2), "102.00"), (bar_time(2), "106.00")],
        ),
        snapshot(["100", "101", "102", "103", "105"]),
    )

    assert readout["values"] == {
        "domain": "channel",
        "base_line_price": "104.00",
        "parallel_line_price": "108.00",
        "width": "4.00",
        "slope_per_bar": "1.00000000",
        "position": "inside",
    }


def test_same_bar_anchors_use_the_time_space_slope() -> None:
    readout = one(
        asset("ray", [(bar_time(0, 9), "100"), (bar_time(0, 15), "102")]),
        snapshot(["100", "101"]),
    )

    assert readout["values"] == {
        "domain": "ray",
        "slope_per_bar": "8.00000000",
        "line_price": "105",
        "distance_pct": 3.81,
        "side": "below",
    }
    assert readout["readout_status"] == "ok"
    assert readout["time_span_collapsed"] is True


def test_equal_times_are_zero_time_span() -> None:
    readout = one(
        asset("ray", [(bar_time(0, 9), "100"), (bar_time(0, 9), "102")]),
        snapshot(["100", "101"]),
    )

    assert readout["values"] == {}
    assert readout["readout_status"] == "unavailable"
    assert readout["unavailable_reason"] == "zero_time_span"


def test_future_endpoint_is_projected_not_refused() -> None:
    readout = one(
        asset("trend_line", [(bar_time(0), "100.00"), (bar_time(37), "137.00")]),
        snapshot(["100", "101", "102", "103", "105"]),
    )

    assert readout["values"]["line_price"] == "104.00"
    assert readout["values"]["slope_per_bar"] == "1.00000000"
    assert readout["projected"] is True
    assert readout["time_span_collapsed"] is False
    assert readout["readout_status"] == "ok"
    assert "unavailable_reason" not in readout


def test_future_segment_not_started() -> None:
    readout = one(
        asset("trend_line", [(bar_time(10), "110.00"), (bar_time(12), "112.00")]),
        snapshot(["100", "101", "102", "103", "105"]),
    )

    assert readout["values"]["line_price"] is None
    assert readout["projected"] is True
    assert readout["readout_status"] == "partial"
    assert readout["unavailable_reason"] == "segment_not_started"


def test_future_projection_beyond_the_limit_is_named() -> None:
    readout = one(
        asset("trend_line", [(bar_time(0), "100.00"), (bar_time(700), "800.00")]),
        snapshot(["100", "101", "102", "103", "105"]),
    )

    assert readout["values"] == {}
    assert readout["readout_status"] == "unavailable"
    assert readout["unavailable_reason"] == "projection_limit_exceeded"


def test_projection_requires_a_contiguous_snapshot() -> None:
    market_snapshot = snapshot(["100", "101", "102", "103", "105"])
    market_snapshot.candles[1].ts = START + timedelta(days=2)
    readout = one(
        asset("trend_line", [(bar_time(0), "100.00"), (bar_time(37), "137.00")]),
        market_snapshot,
    )

    assert readout["values"] == {}
    assert readout["readout_status"] == "unavailable"
    assert readout["unavailable_reason"] == "non_contiguous_snapshot"


def test_anchor_before_the_window_is_named() -> None:
    market_snapshot = snapshot(["100", "101"])
    market_snapshot.candles[0].ts = START + timedelta(days=2)
    market_snapshot.candles[1].ts = START + timedelta(days=3)
    readout = one(
        asset("ray", [(bar_time(0), "100"), (bar_time(1), "101")]),
        market_snapshot,
    )

    assert readout["values"] == {}
    assert readout["unavailable_reason"] == "anchor_outside_window"


def test_unreadable_anchor_is_named_without_dropping_the_entry() -> None:
    readout = one(
        asset("horizontal_line", [(bar_time(0), "not-a-price")]),
        snapshot(["100"]),
    )

    assert set(readout) == {
        "asset_id",
        "kind",
        "as_of",
        "basis",
        "values",
        "readout_status",
        "projected",
        "time_span_collapsed",
        "unavailable_reason",
    }
    assert readout["values"] == {}
    assert readout["readout_status"] == "unavailable"
    assert readout["unavailable_reason"] == "unreadable_anchor"


def test_a_15m_anchor_maps_to_the_containing_daily_bar() -> None:
    readout = one(
        asset("ray", [(bar_time(0, 12), "100.00"), (bar_time(1, 6), "101.00")]),
        snapshot(["100", "101"]),
    )

    # 两个锚点落在两天各自的日内，映射到两根日线；as_of 是第二天。
    assert readout["values"]["line_price"] == "101.00"
    assert "unavailable_reason" not in readout


def test_unsupported_kind_is_skipped_not_guessed() -> None:
    readouts = geometry_readouts_for(
        [asset("text", [(bar_time(0), "100")])],
        snapshot=snapshot(["100", "101"]),
    )

    assert readouts == []


def test_no_snapshot_means_no_readouts() -> None:
    assert (
        geometry_readouts_for([asset("horizontal_line", [(bar_time(0), "100")])], snapshot=None)
        == []
    )


def test_order_and_asset_ids_follow_the_input() -> None:
    readouts = geometry_readouts_for(
        [
            asset("horizontal_line", [(bar_time(0), "100")], asset_id="first"),
            asset("ray", [(bar_time(0), "bad"), (bar_time(1), "101")], asset_id="bad"),
            asset("horizontal_line", [(bar_time(0), "99")], asset_id="second"),
        ],
        snapshot=snapshot(["100", "101"]),
    )

    assert [item["asset_id"] for item in readouts] == ["first", "bad", "second"]
    assert readouts[1]["unavailable_reason"] == "unreadable_anchor"


def test_log_scale_trend_and_channel_match_geometric_projection() -> None:
    """对数刻度下 2 根 bar 从 100 涨到 400（每 bar ×2），第 1 根应投影到几何中点 200。"""
    snap = snapshot(["100", "200", "400"])
    trend = geometry_readouts_for(
        [asset("trend_line", [(bar_time(0), "100.00"), (bar_time(2), "400.00")])],
        snapshot=snapshot(["100", "200"]),
        current_price="200",
        price_scale="log",
    )[0]
    assert trend["basis"]["price_scale"] == "log"
    assert trend["values"]["line_price"] == "200.00"

    # 平行通道：基线 (0, 100)->(2, 400)，第三锚点 (0, 200) 是基线的 2 倍，则在 bar 2 平行线为 800。
    channel = geometry_readouts_for(
        [
            asset(
                "parallel_channel",
                [(bar_time(0), "100.00"), (bar_time(2), "400.00"), (bar_time(0), "200.00")],
            )
        ],
        snapshot=snap,
        current_price="600",
        price_scale="log",
    )[0]
    assert channel["values"]["base_line_price"] == "400.00"
    assert channel["values"]["parallel_line_price"] == "800.00"
    assert channel["values"]["position"] == "inside"


def test_sub_bar_anchor_inside_last_closed_bar_stays_in_domain_and_fractional_projection_keeps_precision() -> (
    None
):
    """末根已收盘日线内的日内锚点不误判越界；未来 1.5 根 bar 投影保留分数坐标不整除截断。"""
    # 日线 0..1，射线起点在末根日线内部（bar 1 的 06:00 → 12:00），不得误判 outside_ray_domain。
    sub_bar_ray = one(
        asset("ray", [(bar_time(1, 6), "100.00"), (bar_time(1, 12), "110.00")]),
        snapshot(["95", "105"]),
    )
    assert sub_bar_ray["readout_status"] == "ok"
    assert "unavailable_reason" not in sub_bar_ray

    # 未来 1.5 根 bar 投影：bar 0 (100) → bar 2.5 (125) ⇒ 斜率 = 25 / 2.5 = 10/bar，bar 1 线价 = 110。
    frac = one(
        asset("trend_line", [(bar_time(0), "100.00"), (bar_time(2, 12), "125.00")]),
        snapshot(["100", "110"]),
    )
    assert frac["projected"] is True
    assert frac["values"]["slope_per_bar"] == "10.00000000"
    assert frac["values"]["line_price"] == "110.00"


def test_collapsed_parallel_channel_projects_at_last_bar_open_time() -> None:
    """日内坍缩锚点的平行通道与趋势线共享同一末根投影基准 `bars.times[-1]`，不偏多 1 根 bar。"""
    # 日线 bar 0 (00:00) → bar 1 (次日 00:00)；通道两锚点在 bar 0 的 00:00 与 12:00（每 bar +20）
    snap = snapshot(["100", "120"])
    trend = one(
        asset("ray", [(bar_time(0, 0), "100.00"), (bar_time(0, 12), "110.00")]),
        snap,
    )
    channel = one(
        asset(
            "parallel_channel",
            [
                (bar_time(0, 0), "100.00"),
                (bar_time(0, 12), "110.00"),
                (bar_time(0, 0), "105.00"),
            ],
        ),
        snap,
    )
    assert channel["time_span_collapsed"] is True
    assert channel["values"]["base_line_price"] == trend["values"]["line_price"] == "120.00"
    assert channel["values"]["parallel_line_price"] == "125.00"
