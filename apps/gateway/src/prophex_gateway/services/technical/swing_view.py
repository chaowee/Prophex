"""`multi_window_structure` 的摆动呈现：极值判断在 `pivots.local_extremes`，这里只做形状。

从 `technical_analysis_service` 拆出来的（那一支撞了 750 行预算）。留在这一层的三件事都是
呈现口径，不是结构定义：`len < 7` 的守卫、按窗口宽度取的 `width` 启发式（20/50/100/200 根
窗口要看的尺度不同），以及"最近 `SWING_POINT_LIMIT` 个"上限与 `_format_number` 的价格格式。

`with_labels` 只给 `window == 20` 那条开：标签是**同一窗口自己的序列**里同向前一个极值的
比较，不跨窗口；其余窗口 `label` 恒为 `None`（未标注，不是判不出来）。标签在"最近 5 个"
截断**之前**算完——第一个被保留下来的点仍然有前值可比。
"""

from __future__ import annotations

from prophex_gateway.contracts.generated import (
    SwingLabel,
)
from prophex_gateway.models.technical import SwingPoint
from prophex_gateway.services.infra.pivots import (
    SWING_POINT_LIMIT,
    local_extremes,
    swing_direction,
)
from prophex_gateway.services.technical.indicators import _format_number


def window_swings(values: list[float], mode: str, *, with_labels: bool = False) -> list[SwingPoint]:
    direction = swing_direction(mode)
    if direction is None or len(values) < 7:
        return []
    width = max(2, min(len(values) // 10, 5))
    extremes = local_extremes(values, range(len(values)), window=width, direction=direction)
    labels = swing_labels(values, extremes, direction) if with_labels else None
    points = [
        SwingPoint(
            price=_format_number(values[index]) or "0.0000",
            index_offset=len(values) - 1 - index,
            label=labels[position] if labels is not None else None,
        )
        for position, index in enumerate(extremes)
    ]
    return points[-SWING_POINT_LIMIT:]


def swing_labels(
    values: list[float], extremes: tuple[int, ...], direction: str
) -> list[SwingLabel | None]:
    """同向相邻极值的严格比较：更高/更低才有标签。

    相等（平台）与第一个点都给 `None`：平台既不是更高的高点也不是更低的高点，编一个方向
    就是把没有的事写成读数。`direction` 只可能是 `"high"` / `"low"`（`swing_direction` 已收窄）。
    """
    labels: list[SwingLabel | None] = []
    previous: float | None = None
    for index in extremes:
        price = values[index]
        if previous is None or price == previous:
            labels.append(None)
        elif direction == "high":
            labels.append("HH" if price > previous else "LH")
        else:
            labels.append("HL" if price > previous else "LL")
        previous = price
    return labels
