"""确定性 price_volume 纯函数边界：除零护栏、NaN/空/正常输入。

只钉 `price_volume.py` 真实存在的语义，不臆造出口：
- 空 candles / 有效根数不足 → `{"available": False}`；
- `_range` 有 0.01 下限护栏（防高=低炒除零）；体积 `avg_vol == 0` 时 `ratio` 回落 1.0；
  而"分母是 0"这件事的真正常见来源是**占位价**：缺 OHLC 的行存的是 `"0"`，所以进统计前
  还要求价格为正（见 `test_a_zero_price_placeholder_row_cannot_turn_the_read_into_a_crash`）；
- `try_float` 对 None/非法串给 None、对 "NaN" 放行 nan（生产路径不拦，函数不崩）；
- swing 检测的窗口/mode 守卫，以及 3.2 之后的两层分工：极值判断在 `deterministic.pivots`（只交
  下标），这一层只负责价格格式、"距最新几根"与上限。
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import cast

from prophex_gateway.models.technical import MarketAnalysisSnapshot, MarketSnapshotCandle
from prophex_gateway.services.deterministic.constants import SWING_POINT_LIMIT
from prophex_gateway.services.deterministic.pivots import local_extremes
from prophex_gateway.services.deterministic.price_volume import (
    build_price_action,
    build_volume_profile,
    find_swing_points,
    numeric_values_by_index,
    try_float,
)


def _candle(
    *,
    open: str,
    high: str,
    low: str,
    close: str,
    volume: str,
    trade_count: int | None = None,
    quote_volume: str | None = None,
    taker_buy_base_volume: str | None = None,
) -> MarketSnapshotCandle:
    return MarketSnapshotCandle(
        ts=datetime(2026, 8, 13, tzinfo=timezone.utc),
        open=open,
        high=high,
        low=low,
        close=close,
        volume=volume,
        trade_count=trade_count,
        quote_volume=quote_volume,
        taker_buy_base_volume=taker_buy_base_volume,
    )


def _snapshot(candles: list[MarketSnapshotCandle]) -> MarketAnalysisSnapshot:
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT", timeframe="1h", candles=candles, quote_volume_24h="123456789"
    )


def _up() -> MarketSnapshotCandle:
    return _candle(open="100", high="105", low="99", close="104", volume="1000")


def _down() -> MarketSnapshotCandle:
    return _candle(open="104", high="104", low="98", close="99", volume="400")


def _flat() -> MarketSnapshotCandle:
    return _candle(open="100", high="100", low="100", close="100", volume="0")


# --- 空 / 根数不足 ------------------------------------------------------------------------


def test_a_zero_price_placeholder_row_cannot_turn_the_read_into_a_crash() -> None:
    """库里缺失的 OHLC 存成字符串 `"0"`——那是"这行读得出"的占位，不是一个价格。

    旧写法把这种行留在有效序列里：`period_low` 成为 0，
    `range_pct = (high - low) / period_low` 当场 `ZeroDivisionError`，一次行情读取变 500。
    守门的方式是**把它当作没有价格**（与解析不出来的那一类同一条路），不是把 0 当价格算。
    """
    placeholder = _candle(open="0", high="0", low="0", close="0", volume="1000")
    result = build_price_action(_snapshot([placeholder, _up(), _down()]))

    assert result["available"] is True
    assert result["candle_count"] == 2, "占位那根不进统计"
    assert result["range_amplitude_pct"] == 7.14  # (105 - 98) / 98 * 100

    only_placeholders = build_price_action(
        _snapshot([placeholder, _candle(open="0", high="0", low="0", close="0", volume="1")])
    )
    assert only_placeholders == {"available": False}


def test_empty_candles_report_unavailable_in_both_builders() -> None:
    snapshot = _snapshot([])

    assert build_price_action(snapshot) == {"available": False}
    assert build_volume_profile(snapshot) == {"available": False}


def test_price_action_needs_at_least_two_valid_candles() -> None:
    # 只有 1 根 → `len(valid) < 2`，直接 unavailable（不会去碰归一化除零）。
    assert build_price_action(_snapshot([_up()])) == {"available": False}


def test_volume_profile_needs_at_least_three_valid_candles() -> None:
    # 2 根有效 → `len(valid) < 3`。
    assert build_volume_profile(_snapshot([_up(), _down()])) == {"available": False}


# --- 正常输入 ------------------------------------------------------------------------------


def test_price_action_builds_stats_for_a_normal_window() -> None:
    result = build_price_action(_snapshot([_down(), _up(), _down()]))

    assert result["available"] is True
    assert result["candle_count"] == 3
    assert result["period_high"] == 105
    assert result["period_low"] == 98
    assert result["period_close"] == 99
    assert isinstance(result["narrative"], str)
    assert len(result["recent_candles"]) == 3


def test_volume_profile_computes_ratio_and_trend_for_a_normal_window() -> None:
    result = build_volume_profile(_snapshot([_down(), _up(), _down()]))

    assert result["available"] is True
    assert result["latest_volume"] == 400
    assert result["current_vs_avg_ratio"] is not None
    # 3 根样本凑不齐"前半 vs 后半"两个均值 → 量能走向**不给**（一律写 flat，
    # 那是"没算"被写成"走平"这个结论）。
    assert result["volume_trend"] is None
    assert result["latest_quote_volume_24h"] == "123456789"


# --- 除零护栏 ------------------------------------------------------------------------------


def test_flat_price_window_reports_no_position_instead_of_a_fake_zero() -> None:
    """整窗横平时"区间位置"没有意义：`max(振幅, 0.01)` 兜出一个 `0.0%`——
    一个不存在的位置被写成读数。如实留空。"""
    result = build_price_action(_snapshot([_flat(), _flat(), _flat()]))

    assert result["available"] is True
    assert result["position_in_range_pct"] is None


def test_zero_volume_ratio_is_absent_not_one() -> None:
    """均量为 0（清淡窗口）时"当前量比"没有意义：写成 `1.0`——正好等于均值，
    读起来像一个测量结果。如实留空。"""
    result = build_volume_profile(_snapshot([_flat(), _flat(), _flat()]))

    assert result["available"] is True
    assert result["current_vs_avg_ratio"] is None
    assert result["volume_above_avg_ratio"] == 0


# --- NaN / None 输入 ------------------------------------------------------------------------


def test_nan_price_does_not_crash_price_action() -> None:
    snapshot = _snapshot(
        [
            _candle(open="NaN", high="105", low="99", close="104", volume="1000"),
            _candle(open="NaN", high="104", low="98", close="99", volume="400"),
            _up(),
        ]
    )

    result = build_price_action(snapshot)
    # 生产路径不拦 NaN（`to_float("NaN")` 是 nan，且 nan 不是 None）——函数必须照常跑完。
    assert result["available"] is True
    assert result["candle_count"] == 3


def test_try_float_maps_none_and_garbage_to_none_but_passes_nan() -> None:
    assert try_float(None) is None
    assert try_float("not-a-number") is None
    assert try_float("12.5") == 12.5
    # "NaN" 会变成 float('nan')，不是 None——这是真实行为（nan 非 None，会进 numeric 集）。
    nan_value = try_float("NaN")
    assert nan_value is not None
    assert math.isnan(nan_value)


def test_numeric_values_by_index_drops_none_but_keeps_zero() -> None:
    assert numeric_values_by_index([1.0, None, 0.0]) == {0: 1.0, 2: 0.0}


# --- swing 检测守卫 -------------------------------------------------------------------------


def test_find_swing_points_guards_insufficient_window_and_bad_mode() -> None:
    assert find_swing_points([1.0, 2.0], [0, 1], window=2, mode="high") == []
    assert find_swing_points([], [], window=2, mode="bogus") == []


def test_find_swing_points_marks_local_highs_with_newest_offset() -> None:
    values: list[float | None] = [1.0, 3.0, 2.0, 5.0, 4.0]
    points = find_swing_points(values, [0, 1, 2, 3, 4], window=1, mode="high")

    # offset 是"距最新一根的距离"：idx1→3、idx3→1（对 5 根序列）。
    assert points == [
        {"price": 3.0, "index_offset": 3},
        {"price": 5.0, "index_offset": 1},
    ]


def test_the_engine_gives_indices_and_this_layer_gives_the_shape() -> None:
    """3.2 之后的两层：极值判断只交出**下标**，价格与 offset 与上限都是这一层的账。

    八组锯齿有 8 个内部高点，`local_extremes` 一个不落地给出来；`find_swing_points` 只留最近
    `SWING_POINT_LIMIT` 个，并把它们换成"一位小数"与"距最新几根"。写成一条，是为了让"把格式化
    搬进引擎"这件事在这里红，而不是等到 prompt 的 JSON 变了才发现。
    """
    values: list[float | None] = [
        value for cycle in range(8) for value in (10.0 + cycle, 20.0 + cycle, 10.0 + cycle)
    ]
    valid = list(range(len(values)))

    indices = local_extremes(values, valid, window=1, direction="high")
    points = find_swing_points(values, valid, window=1, mode="high")

    assert indices == (1, 4, 7, 10, 13, 16, 19, 22)
    assert len(points) == SWING_POINT_LIMIT
    assert points == [
        {"price": 23.0, "index_offset": 13},
        {"price": 24.0, "index_offset": 10},
        {"price": 25.0, "index_offset": 7},
        {"price": 26.0, "index_offset": 4},
        {"price": 27.0, "index_offset": 1},
    ]


# --- 主动买卖流与平均单笔规模 -------------------------------------------------------


def _flow_window(*, bought: str, quote: str, trades: int = 100) -> MarketSnapshotCandle:
    return _candle(
        open="100",
        high="101",
        low="99",
        close="100",
        volume="1000",
        trade_count=trades,
        quote_volume=quote,
        taker_buy_base_volume=bought,
    )


def test_taker_flow_reads_the_window_ratio_against_the_prior_window() -> None:
    # 前 20 根主动买 40%，后 20 根 60%：value/previous 是两段各 20 根的合计之比。
    candles = [_flow_window(bought="400", quote="100000") for _ in range(20)]
    candles += [_flow_window(bought="600", quote="200000") for _ in range(20)]

    flow = build_volume_profile(_snapshot(candles))["taker_flow"]

    assert flow == {
        "value": "0.6000",
        "previous": "0.4000",
        "direction": "rising",
        "available": True,
        "coverage": "20/20",
        "previous_coverage": "20/20",
    }


def test_avg_trade_size_uses_window_aggregates_not_mean_of_ratios() -> None:
    # 前一段每根 10 万/100 笔 = 1000，后一段 20 万/100 笔 = 2000：窗口聚合直接给出这两个均值。
    candles = [_flow_window(bought="500", quote="100000") for _ in range(20)]
    candles += [_flow_window(bought="500", quote="200000") for _ in range(20)]

    reading = build_volume_profile(_snapshot(candles))["avg_trade_size"]

    assert reading["value"] == "2000.0000"
    assert reading["previous"] == "1000.0000"
    assert reading["direction"] == "rising"
    assert reading["available"] is True


def test_taker_flow_is_unavailable_below_the_coverage_floor_and_never_reads_missing_as_zero() -> (
    None
):
    # 当前窗口 20 根里只有 15 根带 taker：低于 16 根的下限，读数整格不可用，覆盖度照实写。
    candles = [_flow_window(bought="500", quote="100000") for _ in range(35)]
    candles += [
        _candle(open="100", high="101", low="99", close="100", volume="1000") for _ in range(5)
    ]

    flow = build_volume_profile(_snapshot(candles))["taker_flow"]

    assert flow["available"] is False
    assert flow["value"] is None
    assert flow["direction"] == "flat"
    assert flow["coverage"] == "15/20"


def test_high_volume_zones_use_a_scale_adaptive_bucket_width() -> None:
    """同一形状在 100 与 1000 两个价位上，桶宽按价格缩放，且边沿落在价格自身附近。

    旧实现用绝对步长 200：100 价位的整窗会塌进桶 `0-200`，读出来是"全部成交量都在 0 到 200"。
    """

    def zones(scale: float) -> list[dict[str, object]]:
        candles = [
            _candle(
                open=str(scale),
                high=str(scale * 1.01),
                low=str(scale * 0.99),
                close=str(scale),
                volume="1000",
            )
            for _ in range(3)
        ]
        result = build_volume_profile(_snapshot(candles))
        return cast(list[dict[str, object]], result["high_volume_price_zones"])

    for scale in (100.0, 1000.0):
        result = zones(scale)
        assert result
        edges = [float(part) for zone in result for part in str(zone["range"]).split("-")]
        assert all(scale * 0.98 <= edge <= scale * 1.02 for edge in edges)
        lower, upper = (float(part) for part in str(result[0]["range"]).split("-"))
        assert abs((upper - lower) - scale * 0.004) < 1e-6
        assert lower > scale * 0.9  # 不再是 0 起点的绝对 200 桶
