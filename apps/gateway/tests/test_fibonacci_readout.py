"""斐波那契比例读数：与画布同式的档位价、最近档的判定、以及"没有读数"的三种形状。

这条通路要防的错法有两种，都静默：算出一个与画布标签不一致的价（模型说一个图上没有的数），
或者把"这一条没法解释"演成"解释成了一个可疑的比例"。前者靠与
`chart-overlay-definitions.ts` 的 `fibonacciRetracementFigures` / `fibonacciExtensionFigures`
逐位对齐的用例，后者靠下面那组"必须整条不出"。
"""

from __future__ import annotations

from typing import Any

import pytest

from prophex_gateway.services.chart.fibonacci_readout import (
    BASIS_SOURCE,
    EXTENSION_LEVELS,
    RETRACEMENT_LEVELS,
    fibonacci_readouts_for,
)


def layer(asset_id: str, kind: str, prices: list[Any]) -> dict[str, Any]:
    """一条 `chart_content` 形状的条目（读数只看这个形状，不看来源）。"""
    return {
        "asset_id": asset_id,
        "kind": kind,
        "anchors": [{"time": "2026-08-13T00:00:00Z", "price": price} for price in prices],
        "note": None,
    }


def retracement(basis: str) -> dict[str, Any]:
    readouts = fibonacci_readouts_for(
        [layer("obj-fib-1", "fibonacci_retracement", ["12000", "10000"])], basis_price=basis
    )
    assert len(readouts) == 1
    return readouts[0]


def test_levels_are_the_canvas_formula_not_a_rederived_table() -> None:
    """回撤 12000→10000：`second + (first − second) × level`，逐档与画布那行标签同值。"""
    readout = retracement("10805.5")

    assert [entry["ratio"] for entry in readout["levels"]] == [
        float(level) for level in RETRACEMENT_LEVELS
    ]
    assert [entry["price"] for entry in readout["levels"]] == [
        "10000",
        "10472",
        "10764",
        "11000",
        "11236",
        "11572",
        "12000",
    ]
    assert readout["leg"] == {"from": "12000", "to": "10000", "change_pct": -16.67}
    # 回撤没有第三个输入，所以是 null；"没有"与"没算"是两件事。
    assert readout["origin"] is None
    assert readout["basis"] == {"price": "10805.5", "source": BASIS_SOURCE}


def test_flipping_the_leg_flips_the_ratio_mapping_like_the_canvas() -> None:
    """方向反过来（10000→12000）时价位集合是同一批，但 `ratio → 价` 的映射跟着翻。

    这不是可选项：画布标签就是这么标的。固定成"0 档总在低价端"会读出一张图上不存在的表。
    """
    readouts = fibonacci_readouts_for(
        [layer("obj-fib-2", "fibonacci_retracement", ["10000", "12000"])], basis_price="10805.5"
    )

    assert [entry["price"] for entry in readouts[0]["levels"]] == [
        "12000",
        "11528",
        "11236",
        "11000",
        "10764",
        "10428",
        "10000",
    ]


def test_extension_projects_the_leg_from_the_third_anchor() -> None:
    """扩展：起点 10000、终点 12000、枢轴 11000 ⇒ `pivot + (end − start) × level`。"""
    readouts = fibonacci_readouts_for(
        [layer("obj-fib-3", "fibonacci_extension", ["10000", "12000", "11000"])],
        basis_price="12250",
    )

    assert [entry["price"] for entry in readouts[0]["levels"]] == [
        "11000",
        "12236",
        "13000",
        "14236",
    ]
    assert [entry["ratio"] for entry in readouts[0]["levels"]] == [
        float(level) for level in EXTENSION_LEVELS
    ]
    # `leg` 仍是那段被投影的涨跌（起→终），第三锚点单列在 `origin`。
    assert readouts[0]["leg"] == {"from": "10000", "to": "12000", "change_pct": 20.0}
    assert readouts[0]["origin"] == "11000"


@pytest.mark.parametrize(
    ("basis", "expected"),
    [
        # 10805.5 离 10764（0.382）比离 11000 近得多：价差换成百分比才跨周期可比。
        ("10805.5", {"ratio": 0.382, "price": "10764", "distance_pct": 0.39, "direction": "above"}),
        # 正好落在档上：`distance_pct` 是 0 且方向是 `at`，不是"差 0.00% 但在上方"。
        ("10764", {"ratio": 0.382, "price": "10764", "distance_pct": 0.0, "direction": "at"}),
        # 在下方时方向必须反过来，否则报告会写"价格已上破 0.618"。
        ("10400", {"ratio": 0.236, "price": "10472", "distance_pct": 0.69, "direction": "below"}),
    ],
)
def test_nearest_reports_a_signed_distance_in_percent(basis: str, expected: dict[str, Any]) -> None:
    assert retracement(basis)["nearest"] == expected


def test_a_tie_between_two_levels_takes_the_lower_ratio() -> None:
    """基准价正好落在两档中间（10882 = 10764 与 11000 的中点）：取比例小的那一档。

    平局不定死 = 同一份输入两次跑出两句话，而 `nearest` 是要进报告原文的。
    """
    assert retracement("10882")["nearest"] == {
        "ratio": 0.382,
        "price": "10764",
        "distance_pct": 1.1,
        "direction": "above",
    }


@pytest.mark.parametrize(
    ("kind", "prices"),
    [
        ("fibonacci_retracement", ["12000"]),  # 少一个锚点
        ("fibonacci_retracement", ["12000", "10000", "11000"]),  # 多一个（回撤没有第三锚点）
        ("fibonacci_extension", ["10000", "12000"]),  # 扩展缺枢轴
        ("fibonacci_retracement", ["12000", "12000"]),  # 区间长度为 0：比例在此没有定义
        ("fibonacci_retracement", ["12000", "NaN"]),  # 非有限
        ("fibonacci_retracement", ["12000", "Infinity"]),
        ("fibonacci_retracement", ["12000", None]),  # 缺位
        ("fibonacci_retracement", ["12000", ""]),
    ],
)
def test_layers_that_cannot_be_read_are_kept_with_a_reason(kind: str, prices: list[Any]) -> None:
    """算不出不编数，但也不静默消失：保留身份 + `unavailable_reason`，让台账和模型知道它存在。"""
    readouts = fibonacci_readouts_for([layer("obj-fib", kind, prices)], basis_price="11000")

    assert len(readouts) == 1
    assert readouts[0]["asset_id"] == "obj-fib"
    assert readouts[0]["readout_status"] == "unavailable"
    assert readouts[0]["unavailable_reason"] in {
        "not_enough_anchors",
        "unreadable_anchor",
        "zero_span",
    }
    assert "levels" not in readouts[0]


def test_a_zero_level_gives_no_percentage_distance_but_still_a_direction() -> None:
    """终点画在 0 上时 `0 档` 的百分比距离没有定义：报 `null`，不报 0、也不报 inf。"""
    readouts = fibonacci_readouts_for(
        [layer("obj-fib-zero", "fibonacci_retracement", ["100", "0"])], basis_price="1"
    )

    assert readouts[0]["leg"]["change_pct"] == -100.0
    assert readouts[0]["nearest"] == {
        "ratio": 0.0,
        "price": "0",
        "distance_pct": None,
        "direction": "above",
    }


def test_a_zero_start_gives_no_percentage_change() -> None:
    """起点在 0 上同理：`change_pct` 是 `null`，端点价照给（`Decimal` 除 0 会直接抛）。"""
    readouts = fibonacci_readouts_for(
        [layer("obj-fib-lead", "fibonacci_retracement", ["0", "12000"])], basis_price="11000"
    )

    assert readouts[0]["leg"] == {"from": "0", "to": "12000", "change_pct": None}


def test_level_prices_keep_the_layers_own_precision() -> None:
    """精度跟着图层走：4 位的锚点算出来的档也写 4 位，且不掺浮点噪声。

    这条同时钉住"全程 `Decimal`"——用 `float` 走一遍这里会看到 `0.30000000000000004` 那一类尾巴。
    """
    readouts = fibonacci_readouts_for(
        [layer("obj-fib-prec", "fibonacci_retracement", ["10000.1234", "12000.9876"])],
        basis_price="11000",
    )

    assert [entry["price"] for entry in readouts[0]["levels"]] == [
        "12000.9876",
        "11528.7836",
        "11236.6575",
        "11000.5555",
        "10764.4535",
        "10428.3083",
        "10000.1234",
    ]


def test_readouts_cover_only_the_two_fib_kinds_and_keep_the_input_order() -> None:
    """不是 fib 的图层不出读数；出的那些跟着原列表顺序（报告要能对上 `object_id`）。"""
    objects = [
        layer("obj-flat", "horizontal_line", ["10000"]),
        layer("obj-fib-a", "fibonacci_retracement", ["12000", "10000"]),
        layer("obj-rule", "trend_line", ["12000", "10000"]),
        layer("obj-fib-b", "fibonacci_retracement", ["20000", "10000"]),
    ]

    readouts = fibonacci_readouts_for(objects, basis_price="11000")

    assert [entry["asset_id"] for entry in readouts] == ["obj-fib-a", "obj-fib-b"]


def test_no_basis_price_is_named_on_the_entry() -> None:
    """没有基准价就没有 nearest；保留条目和原因，别让资产从读数块里消失。"""
    objects = [layer("obj-fib-a", "fibonacci_retracement", ["12000", "10000"])]

    for basis in (None, "NaN"):
        readouts = fibonacci_readouts_for(objects, basis_price=basis)
        assert len(readouts) == 1
        assert readouts[0]["readout_status"] == "unavailable"
        assert readouts[0]["unavailable_reason"] == "no_basis_price"
        assert readouts[0]["basis"] is None
        assert "levels" not in readouts[0]


def test_the_readout_is_a_pure_function_of_its_input() -> None:
    """同输入同输出：它会进 prompt 与缓存，任何隐藏状态（时钟、随机、库）都会让"重跑同一份"失效。"""
    objects = [layer("obj-fib-a", "fibonacci_extension", ["10000", "12000", "11000"])]

    first = fibonacci_readouts_for(objects, basis_price="12250")
    second = fibonacci_readouts_for(objects, basis_price="12250")

    assert first == second


def test_the_entry_shape_is_a_written_down_contract() -> None:
    """键名写死在这里：多带一个 `style`、少一个 `basis` 都不会红别的门禁，只会让模型读到别的形状。"""
    readout = retracement("11000")

    assert set(readout) == {
        "asset_id",
        "kind",
        "readout_status",
        "projected",
        "time_span_collapsed",
        "leg",
        "origin",
        "levels",
        "nearest",
        "basis",
    }
    assert set(readout["leg"]) == {"from", "to", "change_pct"}
    assert set(readout["nearest"]) == {"ratio", "price", "distance_pct", "direction"}
    assert set(readout["basis"]) == {"price", "source"}
    assert all(set(entry) == {"ratio", "price"} for entry in readout["levels"])


def test_small_integer_anchor_span_avoids_quantum_collapse() -> None:
    """整数锚点小跨度（100→102）不得因 quantum=1 把 0.382 与 0.5 全部坍塌到 101。"""
    readouts = fibonacci_readouts_for(
        [layer("obj-fib-small", "fibonacci_retracement", ["100", "102"])],
        basis_price="101",
    )
    nearest = readouts[0]["nearest"]
    assert nearest["ratio"] == 0.5
    assert nearest["price"] == "101.0"
    assert nearest["direction"] == "at"


def test_log_scale_fibonacci_matches_geometric_canvas_positions() -> None:
    """对数坐标下 100→400 的 50% 档位是几何中点 200（而非算术中点 250）。"""
    retr = fibonacci_readouts_for(
        [layer("obj-fib-log", "fibonacci_retracement", ["100", "400"])],
        basis_price="200",
        price_scale="log",
    )[0]
    assert retr["basis"]["price_scale"] == "log"
    by_ratio = {entry["ratio"]: entry["price"] for entry in retr["levels"]}
    assert by_ratio[0.5] == "200"
    assert retr["nearest"]["ratio"] == 0.5
    assert retr["nearest"]["price"] == "200"

    ext = fibonacci_readouts_for(
        [layer("obj-fib-ext-log", "fibonacci_extension", ["100", "400", "200"])],
        basis_price="800",
        price_scale="log",
    )[0]
    ext_by_ratio = {entry["ratio"]: entry["price"] for entry in ext["levels"]}
    assert ext_by_ratio[1.0] == "800"
