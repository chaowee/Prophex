"""画布读数一句话摘要：能稳定概括的族给一句话，其余返回 None。"""

from __future__ import annotations

import re

from prophex_gateway.services.report.canvas_account import canvas_readout_summary


def _geometry(values: dict[str, object]) -> dict[str, object]:
    return {"readout_status": "ok", "values": values}


def test_line_family_summaries_use_the_readout_values_verbatim() -> None:
    assert (
        canvas_readout_summary(
            "trend_line",
            _geometry({"line_price": "105", "distance_pct": 1.09, "side": "above"}),
        )
        == "线价 105 · 距现价 1.09% · 现价在线上方"
    )
    assert (
        canvas_readout_summary(
            "horizontal_line",
            _geometry({"price": "100", "distance_pct": 0.0, "side": "at"}),
        )
        == "价位 100 · 距现价 0% · 现价贴线"
    )
    assert (
        canvas_readout_summary(
            "parallel_channel",
            _geometry(
                {
                    "base_line_price": "100",
                    "parallel_line_price": "110",
                    "width": "10",
                    "position": "inside",
                }
            ),
        )
        == "通道 100–110 · 宽 10 · 价格在通道内"
    )
    assert (
        canvas_readout_summary(
            "anchored_vwap",
            _geometry({"vwap_price": "102.5", "distance_pct": 0.49, "side": "below"}),
        )
        == "锚定 VWAP 102.5 · 距现价 0.49% · 现价在线下方"
    )


def test_box_and_pattern_family_summaries_keep_the_stable_fields() -> None:
    assert (
        canvas_readout_summary(
            "rectangle",
            _geometry(
                {
                    "lower_price": "90",
                    "upper_price": "100",
                    "height": "10",
                    "position": "above",
                }
            ),
        )
        == "区间 90–100 · 高 10 · 价格在上方"
    )
    assert (
        canvas_readout_summary(
            "risk_reward",
            _geometry(
                {
                    "entry_price": "100",
                    "target_price": "110",
                    "stop_price": "95",
                    "rr": 2.0,
                    "direction": "long",
                }
            ),
        )
        == "入场 100 · 目标 110 · 止损 95 · 盈亏比 2.0 · 做多"
    )
    assert (
        canvas_readout_summary(
            "harmonic",
            _geometry(
                {
                    "ratios": {"ab_xa": 0.618, "bc_ab": 0.382, "cd_bc": 1.618, "ad_xa": 0.786},
                    "bullish": True,
                }
            ),
        )
        == "XABCD 比例 0.618/0.382/1.618/0.786 · 看涨"
    )


def test_fibonacci_and_fan_summaries() -> None:
    assert (
        canvas_readout_summary(
            "fibonacci_retracement",
            {
                "readout_status": "ok",
                "nearest": {
                    "ratio": "0.382",
                    "price": "101",
                    "distance_pct": 1.38,
                    "direction": "below",
                },
            },
        )
        == "最近 0.382 档 101 · 距现价 1.38% · 现价在线下方"
    )
    assert (
        canvas_readout_summary(
            "gann_fan",
            _geometry({"origin_price": "100", "lines": [{"label": "1"}]}),
        )
        == "江恩扇形 1 条线 · 基点 100"
    )


def test_english_summaries_cover_every_family_without_chinese() -> None:
    summaries = [
        canvas_readout_summary(
            "trend_line",
            _geometry({"line_price": "105", "distance_pct": 1.09, "side": "above"}),
            "en-US",
        ),
        canvas_readout_summary(
            "rectangle",
            _geometry(
                {
                    "lower_price": "90",
                    "upper_price": "100",
                    "height": "10",
                    "position": "above",
                }
            ),
            "en-US",
        ),
        canvas_readout_summary(
            "risk_reward",
            _geometry(
                {
                    "entry_price": "100",
                    "target_price": "110",
                    "stop_price": "95",
                    "rr": 2.0,
                    "direction": "long",
                }
            ),
            "en-US",
        ),
        canvas_readout_summary(
            "harmonic",
            _geometry(
                {
                    "ratios": {"ab_xa": 0.618, "bc_ab": 0.382, "cd_bc": 1.618, "ad_xa": 0.786},
                    "bullish": True,
                }
            ),
            "en-US",
        ),
        canvas_readout_summary(
            "fibonacci_retracement",
            {
                "readout_status": "ok",
                "nearest": {
                    "ratio": "0.382",
                    "price": "101",
                    "distance_pct": 1.38,
                    "direction": "below",
                },
            },
            "en-US",
        ),
        canvas_readout_summary(
            "gann_fan",
            _geometry({"origin_price": "100", "lines": [{"label": "1"}]}),
            "en-US",
        ),
    ]

    assert all(summary is not None for summary in summaries)
    assert re.findall(r"[\u4e00-\u9fff]", "\n".join(summary or "" for summary in summaries)) == []


def test_no_readout_unavailable_and_unknown_kinds_never_get_a_summary() -> None:
    assert canvas_readout_summary("text", None) is None
    assert canvas_readout_summary("trend_line", None) is None
    assert (
        canvas_readout_summary(
            "trend_line",
            {"readout_status": "unavailable", "values": {}},
        )
        is None
    )
    assert canvas_readout_summary("text", {"readout_status": "ok", "values": {}}) is None


def test_fibonacci_readout_flows_end_to_end_into_canvas_summary() -> None:
    """真实 `fibonacci_readouts_for` 产物直入 `canvas_readout_summary`，不得因缺 price 键退回 None。"""
    from prophex_gateway.services.chart.fibonacci_readout import fibonacci_readouts_for

    readout = fibonacci_readouts_for(
        [
            {
                "asset_id": "fib-e2e",
                "kind": "fibonacci_retracement",
                "anchors": [
                    {"time": "2026-08-13T00:00:00Z", "price": "100"},
                    {"time": "2026-08-14T00:00:00Z", "price": "102"},
                ],
                "note": None,
            }
        ],
        basis_price="101.2",
    )[0]
    summary = canvas_readout_summary("fibonacci_retracement", readout, "zh-CN")
    assert summary is not None
    assert "0.382" in summary
    assert "101.2" in summary
