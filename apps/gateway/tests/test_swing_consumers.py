"""既有通路（`market_facts`）在 3.2 之后的回归：结构定义换了源头，呈现**一个字节都不许变**。

`find_swing_points` 与 `_window_swings` 从前各自内嵌一份极值判断，现在都是 `pivots.local_extremes`
的薄调用者。这个文件判两件事：

1. **算法层没换语义** —— 下面 `_legacy_*` 那两个函数是改造**之前**那两份内联判断的原样抄录，
   在本文件里当 oracle 用。它们在几十条带平台、带 `None`、`valid_indices` 稀疏的序列上与现实现
   逐点相等，所以"字节不变"是**跑出来的**，
   不是抄下来的数字。这两个函数**只**住在这里：`src/` 里没有第二个结构定义源。
2. **呈现口径还在消费者手里** —— 金样本上钉死的价格字符串、`index_offset`、"最近
   `SWING_POINT_LIMIT` 个"的上限。oracle 相等判不出这件事（旧实现也带着同一份上限），所以另钉
   字面值。
"""

from __future__ import annotations

import random
from typing import Any

from _golden_candles import golden_candles

from prophex_gateway.models.technical import MarketAnalysisSnapshot, SwingPoint
from prophex_gateway.services.deterministic.constants import SWING_POINT_LIMIT
from prophex_gateway.services.deterministic.price_volume import (
    build_price_action,
    find_swing_points,
)
from prophex_gateway.services.technical.indicators import _format_number
from prophex_gateway.services.technical.swing_view import swing_labels, window_swings
from prophex_gateway.services.technical.technical_analysis_service import TechnicalAnalysisService

# --- oracle：3.2 之前的两份内联极值判断（原样抄录，不参与生产） ----------------


def _legacy_find_swing_points(
    values: list[float | None], valid_indices: list[int], window: int, mode: str
) -> list[dict[str, Any]]:
    points: list[dict[str, Any]] = []
    if mode not in ("high", "low") or len(valid_indices) < window * 2 + 1:
        return points
    for i in range(window, len(valid_indices) - window):
        idx = valid_indices[i]
        val = values[idx]
        if val is None:
            continue
        neighbors = [
            neighbor
            for j in range(i - window, i + window + 1)
            if j != i
            for neighbor in [values[valid_indices[j]]]
            if neighbor is not None
        ]
        if not neighbors:
            continue
        if mode == "high" and all(val >= n for n in neighbors):
            points.append({"price": round(val, 1), "index_offset": len(valid_indices) - 1 - i})
        elif mode == "low" and all(val <= n for n in neighbors):
            points.append({"price": round(val, 1), "index_offset": len(valid_indices) - 1 - i})
    return points[-5:]


def _legacy_window_swings(values: list[float], mode: str) -> list[SwingPoint]:
    points: list[SwingPoint] = []
    if mode not in {"high", "low"} or len(values) < 7:
        return points
    width = max(2, min(len(values) // 10, 5))
    for index in range(width, len(values) - width):
        value = values[index]
        neighbors = values[index - width : index] + values[index + 1 : index + width + 1]
        if mode == "high" and all(value >= item for item in neighbors):
            points.append(
                SwingPoint(
                    price=_format_number(value) or "0.0000",
                    index_offset=len(values) - 1 - index,
                )
            )
        elif mode == "low" and all(value <= item for item in neighbors):
            points.append(
                SwingPoint(
                    price=_format_number(value) or "0.0000",
                    index_offset=len(values) - 1 - index,
                )
            )
    return points[-5:]


def _hard_cases() -> list[tuple[list[float | None], list[int]]]:
    """确定性造一批"最难缠"的 (values, valid_indices)：等高平台、`None`、稀疏的 `valid`。

    平台与 `None` 是旧实现语义最容易分岔的地方（旧代码把 `None` 从邻居里滤掉、平台按 `>=`/`<=`
    双算），所以样本要专门覆盖它们，而不是只喂干净锯齿。
    """
    rng = random.Random(20260918)
    cases: list[tuple[list[float | None], list[int]]] = []
    for _ in range(30):
        length = rng.choice([8, 11, 20, 34, 51, 61, 120])
        base = [round(rng.uniform(90.0, 110.0), rng.choice([0, 1, 2, 4])) for _ in range(length)]
        values: list[float | None] = list(base)
        for _ in range(length // 8):  # 三根一组的等高平台
            start = rng.randrange(0, max(1, length - 3))
            plateau = base[start]
            for offset in range(3):
                values[start + offset] = plateau
        cases.append((values, list(range(length))))

        holey: list[float | None] = list(values)
        for _ in range(length // 12):  # 打洞：`None` 既不是候选也不是邻居
            holey[rng.randrange(length)] = None
        cases.append((holey, [index for index, value in enumerate(holey) if value is not None]))
    return cases


def _snapshot() -> MarketAnalysisSnapshot:
    return MarketAnalysisSnapshot(
        symbol="BTCUSDT",
        timeframe="1h",
        candles=golden_candles(),
        quote_volume_24h="1",
    )


def _window_swings(values: list[float], mode: str) -> list[dict[str, Any]]:
    swings = window_swings(values, mode)
    return [swing.model_dump(mode="json") for swing in swings]


# --- 通路 1：`build_price_action` 的 swing 清单 --------------------------------


def test_price_action_matches_the_legacy_scan_point_for_point() -> None:
    """`find_swing_points` 在脏数据上与旧实现逐点相等（平台 / `None` / 稀疏 `valid` / 五种窗口）。"""
    for values, valid in _hard_cases():
        for window in (1, 2, 3, 5, 9):
            for mode in ("high", "low"):
                assert find_swing_points(values, valid, window, mode) == (
                    _legacy_find_swing_points(values, valid, window, mode)
                ), f"window={window} mode={mode} 上两层判定分岔了"


def test_price_action_swing_lists_are_unchanged() -> None:
    """一位小数的价格 + "距最新几根"的偏移 + 最近 5 个：三件事都是这一层的账。

    注意 `105.1` 出现在偏移 43 与 42 两根上：那是平台（相邻两根等高）的原始极值对，**没有**被
    折叠——折叠只发生在检测层读的交替链里，`market_facts` 要的就是"每根满足条件的 K 线"。
    """
    price_action: dict[str, Any] = build_price_action(_snapshot())

    assert price_action["available"] is True
    assert price_action["swing_highs"] == [
        {"price": 105.1, "index_offset": 43},
        {"price": 105.1, "index_offset": 42},
        {"price": 125.5, "index_offset": 16},
        {"price": 125.5, "index_offset": 15},
    ]
    assert price_action["swing_lows"] == [
        {"price": 100.9, "index_offset": 49},
        {"price": 100.9, "index_offset": 48},
        {"price": 102.1, "index_offset": 37},
        {"price": 102.1, "index_offset": 36},
        {"price": 103.3, "index_offset": 25},
    ]


# --- 通路 2：`multi_window_structure`（会整份进 prompt 的附录） ----------------


def test_window_swings_match_the_legacy_scan_point_for_point() -> None:
    """`_window_swings` 与旧实现在同一批序列上给出**同样的清单**。

    `width = max(2, min(len // 10, 5))` 这条启发式两边都在，所以它一并通过：窗口宽度也留在消费
    者侧，没有跟着极值判断一起搬进引擎。
    """
    for values, _ in _hard_cases():
        floats = [float(value) if value is not None else 0.0 for value in values]
        for mode in ("high", "low"):
            assert _window_swings(floats, mode) == [
                swing.model_dump(mode="json") for swing in _legacy_window_swings(floats, mode)
            ], f"mode={mode} 上窗口启发式或价格格式分岔了"


def test_the_technical_appendix_structure_is_unchanged() -> None:
    """金样本上 `multi_window_structure` 的两份摆动清单，字面值钉住。

    窗口 100/200 因为样本只有 61 根而不出现——那也是这份 dump 的形状的一部分（附录里少两个窗口
    是既有行为，本轮没改）。
    """
    candles = golden_candles()
    highs = [float(candle.high) for candle in candles]
    lows = [float(candle.low) for candle in candles]
    closes = [float(candle.close) for candle in candles]

    structure = TechnicalAnalysisService._multi_window_structure(  # noqa: SLF001
        highs, lows, closes, [None] * len(closes)
    )

    dumped = [item.model_dump(mode="json") for item in structure]
    assert [item["window"] for item in dumped] == [20, 50]
    # 只有 20 根窗口带标签：125.5 平台上两根都只能给 None（相等既不是 HH 也不是 LH），
    # 126.7 比前一个高点高 ⇒ HH。50 根窗口不标注，label 恒为 None。
    assert dumped[0]["swing_highs"] == [
        {"price": "125.5000", "index_offset": 16, "label": None},
        {"price": "125.5000", "index_offset": 15, "label": None},
        {"price": "126.7000", "index_offset": 4, "label": "HH"},
    ]
    assert dumped[0]["swing_lows"] == [
        {"price": "122.5000", "index_offset": 10, "label": None},
        {"price": "122.5000", "index_offset": 9, "label": None},
    ]
    assert dumped[1]["swing_highs"] == [
        {"price": "105.1000", "index_offset": 42, "label": None},
        {"price": "106.3000", "index_offset": 31, "label": None},
        {"price": "106.3000", "index_offset": 30, "label": None},
        {"price": "125.5000", "index_offset": 16, "label": None},
        {"price": "125.5000", "index_offset": 15, "label": None},
    ]
    assert dumped[1]["swing_lows"] == [
        {"price": "102.1000", "index_offset": 37, "label": None},
        {"price": "102.1000", "index_offset": 36, "label": None},
        {"price": "103.3000", "index_offset": 25, "label": None},
        {"price": "122.5000", "index_offset": 10, "label": None},
        {"price": "122.5000", "index_offset": 9, "label": None},
    ]


# --- 摆动标签：严格比较、平台与首点为 null -----------------------------------


def test_swing_labels_are_strict_and_null_for_first_and_equal_platform() -> None:
    """HH/HL/LH/LL 只由"同向前一个极值"的严格大小决定。

    平台（相等）既不是更高也不是更低，两个点都给 `None`；该方向第一个点没有前值，也给 `None`。
    这是"没有结论"的两种来源，注解里分开说。
    """
    highs = [10.0, 12.0, 11.0, 13.0, 12.0, 14.0, 12.0, 13.5]
    assert swing_labels(highs, (1, 3, 5, 7), "high") == [None, "HH", "HH", "LH"]

    lows = [10.0, 8.0, 9.0, 7.0, 8.0, 6.0, 7.0, 6.5]
    assert swing_labels(lows, (1, 3, 5, 7), "low") == [None, "LL", "LL", "HL"]

    equal_platform = [10.0, 12.0, 11.0, 12.0, 10.0]
    assert swing_labels(equal_platform, (1, 3), "high") == [None, None]


# --- 上限在谁手里 -------------------------------------------------------------


def test_the_cap_lives_in_the_consumer_not_the_engine() -> None:
    """同一个"最近 `SWING_POINT_LIMIT` 个"上限在两处消费者各用一次；算法层不带它。

    八组锯齿给出的是 6 个可标的内部高点，清单只留最后 5 个。`_window_swings` 的上限与
    `find_swing_points` 用的是同一个常量，所以两条通路不会各裁各的。
    """
    highs: list[float] = []
    for cycle in range(8):
        highs += [10.0 + cycle, 20.0 + cycle, 10.0 + cycle]

    swings = _window_swings(highs, "high")

    assert len(highs) == 24
    assert len(swings) == SWING_POINT_LIMIT
    assert [swing["price"] for swing in swings] == [
        "22.0000",
        "23.0000",
        "24.0000",
        "25.0000",
        "26.0000",
    ]
    assert [swing["index_offset"] for swing in swings] == [16, 13, 10, 7, 4]


def test_a_short_window_still_reports_no_swings() -> None:
    """`len < 7` 的守卫留在消费者侧：20 根窗口与 6 根窗口要看的尺度不同。"""
    assert _window_swings([1.0, 5.0, 1.0, 5.0, 1.0, 5.0], "high") == []
    assert _window_swings([], "high") == []
    assert _window_swings([1.0] * 20, "bogus") == []
