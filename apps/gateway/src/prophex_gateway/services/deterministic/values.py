"""确定性层的数值读法与印法：字符串转浮点、价格与盈亏比的小数位。

`plans.py` 与结构/情绪读数共用这一份数值读法，避免任一模块反向依赖另一侧。
"""

import math

from prophex_gateway.services.infra.number_format import (
    fmt_rr,
    format_adaptive_number,
    printed_rr,
    rr_meets_min,
)

__all__ = ["fmt_price", "fmt_rr", "printed_rr", "rr_meets_min", "to_float"]


def to_float(value: str | None) -> float | None:
    if value is None:
        return None
    cleaned = str(value).strip().replace(",", "")
    if not cleaned:
        return None
    for suffix in ("%", "bps", "B", "M", "K", "$"):
        cleaned = cleaned.replace(suffix, "")
    try:
        parsed = float(cleaned)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def fmt_price(value: float) -> str:
    return format_adaptive_number(value) or "0.0000"
