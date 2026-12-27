"""多周期均线簇排列与扇形发散度（泛化支持任意 >=2 条周期的 MA / EMA）。"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.contracts.generated import (
    MaFanOrder,
)
from prophex_gateway.models.technical import MaFan
from prophex_gateway.services.technical.indicators import _format_number


def ma_fan(
    latest: Sequence[float | None],
    atr: float | None,
    earlier: Sequence[float | None] | None = None,
    earlier_atr: float | None = None,
    *,
    bars_since_cross: int | None = None,
) -> MaFan:
    """按周期从快到慢排序的一组均线当前值计算排列方向与 ATR 归一化发散度。"""
    if len(latest) < 2 or any(value is None for value in latest) or atr is None or atr <= 0:
        return MaFan(available=False)
    members = [float(value) for value in latest if value is not None]
    spread = (max(members) - min(members)) / atr
    strictly_up = all(members[idx] > members[idx + 1] for idx in range(len(members) - 1))
    strictly_down = all(members[idx] < members[idx + 1] for idx in range(len(members) - 1))
    order: MaFanOrder = (
        "stacked_up" if strictly_up else "stacked_down" if strictly_down else "mixed"
    )
    change: float | None = None
    if (
        earlier is not None
        and len(earlier) == len(members)
        and earlier_atr is not None
        and earlier_atr > 0
        and all(value is not None for value in earlier)
    ):
        earlier_members = [float(value) for value in earlier if value is not None]
        earlier_spread = (max(earlier_members) - min(earlier_members)) / earlier_atr
        change = spread - earlier_spread
    return MaFan(
        order=order,
        spread_atr=_format_number(spread, 2),
        spread_change_atr=_format_number(change, 2),
        bars_since_cross=bars_since_cross,
        available=True,
    )


def bars_since_pair_cross(fast: Sequence[float | None], slow: Sequence[float | None]) -> int | None:
    """计算两条序列最近一次金叉/死叉距最后一根已收盘 bar 的根数；无交叉返回 `None`。"""
    length = min(len(fast), len(slow))
    if length < 2:
        return None
    for idx in range(length - 1, 0, -1):
        f_cur, s_cur = fast[idx], slow[idx]
        f_prev, s_prev = fast[idx - 1], slow[idx - 1]
        if f_cur is None or s_cur is None or f_prev is None or s_prev is None:
            continue
        prev_diff = f_prev - s_prev
        cur_diff = f_cur - s_cur
        if (prev_diff <= 0 and cur_diff > 0) or (prev_diff >= 0 and cur_diff < 0):
            return length - 1 - idx
    return None


def multi_series_fan(
    ordered_series: Sequence[Sequence[float | None]],
    atr_series: Sequence[float | None],
) -> MaFan:
    """对按周期升序排列的多条均线序列计算扇形排列、20 根发散度变化与快慢首对交叉距今根数。"""
    if len(ordered_series) < 2 or not atr_series:
        return MaFan(available=False)
    latest = [series[-1] if series else None for series in ordered_series]
    earlier = (
        [series[-21] for series in ordered_series]
        if all(len(series) >= 21 for series in ordered_series)
        else None
    )
    earlier_atr = atr_series[-21] if len(atr_series) >= 21 else None
    cross_age = bars_since_pair_cross(ordered_series[0], ordered_series[1])
    return ma_fan(
        latest,
        atr_series[-1],
        earlier,
        earlier_atr,
        bars_since_cross=cross_age,
    )
