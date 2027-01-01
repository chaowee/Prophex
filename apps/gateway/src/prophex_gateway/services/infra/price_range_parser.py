"""全仓唯一的价格区间解析器（严格保护科学计数法如 `1.2e-5` 中的负指数连字符）。"""

from __future__ import annotations

import math
import re
from decimal import Decimal

from prophex_gateway.services.infra.price_decimal import finite_decimal

_RANGE_SPLIT_RE = re.compile(r"\s*(?:–|—|(?<![eE])-(?=\s*\d)|\.\.|~)\s*")
_POS_NUMBERS_RE = re.compile(
    r"(?<![A-Za-z0-9_.])((?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)"
)


def parse_price_bounds_decimal(
    raw: str | None,
    *,
    fallback: Decimal | None = None,
) -> tuple[Decimal, Decimal] | None:
    """将价格区间或单价解析为正有限 `(low, high)` Decimal 对；不误切科学计数法。"""
    if not raw or not raw.strip():
        return (fallback, fallback) if fallback is not None else None
    cleaned = raw.strip().replace(",", "")
    single = finite_decimal(cleaned)
    if single is not None and single > 0:
        return single, single
    parts = [part.strip() for part in _RANGE_SPLIT_RE.split(cleaned) if part.strip()]
    decimals: list[Decimal] = []
    for part in parts:
        direct = finite_decimal(part)
        if direct is not None and direct > 0:
            decimals.append(direct)
            continue
        match = _POS_NUMBERS_RE.search(part)
        if match is not None:
            parsed = finite_decimal(match.group(1).replace(",", ""))
            if parsed is not None and parsed > 0:
                decimals.append(parsed)
    if len(decimals) >= 2:
        return min(decimals[0], decimals[1]), max(decimals[0], decimals[1])
    if len(decimals) == 1:
        return decimals[0], decimals[0]
    found = [
        d
        for match in _POS_NUMBERS_RE.findall(cleaned)
        if (d := finite_decimal(match.replace(",", ""))) is not None and d > 0
    ]
    if len(found) >= 2:
        return min(found[0], found[1]), max(found[0], found[1])
    if len(found) == 1:
        return found[0], found[0]
    return (fallback, fallback) if fallback is not None else None


def parse_price_bounds_float(raw: str | None) -> tuple[float, float] | None:
    """将价格区间或单价解析为正有限 `(low, high)` float 对。"""
    bounds = parse_price_bounds_decimal(raw)
    if bounds is None:
        return None
    low = float(bounds[0])
    high = float(bounds[1])
    if not (math.isfinite(low) and math.isfinite(high) and low > 0 and high > 0):
        return None
    return low, high
