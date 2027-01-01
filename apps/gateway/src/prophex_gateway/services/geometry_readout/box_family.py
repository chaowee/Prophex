"""盒子族：矩形、测量、风险收益比。

三件工具的价格几何都不依赖锚点时间：矩形取上下界，测量取起止价差，风险收益比取三价。
`measure` 的根数需要两端都映射到 bar；映射不到时只把 `bar_span` 置空并说明原因，
价差与百分比照给。未来锚点 投影；同 bar 的 `bar_span=0` 仍给价差。
"""

from __future__ import annotations

from typing import Any, Final

from prophex_gateway.models.chart_objects import NO_BASIS_PRICE
from prophex_gateway.services.infra.price_decimal import pct_value, plain_decimal_str, ratio_value

from .primitives import (
    Anchor,
    Bars,
    Reader,
    ReaderFlags,
    index_of,
    price_position,
    quantize,
    quantum_for,
    require_indexed,
)


def _rectangle(
    anchors: tuple[Anchor, ...], bars: Bars
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    first, second = anchors[0].price, anchors[1].price
    upper, lower = max(first, second), min(first, second)
    quantum = quantum_for([first, second])
    # 只回答现价相对上下界的位置；矩形的时间范围不在这个字段里。
    position = (
        None if bars.current_price is None else price_position(bars.current_price, upper, lower)
    )
    return (
        {
            "domain": "box",
            "upper_price": plain_decimal_str(upper),
            "lower_price": plain_decimal_str(lower),
            "height": plain_decimal_str(quantize(upper - lower, quantum)),
            "position": position,
        },
        None if position is not None else NO_BASIS_PRICE,
        ReaderFlags(),
    )


def _measure(
    anchors: tuple[Anchor, ...], bars: Bars
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    start, end = anchors[0], anchors[1]
    quantum = quantum_for([start.price, end.price])
    delta = end.price - start.price
    values: dict[str, Any] = {
        "domain": "segment",
        "start_price": plain_decimal_str(start.price),
        "end_price": plain_decimal_str(end.price),
        "price_delta": plain_decimal_str(quantize(delta, quantum)),
        # 起点价为 0 时"变化百分比"没有定义；null 由可见的 start_price 本身解释。
        "change_pct": None if start.price == 0 else pct_value(delta / abs(start.price) * 100),
        "bar_span": None,
    }
    reason = require_indexed(anchors)
    if reason is not None:
        return values, reason, ReaderFlags()
    values["bar_span"] = abs(index_of(end) - index_of(start))
    flags = ReaderFlags(time_span_collapsed=start.index == end.index)
    return values, None, flags


def _risk_reward(
    anchors: tuple[Anchor, ...], bars: Bars
) -> tuple[dict[str, Any], str | None, ReaderFlags]:
    entry, target, stop = anchors[0].price, anchors[1].price, anchors[2].price
    quantum = quantum_for([entry, target, stop])
    reward = quantize(abs(target - entry), quantum)
    risk = quantize(abs(stop - entry), quantum)
    if target > entry:
        direction: str | None = "long"
    elif target < entry:
        direction = "short"
    else:
        direction = None
    same_side_stop = (direction == "long" and stop > entry) or (
        direction == "short" and stop < entry
    )
    if risk == 0:
        rr = None
        reason: str | None = "zero_risk"
    elif same_side_stop:
        rr = None
        reason = "invalid_stop_side"
    elif direction is None:
        rr = None
        reason = "zero_reward"
    else:
        rr = ratio_value(reward / risk, places=2)
        reason = None
    return (
        {
            "domain": "box",
            "entry_price": plain_decimal_str(entry),
            "target_price": plain_decimal_str(target),
            "stop_price": plain_decimal_str(stop),
            "direction": direction,
            "reward": plain_decimal_str(reward),
            "risk": plain_decimal_str(risk),
            "rr": rr,
        },
        reason,
        ReaderFlags(),
    )


READERS: Final[dict[str, Reader]] = {
    "rectangle": _rectangle,
    "measure": _measure,
    "risk_reward": _risk_reward,
}
