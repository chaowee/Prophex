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

    upper_from_window = (
        primary_upper is not None
        and window_high is not None
        and _matches_rounded_bound(window_high, primary_upper)
    )
    lower_from_window = (
        primary_lower is not None
        and window_low is not None
        and _matches_rounded_bound(window_low, primary_lower)
    )

    resolved_upper = window_high if upper_from_window else primary_upper
    if upper_from_window and window_high is not None:
        tail_highs = [val for val in highs[tail_start:] if val is not None]
        if tail_highs and max(tail_highs) >= window_high:
            for idx in range(tail_start, len(candles)):
                current_high = highs[idx]
                if current_high is None:
                    continue
                prior_highs = [val for val in highs[idx - window : idx] if val is not None]
                if len(prior_highs) >= 2 and current_high > max(prior_highs):
                    resolved_upper = max(prior_highs)
                    break

    resolved_lower = window_low if lower_from_window else primary_lower
    if lower_from_window and window_low is not None:
        tail_lows = [val for val in lows[tail_start:] if val is not None]
        if tail_lows and min(tail_lows) <= window_low:
            for idx in range(tail_start, len(candles)):
                current_low = lows[idx]
                if current_low is None:
                    continue
                prior_lows = [val for val in lows[idx - window : idx] if val is not None]
                if len(prior_lows) >= 2 and current_low < min(prior_lows):
                    resolved_lower = min(prior_lows)
                    break

    if (
        resolved_lower is not None
        and resolved_upper is not None
        and resolved_upper <= resolved_lower
    ):
        return primary_lower, primary_upper
    return resolved_lower, resolved_upper
