"""摆动窗口的唯一出处。

技术事实、背离与结构读数共用同一个窗口定义：基础窗口按周期自动换算，上下界与界面选项一致。
这里不解析检测参数，也不产候选——它只是"多少根算一个摆动"的换算。
"""

from __future__ import annotations

import re
from typing import Final

DEFAULT_WINDOW: Final = 5
"""左右各看 5 根已收盘 K 线。"""

WINDOW_ANCHOR_HOURS: Final = 4.0
WINDOW_EXPONENT: Final = 0.25
MIN_EFFECTIVE_WINDOW: Final = 3
MAX_EFFECTIVE_WINDOW: Final = 9
"""基础窗口按周期自动换算后的有效期：1h/4h/1d 的默认 5 得到 7/5/3。

缩放是指数的而不是线性的：周期每放大 4 倍，摆动确认宽度只放大 2 的 0.5 次方左右；
用四次方根是为了让 1h 保留短线细节、1d 不被 20 天量级的窗口拖死。
"""

_TIMEFRAME_HOURS = re.compile(r"^\s*(\d+)\s*([mhdw])\s*$", re.IGNORECASE)
_UNIT_HOURS: Final = {"m": 1 / 60, "h": 1.0, "d": 24.0, "w": 168.0}


def _timeframe_hours(timeframe: str) -> float | None:
    match = _TIMEFRAME_HOURS.match(timeframe)
    if match is None:
        return None
    count, unit = match.groups()
    hours = int(count) * _UNIT_HOURS[unit.lower()]
    return hours if hours > 0 else None


def window_for_timeframe(base_window: int, timeframe: str) -> int:
    """基础窗口 → 该周期实际生效的摆动半宽。

    未知周期没有可解释的尺度，原样保留基础值，不猜一个换算。
    """
    hours = _timeframe_hours(timeframe)
    if hours is None:
        return base_window
    scaled: int = round(base_window * (WINDOW_ANCHOR_HOURS / hours) ** WINDOW_EXPONENT)
    return int(max(MIN_EFFECTIVE_WINDOW, min(MAX_EFFECTIVE_WINDOW, scaled)))
