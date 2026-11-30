"""价格文本的 `Decimal` 读法：斐波那契读数与结构对照共用的唯一一份。

两格算出的差值与容差直接进报告原文，所以走 `Decimal` 而不是 `float`——浮点尾噪会让
"同一份输入两次跑出同一个结论"看起来像巧合。能解析成**有限**数才算有价格。
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


def finite_decimal(value: object) -> Decimal | None:
    """能解析成**有限**数才算有价格；`None` / 空串 / `"NaN"` / `"Infinity"` 一律算没有。"""
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() else None


def decimal_quantum(values: Sequence[Decimal]) -> Decimal:
    """这组价格自己的小数位数所对应的最小刻度。

    直接读取十进制指数而非字符串切小数点，避免 `< 1e-6` 科学计数法（如 `1.5E-7`）被误判为 4 位或 0 位。
    """
    digits = 0
    for value in values:
        exponent = value.as_tuple().exponent
        if isinstance(exponent, int) and exponent < 0:
            digits = max(digits, -exponent)
    return Decimal(1).scaleb(-digits)


def plain_decimal_str(value: Decimal) -> str:
    """输出不含科学计数法的标准十进制文本（如 `0.00000015` 而非 `1.5E-7`）。"""
    return format(value, "f")


def ratio_value(value: Decimal, *, places: int = 4) -> float:
    """比值按固定小数位取整：谐波腿比 4 位、盈亏比 2 位共用这一条规则。"""
    return float(value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def pct_value(value: Decimal) -> float:
    """百分比取 2 位：再多只是浮点尾噪，而它会让"同一个市场两次跑出同一个结论"看起来像巧合。"""
    return ratio_value(value, places=2)
