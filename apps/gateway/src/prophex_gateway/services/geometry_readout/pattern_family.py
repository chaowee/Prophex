"""折线族：谐波、形态轮廓、艾略特推动/修正。

谐波只量四条腿的实测比例与交替方向，**不判族、不投影 PRZ**：族带表是画布上的辅助判断，
不是市场事实，网关不复刻第二份。形态轮廓把两条边界各自投影到 `as_of`；艾略特只给相邻点
之间的有符号价差，不做浪型判定。

形态轮廓的上下两条边界各自可能是同 bar 两锚点：时间不同就按时间空间算斜率，
时间相同才是 `zero_time_span`。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Final

from prophex_gateway.models.chart_objects import NO_BASIS_PRICE
from prophex_gateway.services.infra.price_decimal import plain_decimal_str, ratio_value

from .primitives import (
    Anchor,
    Bars,
    Reader,
    ReaderFlags,
    coord_of,
    line_at,
    line_at_time,
    price_position,
    quantize,
    quantum_for,
    require_indexed,
    slope_between,
    slope_per_bar_from_times,
    slope_text,
)

_HARMONIC_RATIO_PLACES: Final = 4
_ELLIOTT_LABELS: Final[dict[str, tuple[str, ...]]] = {
    "elliott_impulse": ("1", "2", "3", "4", "5"),
    "elliott_correction": ("A", "B", "C"),
}


def _harmonic(
    anchors: tuple[Anchor, ...], bars: Bars
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    x, a, b, c, d = (anchor.price for anchor in anchors)
    xa = abs(x - a)
    ab = abs(a - b)
    bc = abs(b - c)
    xc = abs(x - c)
    ratios: dict[str, float | None] = {
        "ab_xa": None if xa == 0 else ratio_value(ab / xa, places=_HARMONIC_RATIO_PLACES),
        "bc_ab": None if ab == 0 else ratio_value(bc / ab, places=_HARMONIC_RATIO_PLACES),
        "cd_bc": None if bc == 0 else ratio_value(abs(c - d) / bc, places=_HARMONIC_RATIO_PLACES),
        "ad_xa": None if xa == 0 else ratio_value(abs(a - d) / xa, places=_HARMONIC_RATIO_PLACES),
        "cd_xc": None if xc == 0 else ratio_value(abs(c - d) / xc, places=_HARMONIC_RATIO_PLACES),
    }
    concrete_times = [anchor.time for anchor in anchors if anchor.time is not None]
    non_monotonic = len(concrete_times) == len(anchors) and any(
        concrete_times[i] >= concrete_times[i + 1] for i in range(len(concrete_times) - 1)
    )
    zero_leg = xa == 0 or ab == 0 or bc == 0
    bullish = None if non_monotonic else _harmonic_bullish(x, a, b, c, d)
    reason = "zero_leg" if zero_leg else ("non_monotonic_anchors" if non_monotonic else None)
    return (
        {
            "domain": "polyline",
            "ratios": ratios,
            "bullish": bullish,
        },
        reason,
        ReaderFlags(),
    )


def _harmonic_bullish(
    x: Decimal,
    a: Decimal,
    b: Decimal,
    c: Decimal,
    d: Decimal,
) -> bool | None:
    """X<A 即看涨；严格交替才给方向，否则 null（比例仍然照给）。"""
    if x == a:
        return None
    if x < a:
        return True if b < a and c > b and d < c else None
    return False if b > a and c < b and d > c else None


def _pattern_outline(
    anchors: tuple[Anchor, ...],
    bars: Bars,
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    reason = require_indexed(anchors)
    if reason is not None:
        return {}, reason, ReaderFlags()
    upper_start, upper_end, lower_start, lower_end = anchors
    upper_slope, upper_collapsed, upper_reason = _pair_slope(upper_start, upper_end, bars)
    if upper_reason is not None:
        return {}, upper_reason, ReaderFlags()
    lower_slope, lower_collapsed, lower_reason = _pair_slope(lower_start, lower_end, bars)
    if lower_reason is not None:
        return {}, lower_reason, ReaderFlags()
    assert upper_slope is not None and lower_slope is not None
    quantum = quantum_for([upper_start.price, upper_end.price, lower_start.price, lower_end.price])
    upper_price = _pair_price_at_as_of(upper_start, upper_slope, bars, quantum, upper_collapsed)
    lower_price = _pair_price_at_as_of(lower_start, lower_slope, bars, quantum, lower_collapsed)
    # 收敛形态越过交点（Apex）后上下轨发生倒挂，不再作为有效收敛区间判定位置；
    # 必须在同一参考 x 坐标处比较初始张口，避免跨时间戳相减在斜楔形上造成假阳性与假阴性。
    if upper_collapsed or lower_collapsed:
        assert (
            upper_start.time is not None
            and upper_end.time is not None
            and lower_start.time is not None
            and lower_end.time is not None
        )
        ref_time = max(min(upper_start.time, upper_end.time), min(lower_start.time, lower_end.time))
        upper_ref = _pair_price_at_time(upper_start, upper_slope, ref_time, bars, quantum)
        lower_ref = _pair_price_at_time(lower_start, lower_slope, ref_time, bars, quantum)
    else:
        ref_coord = max(
            min(coord_of(upper_start), coord_of(upper_end)),
            min(coord_of(lower_start), coord_of(lower_end)),
        )
        upper_ref = line_at(upper_start, upper_slope, ref_coord, quantum, scale=bars.price_scale)
        lower_ref = line_at(lower_start, lower_slope, ref_coord, quantum, scale=bars.price_scale)
    initial_gap = upper_ref - lower_ref
    current_gap = upper_price - lower_price
    past_apex = (initial_gap > 0 and current_gap < 0) or (initial_gap < 0 and current_gap > 0)
    if past_apex:
        return (
            {
                "domain": "polyline",
                "upper_line_price": plain_decimal_str(upper_price),
                "lower_line_price": plain_decimal_str(lower_price),
                "width": plain_decimal_str(quantize(abs(upper_price - lower_price), quantum)),
                "position": None,
                "upper_slope_per_bar": slope_text(upper_slope),
                "lower_slope_per_bar": slope_text(lower_slope),
            },
            "past_apex",
            ReaderFlags(time_span_collapsed=upper_collapsed or lower_collapsed),
        )
    position = (
        None
        if bars.current_price is None
        else price_position(bars.current_price, upper_price, lower_price)
    )
    return (
        {
            "domain": "polyline",
            "upper_line_price": plain_decimal_str(upper_price),
            "lower_line_price": plain_decimal_str(lower_price),
            "width": plain_decimal_str(quantize(abs(upper_price - lower_price), quantum)),
            "position": position,
            "upper_slope_per_bar": slope_text(upper_slope),
            "lower_slope_per_bar": slope_text(lower_slope),
        },
        None if position is not None else NO_BASIS_PRICE,
        ReaderFlags(time_span_collapsed=upper_collapsed or lower_collapsed),
    )


def _pair_slope(
    first: Anchor,
    second: Anchor,
    bars: Bars,
) -> tuple[Decimal | None, bool, str | None]:
    scale = bars.price_scale
    if scale == "log" and (first.price <= 0 or second.price <= 0):
        return None, False, "non_positive_log_anchor"
    if first.index == second.index and first.exact_index == second.exact_index:
        slope = slope_per_bar_from_times(first, second, bars.interval_ms, scale=scale)
        if slope is None:
            return None, False, "zero_time_span"
        if not bars.is_contiguous:
            return None, False, "non_contiguous_snapshot"
        return slope, True, None
    slope = slope_between(first, second, scale=scale)
    if slope is None:
        return None, False, "zero_time_span"
    return slope, False, None


def _pair_price_at_as_of(
    anchor: Anchor,
    slope: Decimal,
    bars: Bars,
    quantum: Decimal,
    collapsed: bool,
) -> Decimal:
    if collapsed:
        return line_at_time(
            anchor, slope, bars.times[-1], bars.interval_ms, quantum, scale=bars.price_scale
        )
    return line_at(anchor, slope, bars.last_index, quantum, scale=bars.price_scale)


def _pair_price_at_time(
    anchor: Anchor,
    slope: Decimal,
    time: datetime,
    bars: Bars,
    quantum: Decimal,
) -> Decimal:
    return line_at_time(anchor, slope, time, bars.interval_ms, quantum, scale=bars.price_scale)


def _elliott(
    anchors: tuple[Anchor, ...],
    labels: tuple[str, ...],
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    quantum = quantum_for([anchor.price for anchor in anchors])
    legs = [
        {
            "from": labels[index],
            "to": labels[index + 1],
            "delta": plain_decimal_str(
                quantize(anchors[index + 1].price - anchors[index].price, quantum)
            ),
        }
        for index in range(len(labels) - 1)
    ]
    return {"domain": "polyline", "legs": legs}, None, ReaderFlags()


def _impulse(
    anchors: tuple[Anchor, ...], bars: Bars
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    return _elliott(anchors, _ELLIOTT_LABELS["elliott_impulse"])


def _correction(
    anchors: tuple[Anchor, ...], bars: Bars
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    return _elliott(anchors, _ELLIOTT_LABELS["elliott_correction"])


READERS: Final[dict[str, Reader]] = {
    "harmonic": _harmonic,
    "pattern_outline": _pattern_outline,
    "elliott_impulse": _impulse,
    "elliott_correction": _correction,
}
