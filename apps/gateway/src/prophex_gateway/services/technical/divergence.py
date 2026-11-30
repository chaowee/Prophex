"""价格—指标背离（迭代 3.5 的第一块）：**相邻**两个同类摆动极值之间的相对关系。

判据刻意窄，六条：

1. 两端取自**同一条交替链**上相邻的两个同类极值（两个摆动低点、或两个摆动高点），由
   `deterministic.pivots.alternating_chain` 给出——那是全仓"什么是摆动点"的唯一定义源（3.2）。
2. **不跨点挑"最极端的那一对"**：事后选点的表现是任何序列都能找到一条背离，那是一条自信而不可
   复现的读数，而报告会引用它。相邻两个同类极值之间正好夹着一次完整的推进，那才是可对照的两端。
3. 常规底背离：价格严格更低而指标严格更高 ⇒ `bullish_regular`；常规顶背离：价格严格更高而指标
   严格更低 ⇒ `bearish_regular`。
4. **任一相等都不算**：平的就是平，"差不多"不构成背离。
5. 指标端必须有值：预热不足（`None`）时跳过这一对，不猜一个数进来。
6. **跨度上限 100 根**（`MAX_SPAN_BARS`）：右端新不代表两端近；一条右端在上一根、左端在 301 根前
   的读数，是历史背景而不是当期动能证据。TradingView 那类脚本的 `Maximum Bars to Check` 默认
   也是 100。超过上限的对不产出，读数里的 `span_bars` 因此恒 ≤ 100。

**隐藏背离不在本模块**：它的定义要以"当前处于趋势段"为前提，而这一层没有独立的、机器可读的
趋势段口径（`trend_bias` 是 ADX 的方向票，不是"这一段是不是趋势"）。识别层需要隐藏背离时，
由 `recognition/detectors_market_regime.py` 的 `_detect_hidden_divergences` 带着它自己的趋势门控
单独定义；本模块只负责常规背离，避免两处各写一份。

窗口写在每条读数里（`swing_window`）：默认宽度只有 `technical.swing_window.DEFAULT_WINDOW`
一处，读数里写出来是为了让"这条背离按多宽的摆动算的"随载荷可查。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final

from prophex_gateway.models.technical import (
    DivergencePairingMode,
    DivergenceReading,
    MarketSnapshotCandle,
)
from prophex_gateway.services.deterministic.pivots import Pivot, alternating_chain
from prophex_gateway.services.technical.indicators import _format_number
from prophex_gateway.services.technical.swing_window import DEFAULT_WINDOW

SWING_WINDOW: Final = DEFAULT_WINDOW
"""**不另抄一个 5**：这条链的默认宽度住在 `swing_window.DEFAULT_WINDOW`，这里 import 它。
两份默认值就会漂成"分析看到的摆动"与"检测看到的摆动"不是同一件事（同一条纪律）。"""

MAX_SPAN_BARS: Final = 100
"""两端最多相隔多少根。超过它的对不产出：右端可以很近，但比较基准若跨了 100 根以上，
它对"当下动能"的含义已经从"这一段比上一段弱"变成"这两段相隔很久"——TV 默认也只回看 100 根。"""


def divergence_readings(
    candles: Sequence[MarketSnapshotCandle],
    highs: Sequence[float],
    lows: Sequence[float],
    series: Mapping[str, Sequence[float | None]],
    *,
    window: int = SWING_WINDOW,
) -> list[DivergenceReading]:
    """两种口径各扫一遍，合成一份**按最近优先**排的读数清单。

    没有就是空清单——空清单是结论（"算了，没测到"），不是失败。纯函数：不读库、不读时钟。
    三个序列长度不齐时直接给空：那是调用方把两份账拼错了，不是"没有背离"，但也不该在这里炸。
    """
    if not candles or not (len(highs) == len(lows) == len(candles)) or not series:
        return []
    indicator_keys = tuple(series.keys())
    chain = alternating_chain(
        list(highs), list(lows), window=window, valid_indices=range(len(candles))
    )
    found: list[DivergenceReading] = []
    adjacent_pairs = _adjacent_same_kind(chain)
    sources: tuple[tuple[DivergencePairingMode, dict[str, list[tuple[int, int]]]], ...] = (
        ("adjacent", adjacent_pairs),
        (
            "nearest_match",
            _nearest_match_pairs(chain, highs, lows, series, adjacent_pairs, indicator_keys),
        ),
    )
    for mode, pairs in sources:
        for indicator in indicator_keys:
            values = series.get(indicator)
            if values is None or len(values) != len(candles):
                continue
            for direction, rows in pairs.items():
                for left, right in rows:
                    if right - left > MAX_SPAN_BARS:
                        continue
                    reading = _compare(
                        candles=candles,
                        direction=direction,
                        indicator=indicator,
                        mode=mode,
                        window=window,
                        left=left,
                        right=right,
                        highs=highs,
                        lows=lows,
                        values=values,
                    )
                    if reading is not None:
                        found.append(reading)
    found.sort(key=_order_key)
    return found


def _nearest_match_pairs(
    chain: Sequence[Pivot],
    highs: Sequence[float],
    lows: Sequence[float],
    series: Mapping[str, Sequence[float | None]],
    adjacent_pairs: Mapping[str, list[tuple[int, int]]],
    indicator_keys: Sequence[str],
) -> dict[str, list[tuple[int, int]]]:
    """就近匹配口径：对每个摆动极值向前找**最近的**一个满足"价格与指标反向"的同类极值。"""
    rows: dict[str, list[tuple[int, int]]] = {"high": [], "low": []}
    by_direction: dict[str, list[int]] = {"high": [], "low": []}
    for pivot in chain:
        by_direction[str(pivot.direction)].append(pivot.index)

    for direction in ("high", "low"):
        indexes = by_direction[direction]
        prices = highs if direction == "high" else lows
        covered = set(adjacent_pairs.get(direction, []))
        for position, right in enumerate(indexes):
            if position == 0:
                continue
            for left in reversed(indexes[:position]):
                if (left, right) in covered:
                    continue
                for indicator in indicator_keys:
                    values = series.get(indicator)
                    if values is None or len(values) != len(prices):
                        continue
                    left_value = values[left]
                    right_value = values[right]
                    if left_value is None or right_value is None:
                        continue
                    if direction == "low":
                        hit = prices[right] < prices[left] and right_value > left_value
                    else:
                        hit = prices[right] > prices[left] and right_value < left_value
                    if hit:
                        rows[direction].append((left, right))
                        break
                else:
                    continue
                break
    return rows


def _adjacent_same_kind(chain: Sequence[Pivot]) -> dict[str, list[tuple[int, int]]]:
    """按方向分组，每组给出**相邻两项**的下标对（链本身交替，所以同类两项之间正好隔一个反向极值）。"""
    rows: dict[str, list[int]] = {"high": [], "low": []}
    for pivot in chain:
        rows[str(pivot.direction)].append(pivot.index)
    return {
        direction: list(zip(indexes, indexes[1:], strict=False))
        for direction, indexes in rows.items()
    }


def _compare(
    *,
    candles: Sequence[MarketSnapshotCandle],
    direction: str,
    indicator: str,
    mode: DivergencePairingMode,
    window: int,
    left: int,
    right: int,
    highs: Sequence[float],
    lows: Sequence[float],
    values: Sequence[float | None],
) -> DivergenceReading | None:
    """两端都有值、且价格与指标**反向**时才有读数。价格取 K 线自己的字符串，不改写。"""
    left_value = values[left]
    right_value = values[right]
    if left_value is None or right_value is None:
        return None
    if direction == "high":
        left_raw, right_raw = candles[left].high, candles[right].high
        left_price, right_price = highs[left], highs[right]
    else:
        left_raw, right_raw = candles[left].low, candles[right].low
        left_price, right_price = lows[left], lows[right]
    if direction == "low" and not (right_price < left_price and right_value > left_value):
        return None
    if direction == "high" and not (right_price > left_price and right_value < left_value):
        return None
    return DivergenceReading(
        # 方向与不等式在上面已经判过，这里只剩命名：低点那侧是"价格新低、指标更高"= 多头背离。
        kind="bullish_regular" if direction == "low" else "bearish_regular",
        indicator=indicator,
        pairing_mode=mode,
        swing_window=window,
        left_index=left,
        right_index=right,
        left_time=candles[left].ts,
        right_time=candles[right].ts,
        left_price=left_raw,
        right_price=right_raw,
        left_indicator=_format_number(left_value),
        right_indicator=_format_number(right_value),
        bars_since_right=len(candles) - 1 - right,
    )


def _order_key(reading: DivergenceReading) -> tuple[int, int, str, str]:
    """**最近优先**，同一条上先紧邻口径后就近匹配。

    旧顺序是 `(right_index, …)` 升序——最近的一条落在十七条的末尾，而"这一条离现在多少根"
    恰恰是它最重要的属性。同一条右端上把 `adjacent` 排在前面：两种口径都报同一件事时，
    先读到的那条应当是更严格的那个。
    """
    return (
        reading.bars_since_right,
        0 if reading.pairing_mode == "adjacent" else 1,
        reading.indicator,
        reading.kind,
    )
