"""确定性层的数值读法与印法：字符串转浮点、价格与盈亏比的小数位。

`plans.py` 与 `helpers.py` 都读这一份；放在任一册里都会让另一侧反向依赖，所以单独成册。
"""

import math

from prophex_gateway.services.deterministic.constants import MIN_PLAN_RR
from prophex_gateway.services.infra.number_format import format_adaptive_number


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


def fmt_rr(value: float) -> str:
    return f"{value:.2f}"


def printed_rr(value: float) -> float:
    """读者在报告里看到的两位小数盈亏比；门槛、评级与显示都读这一个值。"""
    return float(fmt_rr(value))


def rr_meets_min(value: float, minimum: float = MIN_PLAN_RR) -> bool:
    """按打印精度判断是否达到最低盈亏比，避免出现“显示 1.20、文案说低于 1.2”。"""
    return printed_rr(value) >= minimum
