"""突破/假突破判定专用的先验参考箱体还原。

为什么需要它：
`TechnicalAnalysisService` 产出的 `primary.support_zone.lower` / `primary.resistance_zone.upper`
取自包含最新 K 线在内的 `[-20:]` 闭区间极值。当最近几根观察窗内真的发生了向上突破或向下跌破时，
突破那根 K 线自己的最高/最低价会直接把 20 根箱体上下沿顶高/压低到突破极值本身，导致下游
`close > edge + 0.3 * atr` 与 `SegmentContext` 的 `above / below / departure` 发生自包含锁死。

本函数仅在 `primary` 边界确实由近期观察尾窗自身极值刷新时，回退提取该次越界发生前紧邻的
`window` 根先验高低边界；箱内震荡或短样本场景原样保留 `primary` 边界。
"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.models.technical import MarketSnapshotCandle
from prophex_gateway.services.deterministic.values import to_float

_ROUND4_HALF_ULP = 5e-5 + 1e-12


def _matches_rounded_bound(unrounded: float, bound: float) -> bool:
    """`TechnicalAnalysisService` 的区间外沿按 4 位小数格式化，半个末位刻度内即同源极值。"""
    return abs(unrounded - bound) <= max(_ROUND4_HALF_ULP, abs(bound) * 1e-6)


def _refine_window_bound(
    levels: Sequence[float | None],
    *,
    window: int,
    tail_start: int,
    bound: float,
    upward: bool,
) -> float:
    """边界由尾窗极值刷新时，回退到首次越界根之前 `window` 根的先验极值。"""
    tail = [val for val in levels[tail_start:] if val is not None]
    if upward:
        if not tail or max(tail) < bound:
            return bound
        for idx in range(tail_start, len(levels)):
            current = levels[idx]
            if current is None:
                continue
            prior = [val for val in levels[idx - window : idx] if val is not None]
            if len(prior) >= 2 and current > max(prior):
                return max(prior)
        return bound
    if not tail or min(tail) > bound:
        return bound
    for idx in range(tail_start, len(levels)):
        current = levels[idx]
        if current is None:
            continue
        prior = [val for val in levels[idx - window : idx] if val is not None]
        if len(prior) >= 2 and current < min(prior):
            return min(prior)
    return bound


def _bound_from_window(bound: float | None, window_value: float | None) -> bool:
    return (
        bound is not None
        and window_value is not None
        and _matches_rounded_bound(window_value, bound)
    )


def prior_reference_box(
    candles: Sequence[MarketSnapshotCandle],
    *,
    primary_lower: float | None,
    primary_upper: float | None,
    window: int = 20,
    lookback_bars: int = 12,
) -> tuple[float | None, float | None]:
    """还原观察尾窗越界前的先验箱体 `(lower, upper)`。"""
    if len(candles) <= window or lookback_bars <= 0:
        return primary_lower, primary_upper

    highs = [to_float(candle.high) for candle in candles]
    lows = [to_float(candle.low) for candle in candles]
    window_high_vals = [val for val in highs[-window:] if val is not None]
    window_low_vals = [val for val in lows[-window:] if val is not None]
    window_high = max(window_high_vals) if window_high_vals else None
    window_low = min(window_low_vals) if window_low_vals else None
    effective_lookback = min(lookback_bars, max(window - 1, 1))
    tail_start = max(window, len(candles) - effective_lookback)

    resolved_upper = primary_upper
    if window_high is not None and _bound_from_window(primary_upper, window_high):
        resolved_upper = _refine_window_bound(
            highs, window=window, tail_start=tail_start, bound=window_high, upward=True
        )

    resolved_lower = primary_lower
    if window_low is not None and _bound_from_window(primary_lower, window_low):
        resolved_lower = _refine_window_bound(
            lows, window=window, tail_start=tail_start, bound=window_low, upward=False
        )

    if (
        resolved_lower is not None
        and resolved_upper is not None
        and resolved_upper <= resolved_lower
    ):
        return primary_lower, primary_upper
    return resolved_lower, resolved_upper
