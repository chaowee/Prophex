"""线族：水平线、射线、趋势线、平行通道。

`trend_line` 是线段、`ray` 才是射线；水平线的 `time`、垂直线（无读数）的 `price` 都不带几何
意义。读数的 `as_of` 取本次 `analysis_main` 的末根已收盘 K，线价在 bar index 空间算；
距离与上下侧以现价基准（`Bars.current_price`）算，取不到时省略并带 `NO_BASIS_PRICE`。

未来锚点只投最后一根已收盘 K 之后的部分；同 bar 两锚点按时间空间算斜率，标
`time_span_collapsed`。线段的域仍由两端时间决定：`as_of` 在起点前是 `segment_not_started`，
在终点后是 `segment_ended`，只有落在两端之间才给当前线价。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Final

from prophex_gateway.models.chart_objects import NO_BASIS_PRICE
from prophex_gateway.services.infra.price_decimal import plain_decimal_str

from .primitives import (
    Anchor,
    Bars,
    Reader,
    ReaderFlags,
    coord_of,
    coord_to_price,
    distance_and_side_from_basis,
    index_of,
    line_at,
    line_at_time,
    price_coord,
    quantize,
    quantum_for,
    require_indexed,
    slope_between,
    slope_per_bar_from_times,
    slope_text,
)


def _horizontal(
    anchors: tuple[Anchor, ...], bars: Bars
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    quantum = quantum_for([anchors[0].price])
    distance, side = distance_and_side_from_basis(bars, anchors[0].price, quantum)
    return (
        {
            "domain": "horizontal",
            "price": plain_decimal_str(anchors[0].price),
            "distance_pct": distance,
            "side": side,
        },
        NO_BASIS_PRICE if bars.current_price is None else _distance_reason(distance),
        ReaderFlags(),
    )


def _distance_reason(distance: float | None) -> str | None:
    return "zero_line_price" if distance is None else None


def _ray(anchors: tuple[Anchor, ...], bars: Bars) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    reason = require_indexed(anchors)
    if reason is not None:
        return {}, reason, ReaderFlags()
    return _ray_readout(anchors[0], anchors[1], bars)


def _trend(
    anchors: tuple[Anchor, ...], bars: Bars
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    reason = require_indexed(anchors)
    if reason is not None:
        return {}, reason, ReaderFlags()
    return _trend_readout(anchors[0], anchors[1], bars)


def _channel(
    anchors: tuple[Anchor, ...], bars: Bars
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    reason = require_indexed(anchors)
    if reason is not None:
        return {}, reason, ReaderFlags()
    return _channel_readout(anchors[0], anchors[1], anchors[2], bars)


def _anchored_vwap(
    anchors: tuple[Anchor, ...], bars: Bars
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    reason = require_indexed(anchors)
    if reason is not None:
        return {}, reason, ReaderFlags()
    anchor_idx = index_of(anchors[0])
    if anchor_idx > bars.last_index:
        return {}, "outside_vwap_domain", ReaderFlags()
    if len(bars.closes) <= bars.last_index or len(bars.volumes) <= bars.last_index:
        return {}, "missing_ohlcv_series", ReaderFlags()
    three = Decimal(3)
    tps: list[Decimal] = []
    vols: list[Decimal] = []
    cum_pv = Decimal(0)
    cum_v = Decimal(0)
    for idx in range(anchor_idx, bars.last_index + 1):
        tp = (bars.highs[idx] + bars.lows[idx] + bars.closes[idx]) / three
        vol = bars.volumes[idx] if bars.volumes[idx] > 0 else Decimal(0)
        tps.append(tp)
        vols.append(vol)
        cum_pv += tp * vol
        cum_v += vol
    if cum_v <= 0:
        return {}, "zero_volume", ReaderFlags()
    raw_vwap = cum_pv / cum_v
    variance = sum(vol * (tp - raw_vwap) ** 2 for tp, vol in zip(tps, vols, strict=True)) / cum_v
    std = variance.sqrt() if variance > 0 else Decimal(0)
    quantum = quantum_for(
        [
            anchors[0].price,
            bars.last_close,
            bars.highs[anchor_idx],
            bars.lows[anchor_idx],
        ]
    )
    vwap_price = quantize(raw_vwap, quantum)
    upper_band = quantize(raw_vwap + std, quantum)
    lower_band = quantize(raw_vwap - std, quantum)
    distance, side = distance_and_side_from_basis(bars, vwap_price, quantum)
    values: dict[str, Any] = {
        "domain": "anchored_vwap",
        "vwap_price": plain_decimal_str(vwap_price),
        "upper_band": plain_decimal_str(upper_band),
        "lower_band": plain_decimal_str(lower_band),
        "bars_accumulated": bars.last_index - anchor_idx + 1,
        "distance_pct": distance,
        "side": side,
    }
    if bars.current_price is None:
        return values, NO_BASIS_PRICE, ReaderFlags()
    return values, _distance_reason(distance), ReaderFlags()


def _ray_readout(
    origin: Anchor,
    direction: Anchor,
    bars: Bars,
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    slope, collapsed, reason = _slope_for_pair(origin, direction, bars)
    if reason is not None:
        return {}, reason, ReaderFlags()
    assert slope is not None
    quantum = quantum_for([origin.price, direction.price])
    values: dict[str, Any] = {
        "domain": "ray",
        "slope_per_bar": slope_text(slope),
    }
    flags = ReaderFlags(time_span_collapsed=collapsed)
    if origin.time is None or direction.time is None:
        return {}, "unreadable_anchor", flags
    # as_of 收盘边界在原点之前，或方向点在原点左边：射线在 as_of 的域外，不能拿无限直线的值冒充。
    if origin.time >= bars.as_of_close_time or direction.time < origin.time:
        values.update(line_price=None, distance_pct=None, side=None)
        return values, "outside_ray_domain", flags
    line_price = _price_at_as_of(origin, slope, bars, quantum, collapsed)
    distance, side = distance_and_side_from_basis(bars, line_price, quantum)
    values.update(
        line_price=plain_decimal_str(line_price),
        distance_pct=distance,
        side=side,
    )
    if bars.current_price is None:
        return values, NO_BASIS_PRICE, flags
    return values, _distance_reason(distance), flags


def _trend_readout(
    start: Anchor,
    end: Anchor,
    bars: Bars,
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    slope, collapsed, reason = _slope_for_pair(start, end, bars)
    if reason is not None:
        return {}, reason, ReaderFlags()
    assert slope is not None
    quantum = quantum_for([start.price, end.price])
    values: dict[str, Any] = {
        "domain": "segment",
        "slope_per_bar": slope_text(slope),
        "start_price": plain_decimal_str(start.price),
        "end_price": plain_decimal_str(end.price),
    }
    flags = ReaderFlags(time_span_collapsed=collapsed)
    if start.time is None or end.time is None:
        return {}, "unreadable_anchor", flags
    low_time = min(start.time, end.time)
    high_time = max(start.time, end.time)
    # 线段域由两端时间决定：起点在末根收盘之后未开始、终点在末根开盘之前已结束；落在末根 K 线区间内视为有效。
    if low_time >= bars.as_of_close_time:
        values.update(line_price=None, distance_pct=None, side=None)
        return values, "segment_not_started", flags
    if high_time < bars.times[-1]:
        values.update(line_price=None, distance_pct=None, side=None)
        return values, "segment_ended", flags
    line_price = _price_at_as_of(start, slope, bars, quantum, collapsed)
    distance, side = distance_and_side_from_basis(bars, line_price, quantum)
    values.update(
        line_price=plain_decimal_str(line_price),
        distance_pct=distance,
        side=side,
    )
    if bars.current_price is None:
        return values, NO_BASIS_PRICE, flags
    return values, _distance_reason(distance), flags


def _channel_readout(
    start: Anchor,
    end: Anchor,
    boundary: Anchor,
    bars: Bars,
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    slope, collapsed, reason = _slope_for_pair(start, end, bars)
    if reason is not None:
        return {}, reason, ReaderFlags()
    assert slope is not None
    quantum = quantum_for([start.price, end.price, boundary.price])
    flags = ReaderFlags(time_span_collapsed=collapsed)
    if start.time is None or boundary.time is None:
        return {}, "unreadable_anchor", flags
    scale = bars.price_scale
    start_coord = price_coord(start.price, scale)
    boundary_coord = price_coord(boundary.price, scale)
    if start_coord is None or boundary_coord is None:
        return {}, "non_positive_log_anchor", flags
    if collapsed:
        baseline_at_boundary = line_at_time(
            start, slope, boundary.time, bars.interval_ms, quantum, scale=scale
        )
        baseline_coord_at_boundary = price_coord(baseline_at_boundary, scale)
        assert baseline_coord_at_boundary is not None
        base_at_as_of = _price_at_as_of(start, slope, bars, quantum, collapsed)
        base_coord_at_as_of = price_coord(base_at_as_of, scale)
        assert base_coord_at_as_of is not None
    else:
        baseline_coord_at_boundary = start_coord + slope * (coord_of(boundary) - coord_of(start))
        base_coord_at_as_of = start_coord + slope * (Decimal(bars.last_index) - coord_of(start))
        base_at_as_of = quantize(coord_to_price(base_coord_at_as_of, scale), quantum)
    offset_coord = boundary_coord - baseline_coord_at_boundary
    if offset_coord == 0:
        return (
            {"domain": "channel", "slope_per_bar": slope_text(slope)},
            "zero_channel_width",
            flags,
        )
    # 通道线横贯整幅；在线性/对数坐标空间中保持恒定垂直偏移。
    parallel_at_as_of = quantize(coord_to_price(base_coord_at_as_of + offset_coord, scale), quantum)
    width = abs(parallel_at_as_of - base_at_as_of)
    low, high = sorted((base_at_as_of, parallel_at_as_of))
    position = (
        None
        if bars.current_price is None
        else (
            "below"
            if bars.current_price < low
            else ("above" if bars.current_price > high else "inside")
        )
    )
    return (
        {
            "domain": "channel",
            "base_line_price": plain_decimal_str(quantize(base_at_as_of, quantum)),
            "parallel_line_price": plain_decimal_str(quantize(parallel_at_as_of, quantum)),
            "width": plain_decimal_str(quantize(width, quantum)),
            "slope_per_bar": slope_text(slope),
            "position": position,
        },
        None if position is not None else NO_BASIS_PRICE,
        flags,
    )


def _slope_for_pair(
    first: Anchor,
    second: Anchor,
    bars: Bars,
) -> tuple[Decimal | None, bool, str | None]:
    """同一根分析 bar 用时间空间；不同 bar 用 bar index。"""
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


def _price_at_as_of(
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


READERS: Final[dict[str, Reader]] = {
    "horizontal_line": _horizontal,
    "ray": _ray,
    "trend_line": _trend,
    "parallel_channel": _channel,
    "anchored_vwap": _anchored_vwap,
}
