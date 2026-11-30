"""跨技术层与确定性层共享的量级自适应数值格式化（一个事实一份声明）。

解决低单价合约（如 `DOGEUSDT` 0.16、`PEPEUSDT` 0.00001234、`BONKUSDT` 0.00002）在固定
`digits=4` / `.2f` / `round(x, 1)` 下被截断为 `0.0000` 或 `0.0`，进而导致 ATR 判零、
Vegas 通道坍塌及提示词摆动极值失真的根因；同时对常规中大型资产（`>= 0.01` / `>= 100`）
严格保持既有小数位契约不变。
"""

from __future__ import annotations

import math
from typing import overload


def adaptive_decimals(value: float, *, min_digits: int = 4, max_digits: int = 10) -> int:
    """按数值绝对值量级返回应保留的小数位数。

    - 非有限值、`0`、或达到常规量级（`abs(value) >= 10^-(min_digits - 2)`，如 `min_digits=4` 时 `>= 0.01`）
      返回 `min_digits`；
    - 微小正负值动态保留首个非零有效数字起至少 4 位有效精度，上限 `max_digits`。
    """
    if not math.isfinite(value) or value == 0.0:
        return min_digits
    threshold = 10.0 ** (-(max(min_digits - 2, 0)))
    magnitude = abs(value)
    if magnitude >= threshold:
        return min_digits
    return min(max_digits, max(min_digits, -math.floor(math.log10(magnitude)) + 3))


@overload
def format_adaptive_number(value: float, *, min_digits: int = 4, max_digits: int = 10) -> str: ...


@overload
def format_adaptive_number(
    value: float | None, *, min_digits: int = 4, max_digits: int = 10
) -> str | None: ...


def format_adaptive_number(
    value: float | None, *, min_digits: int = 4, max_digits: int = 10
) -> str | None:
    if value is None or not math.isfinite(value):
        return None
    decimals = adaptive_decimals(value, min_digits=min_digits, max_digits=max_digits)
    return f"{value:.{decimals}f}"


def format_channel_price(value: float) -> str:
    """均线/通道文案里的价格展示：`>= 1` 保 2 位，`0.01..1` 保 4 位，`< 0.01` 自适应至多 10 位。"""
    if not math.isfinite(value):
        return "0.00"
    magnitude = abs(value)
    if magnitude >= 1.0 or magnitude == 0.0:
        return f"{value:.2f}"
    decimals = adaptive_decimals(value, min_digits=4, max_digits=10)
    return f"{value:.{decimals}f}"


def round_adaptive_price(value: float) -> float:
    """`price_volume` 提示词摘要与摆动点的数值舍入：`>= 10` 保 1 位，低价资产按量级保留有效位。"""
    if not math.isfinite(value) or value == 0.0:
        return 0.0 if value == 0.0 else value
    magnitude = abs(value)
    if magnitude >= 10.0:
        return round(value, 1)
    if magnitude >= 1.0:
        return round(value, 4)
    if magnitude >= 0.01:
        return round(value, 5)
    decimals = min(10, max(6, -math.floor(math.log10(magnitude)) + 3))
    return round(value, decimals)
