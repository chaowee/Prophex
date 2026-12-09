"""射线族：江恩角度线、斐波那契扇形。

两件工具共用"从原点按一组斜率向右发射线"的几何：江恩以尺度点定的 1×1 为基准，按倍数向
正反两束展开；扇形按趋势线纵高的斐波那契分割，只往趋势一侧发。读数给 `as_of` 时每条射线
的线价与距现价百分比，**不承诺屏幕角度**——不等比轴上角度没有意义，斜率按每根 bar 算。

两张档位表与前端的 `GANN_SLOPE_MULTIPLIERS` / `FIB_FAN_LEVELS` 逐值相同，由
`scripts/gates/gate-contract.node-test.mjs` 钉住：改一端必须改另一端，否则读数会说到画布上没有的线。

同 bar 原点/尺度点按时间空间算基准斜率；时间相同才是 `zero_time_span`。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Final

from prophex_gateway.contracts import SHARED_CONSTANTS, decimal_tuple
from prophex_gateway.models.chart_objects import NO_BASIS_PRICE
from prophex_gateway.services.infra.price_decimal import plain_decimal_str

from .primitives import (
    Anchor,
    Bars,
    Reader,
    ReaderFlags,
    distance_and_side_from_basis,
    line_at,
    line_at_time,
    quantum_for,
    require_indexed,
    slope_between,
    slope_per_bar_from_times,
    slope_text,
)

GANN_SLOPE_MULTIPLIERS: Final[tuple[tuple[str, Decimal], ...]] = tuple(
    (entry["label"], Decimal(entry["multiplier"]))
    for entry in SHARED_CONSTANTS["fans"]["gann_slope_multipliers"]
)
"""江恩倍数：`1×8` = 每 8 根 1 个价格单位（最缓），`8×1` = 每根 8 个单位（最陡）。"""

FIB_FAN_LEVELS: Final[tuple[Decimal, ...]] = decimal_tuple(
    SHARED_CONSTANTS["fans"]["fib_fan_levels"]
)
"""扇形的档位 = 回撤档去掉 0 档；100% 就是趋势线本身。"""


def _gann_fan(
    anchors: tuple[Anchor, ...], bars: Bars
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    reason = require_indexed(anchors)
    if reason is not None:
        return {}, reason, ReaderFlags()
    origin, scale = anchors
    base, collapsed, reason = _fan_slope(origin, scale, bars)
    if reason is not None:
        return {}, reason, ReaderFlags()
    assert base is not None
    quantum = quantum_for([origin.price, scale.price])
    flags = ReaderFlags(time_span_collapsed=collapsed)
    if origin.time is None or scale.time is None:
        return {}, "unreadable_anchor", flags
    if origin.time >= bars.as_of_close_time or scale.time < origin.time:
        return (
            {
                "domain": "fan",
                "origin_price": plain_decimal_str(origin.price),
                "base_slope_per_bar": slope_text(base),
                "lines": [],
            },
            "outside_ray_domain",
            flags,
        )
    lines: list[dict[str, Any]] = []
    for label, multiplier in GANN_SLOPE_MULTIPLIERS:
        # 正反两束的顺序与前端 `flatMap` 一致：先过尺度点那一侧，再镜像。
        lines.append(_gann_line(label, "base", base * multiplier, origin, bars, quantum, collapsed))
        lines.append(
            _gann_line(label, "mirror", -base * multiplier, origin, bars, quantum, collapsed)
        )
    return (
        {
            "domain": "fan",
            "origin_price": plain_decimal_str(origin.price),
            "base_slope_per_bar": slope_text(base),
            "lines": lines,
        },
        None if bars.current_price is not None else NO_BASIS_PRICE,
        flags,
    )


def _fibonacci_fan(
    anchors: tuple[Anchor, ...],
    bars: Bars,
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    reason = require_indexed(anchors)
    if reason is not None:
        return {}, reason, ReaderFlags()
    origin, trend = anchors
    base, collapsed, reason = _fan_slope(origin, trend, bars)
    if reason is not None:
        return {}, reason, ReaderFlags()
    assert base is not None
    quantum = quantum_for([origin.price, trend.price])
    flags = ReaderFlags(time_span_collapsed=collapsed)
    if origin.time is None or trend.time is None:
        return {}, "unreadable_anchor", flags
    if origin.time >= bars.as_of_close_time or trend.time < origin.time:
        return (
            {
                "domain": "fan",
                "origin_price": plain_decimal_str(origin.price),
                "base_slope_per_bar": slope_text(base),
                "lines": [],
            },
            "outside_ray_domain",
            flags,
        )
    lines: list[dict[str, Any]] = []
    for level in FIB_FAN_LEVELS:
        slope = base * level
        line_price = _fan_price_at_as_of(origin, slope, bars, quantum, collapsed)
        distance, side = distance_and_side_from_basis(bars, line_price, quantum)
        lines.append(
            {
                "level": plain_decimal_str(level),
                "label": f"{level * 100:.1f}%",
                "slope_per_bar": slope_text(slope),
                "line_price": plain_decimal_str(line_price),
                # 线价为 0 时百分比距离没有定义；线价本身可见，不再造一个原因。
                "distance_pct": distance,
                "side": side,
            }
        )
    return (
        {
            "domain": "fan",
            "origin_price": plain_decimal_str(origin.price),
            "base_slope_per_bar": slope_text(base),
            "lines": lines,
        },
        None if bars.current_price is not None else NO_BASIS_PRICE,
        flags,
    )


def _fan_slope(
    origin: Anchor,
    scale: Anchor,
    bars: Bars,
) -> tuple[Decimal | None, bool, str | None]:
    price_scale = bars.price_scale
    if price_scale == "log" and (origin.price <= 0 or scale.price <= 0):
        return None, False, "non_positive_log_anchor"
    if origin.index == scale.index and origin.exact_index == scale.exact_index:
        slope = slope_per_bar_from_times(origin, scale, bars.interval_ms, scale=price_scale)
        if slope is None:
            return None, False, "zero_time_span"
        if not bars.is_contiguous:
            return None, False, "non_contiguous_snapshot"
        return slope, True, None
    slope = slope_between(origin, scale, scale=price_scale)
    if slope is None:
        return None, False, "zero_time_span"
    return slope, False, None


def _fan_price_at_as_of(
    origin: Anchor,
    slope: Decimal,
    bars: Bars,
    quantum: Decimal,
    collapsed: bool,
) -> Decimal:
    if collapsed:
        return line_at_time(
            origin, slope, bars.times[-1], bars.interval_ms, quantum, scale=bars.price_scale
        )
    return line_at(origin, slope, bars.last_index, quantum, scale=bars.price_scale)


def _gann_line(
    label: str,
    branch: str,
    slope: Decimal,
    origin: Anchor,
    bars: Bars,
    quantum: Decimal,
    collapsed: bool,
) -> dict[str, Any]:
    line_price = _fan_price_at_as_of(origin, slope, bars, quantum, collapsed)
    distance, side = distance_and_side_from_basis(bars, line_price, quantum)
    return {
        "label": label,
        "branch": branch,
        "slope_per_bar": slope_text(slope),
        "line_price": plain_decimal_str(line_price),
        "distance_pct": distance,
        "side": side,
    }


READERS: Final[dict[str, Reader]] = {
    "gann_fan": _gann_fan,
    "fibonacci_fan": _fibonacci_fan,
}
