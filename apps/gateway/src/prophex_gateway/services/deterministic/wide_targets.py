"""宽视野目标阶梯：把"近端结构之外"的价位算给分析层。

方案生成器只读 20/50 根窗口的话，目标只能取那一屏里已有的阻力与摆动高点，永远
打不过近端区间。这里把四类**同样客观**的价位补上，供方案候选使用：

- `wide_structure`：主周期完整分析窗口（600 根）的慢摆动高低点；
- `reference_timeframe`：参考周期快照的慢摆动高低点；
- `measured_move`：20/50/100/200 四档箱体高度向突破方向的投影；
- `round_number`：按价格量级自适应步长的整数关。

它们全是数据推导，不含任何标的/日期写死的价位；阈值在 `deterministic.constants` 里。
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from prophex_gateway.contracts.generated import (
    TradeDirection,
)
from prophex_gateway.models.technical import MarketAnalysisSnapshot, MultiWindowStructure
from prophex_gateway.services.deterministic.constants import (
    MAJOR_SWING_LIMIT,
    ROUND_LEVEL_STEPS,
    WIDE_SWING_DIVISOR,
    WIDE_SWING_MIN_WIDTH,
    WIDE_TARGET_ATR_MULTIPLE,
    WIDE_TARGET_DISTANCE_MULTIPLE,
)
from prophex_gateway.services.deterministic.values import to_float
from prophex_gateway.services.infra.pivots import local_extremes

TargetSource = Literal[
    "wide_structure",
    "reference_timeframe",
    "measured_move",
    "recognized_structure",
    "round_number",
]
TargetKind = Literal["high", "low", "level"]

#: 同一价位被多个来源算出来时，谁的身份优先（数越小越优先）。
SOURCE_PRIORITY: dict[TargetSource, int] = {
    "wide_structure": 0,
    "reference_timeframe": 1,
    "measured_move": 2,
    "recognized_structure": 3,
    "round_number": 4,
}

_RECOGNIZED_STRUCTURAL_FAMILIES = frozenset(
    {
        "support_zone",
        "resistance_zone",
        "range_box",
        "volume_poc",
        "volume_hvn",
        "volume_value_area",
        "double_bottom",
        "double_top",
        "head_and_shoulders",
        "inverse_head_and_shoulders",
        "fib_retracement",
        "harmonic",
    }
)


@dataclass(frozen=True)
class TargetCandidate:
    """一个候选价位：价格 + 它为什么在这里（来源/周期/说明）。"""

    price: float
    source: TargetSource
    kind: TargetKind
    timeframe: str
    note: str | None = None


def slow_swing_width(length: int) -> int:
    """慢摆动的半宽：600 根给 10，短窗口退到 5；与近端 `_window_swings` 的宽度分开。

    近端结构要灵敏（宽 5 以内），宽视野目标要稳（600 根给 10）——同一个宽度会让
    "近端阻力"和"主要摆动高点"又变成同一个数。
    """
    return max(WIDE_SWING_MIN_WIDTH, min(length // WIDE_SWING_DIVISOR, 10))


def major_swings(
    snapshot: MarketAnalysisSnapshot, *, source: TargetSource
) -> list[TargetCandidate]:
    """完整窗口的慢摆动高低点，并补充近端已收盘确认的波段极值（防止近 3–9 根新创高低点因慢窗口漏检）。"""
    highs = [float(candle.high) for candle in snapshot.candles]
    lows = [float(candle.low) for candle in snapshot.candles]
    if not highs or not lows:
        return []
    width = slow_swing_width(len(highs))
    valid = tuple(range(len(highs)))
    high_indices = list(
        local_extremes(highs, valid, window=width, direction="high")[-MAJOR_SWING_LIMIT:]
    )
    low_indices = list(
        local_extremes(lows, valid, window=width, direction="low")[-MAJOR_SWING_LIMIT:]
    )
    if width > 3 and len(highs) >= 10:
        recent_cutoff = max(0, len(highs) - width * 2)
        tail_valid = tuple(range(max(0, recent_cutoff - 3), len(highs)))
        for idx in local_extremes(highs, tail_valid, window=3, direction="high")[-3:]:
            if idx >= recent_cutoff and idx not in high_indices:
                high_indices.append(idx)
        for idx in local_extremes(lows, tail_valid, window=3, direction="low")[-3:]:
            if idx >= recent_cutoff and idx not in low_indices:
                low_indices.append(idx)
    items = [
        TargetCandidate(float(highs[index]), source, "high", snapshot.timeframe)
        for index in high_indices
    ] + [
        TargetCandidate(float(lows[index]), source, "low", snapshot.timeframe)
        for index in low_indices
    ]
    return items


def measured_moves(
    snapshot: MarketAnalysisSnapshot,
    windows: Sequence[MultiWindowStructure],
    *,
    source: TargetSource = "measured_move",
) -> list[TargetCandidate]:
    """四档箱体高度的投影；仅对紧凑横盘箱体做等幅外推，大跨度单边趋势波段不冒充横盘箱体翻倍。"""
    if source == "measured_move" and windows:
        ranges = _window_ranges_from_structure(windows)
    else:
        ranges = _window_ranges_from_candles(snapshot)
    items: list[TargetCandidate] = []
    for window, high, low in ranges:
        height = high - low
        if height <= 0 or low <= 0:
            continue
        if height > low * 0.35:
            continue
        upward = high + height
        downward = low - height
        # 双向箱体等幅外推均受对称振幅护栏约束，防止巨幅历史宽箱体加减产出失真极值。
        if math.isfinite(upward) and 0 < upward <= high * 1.65:
            items.append(
                TargetCandidate(upward, source, "high", snapshot.timeframe, f"{window}-bar box")
            )
        if math.isfinite(downward) and downward >= low * 0.35:
            items.append(
                TargetCandidate(downward, source, "low", snapshot.timeframe, f"{window}-bar box")
            )
    return items


def reference_levels(
    references: Sequence[MarketAnalysisSnapshot],
) -> list[TargetCandidate]:
    """参考周期的慢摆动与箱体量度，全部标 `reference_timeframe` 并记下来自哪一档。"""
    items: list[TargetCandidate] = []
    for snapshot in references:
        items.extend(major_swings(snapshot, source="reference_timeframe"))
        items.extend(measured_moves(snapshot, (), source="reference_timeframe"))
    return items


def round_levels(anchors: Iterable[float]) -> list[TargetCandidate]:
    """`anchor ± k×step` 的整数关；步长随价格量级走（81k → 1k，3k → 100）。"""
    items: list[TargetCandidate] = []
    seen: set[tuple[float, str]] = set()
    for anchor in anchors:
        if not math.isfinite(anchor) or anchor <= 0:
            continue
        step = _round_step(anchor)
        base = math.floor(anchor / step) * step
        for offset in range(-ROUND_LEVEL_STEPS, ROUND_LEVEL_STEPS + 1):
            price = base + offset * step
            if price <= 0:
                continue
            key = (round(price, 8), "round_number")
            if key in seen:
                continue
            seen.add(key)
            items.append(TargetCandidate(price, "round_number", "level", "", None))
    return items


def recognized_levels(
    recognized_structures: Sequence[Mapping[str, object]],
    *,
    default_timeframe: str,
) -> list[TargetCandidate]:
    """提取自动识别出的高分结构关键价位，仅馈入宽目标参考阶梯（不创建竞争执行方案）。"""
    items: list[TargetCandidate] = []
    for entry in recognized_structures:
        family = str(entry.get("family") or "")
        if family not in _RECOGNIZED_STRUCTURAL_FAMILIES:
            continue
        price = to_float(str(entry.get("reference_price") or ""))
        if price is None or not math.isfinite(price) or price <= 0:
            continue
        direction = str(entry.get("direction") or "")
        kind: TargetKind = (
            "high" if direction == "bearish" else "low" if direction == "bullish" else "level"
        )
        tf = str(entry.get("timeframe") or default_timeframe)
        title = str(entry.get("title") or family)
        items.append(TargetCandidate(price, "recognized_structure", kind, tf, title[:80]))
    return items


def build_target_ladder(
    *,
    snapshot: MarketAnalysisSnapshot,
    windows: Sequence[MultiWindowStructure],
    references: Sequence[MarketAnalysisSnapshot] = (),
    recognized_structures: Sequence[Mapping[str, object]] = (),
    atr: float | None = None,
) -> list[TargetCandidate]:
    """主周期 + 参考周期的宽结构/量度/识别结构/整数关，去重后按价格升序。"""
    structural = major_swings(snapshot, source="wide_structure")
    reference = reference_levels(references)
    measured = measured_moves(snapshot, windows)
    recognized = recognized_levels(recognized_structures, default_timeframe=snapshot.timeframe)
    anchors = [float(snapshot.candles[-1].close)] if snapshot.candles else []
    anchors.extend(item.price for item in structural + reference + measured + recognized)
    rounds = round_levels(anchors)
    merged = _dedupe([*structural, *reference, *measured, *recognized, *rounds], atr=atr)
    return sorted(merged, key=lambda item: item.price)


def wide_targets(
    ladder: Sequence[TargetCandidate],
    *,
    direction: TradeDirection,
    entry: float,
    atr: float | None,
    near_distance: float | None,
) -> list[TargetCandidate]:
    """入场一侧、距离够"宽"的目标，按来源优先级 + 距离排序。

    "够宽"是两种判据取更严的那个：距入场至少 `1.5 × 近端目标距离`，且至少 `2×ATR`；
    没有近端目标时只要求 `2×ATR`。这样整数关不会因为恰好落在近端区间里就被当成趋势目标。
    """
    threshold = _wide_threshold(atr=atr, near_distance=near_distance)
    items = [
        item
        for item in ladder
        if _is_target_side(item, direction, entry) and abs(item.price - entry) >= threshold
    ]
    return sorted(
        items,
        key=lambda item: (SOURCE_PRIORITY[item.source], abs(item.price - entry)),
    )


def invalidation_candidates(
    ladder: Sequence[TargetCandidate],
    *,
    direction: TradeDirection,
    entry: float,
    atr: float | None,
    buffer: float | None,
    zone_outer: float | None = None,
) -> list[TargetCandidate]:
    """入场带外侧、距离在 0.3–3.0 ATR 内的主要摆动低/高（越近越优先，绝不落在入场区间内部）。"""
    if atr is None or atr <= 0:
        return []
    long_bound = min(entry, zone_outer) if zone_outer is not None else entry
    short_bound = max(entry, zone_outer) if zone_outer is not None else entry
    candidates: list[TargetCandidate] = []
    for item in ladder:
        if item.kind not in {"low", "high"}:
            continue
        if item.source not in {"wide_structure", "reference_timeframe"}:
            continue
        if direction == "long":
            if item.kind != "low" or item.price > long_bound or item.price >= entry:
                continue
            stop = item.price - (buffer or 0.0)
            if stop >= long_bound:
                continue
            distance = entry - stop
        else:
            if item.kind != "high" or item.price < short_bound or item.price <= entry:
                continue
            stop = item.price + (buffer or 0.0)
            if stop <= short_bound:
                continue
            distance = stop - entry
        if 0.3 * atr <= distance <= 3.0 * atr:
            candidates.append(item)
    # 距离优先、来源只作平局键：这是"离入场最近的主要摆动低/高"，不是"最优先来源里
    # 随便那一个"。按来源优先会让 600 根窗口里一个 3 ATR 外的摆动压过参考周期 0.5 ATR
    # 的摆动，止损因此被推远、rr 被撑大——那正是这一档最该避免的假精度。
    return sorted(
        candidates,
        key=lambda item: (
            abs(item.price - entry),
            SOURCE_PRIORITY[item.source],
        ),
    )


def _wide_threshold(*, atr: float | None, near_distance: float | None) -> float:
    atr_part = WIDE_TARGET_ATR_MULTIPLE * (atr or 0.0)
    near_part = (
        WIDE_TARGET_DISTANCE_MULTIPLE * near_distance
        if near_distance is not None and near_distance > 0
        else 0.0
    )
    return max(atr_part, near_part)


def _is_target_side(item: TargetCandidate, direction: TradeDirection, entry: float) -> bool:
    if direction == "long":
        return item.kind in {"high", "level"} and item.price > entry
    return item.kind in {"low", "level"} and item.price < entry


def _round_step(anchor: float) -> float:
    magnitude = float(10 ** math.floor(math.log10(anchor)))
    return magnitude / 10


def _dedupe(items: Sequence[TargetCandidate], *, atr: float | None) -> list[TargetCandidate]:
    tolerance = max(
        0.001 * max(item.price for item in items) if items else 0.0,
        (atr or 0.0) * 0.1,
    )
    kept: list[TargetCandidate] = []
    for item in sorted(items, key=lambda candidate: SOURCE_PRIORITY[candidate.source]):
        if any(abs(item.price - existing.price) <= tolerance for existing in kept):
            continue
        kept.append(item)
    return kept


def _window_ranges_from_structure(
    windows: Sequence[MultiWindowStructure],
) -> list[tuple[int, float, float]]:
    ranges: list[tuple[int, float, float]] = []
    for window in windows:
        high = to_float(window.resistance_zone.upper)
        low = to_float(window.support_zone.lower)
        if high is None or low is None or high <= low:
            continue
        ranges.append((window.window, high, low))
    return ranges


def _window_ranges_from_candles(
    snapshot: MarketAnalysisSnapshot,
) -> list[tuple[int, float, float]]:
    highs = [float(candle.high) for candle in snapshot.candles]
    lows = [float(candle.low) for candle in snapshot.candles]
    ranges: list[tuple[int, float, float]] = []
    for window in (20, 50, 100, 200):
        if len(highs) < window:
            continue
        high = max(highs[-window:])
        low = min(lows[-window:])
        ranges.append((window, high, low))
    return ranges
