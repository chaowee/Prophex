"""跨服务共享的原始值解析：可选浮点文本、有限浮点与 UTC 时间戳。

各函数保留调用点既有的"缺失即 None"口径；不做单位换算或业务判断。
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

from prophex_gateway.services.infra.time_utils import parse_iso_datetime


def parse_float(value: str | None) -> float | None:
    """浮点文本 → float；缺失或非法文本返回 None（不拦截 NaN / Inf）。"""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def as_finite_float(value: object) -> float | None:
    """任意对象 → 有限 float；缺失、不可解析或非有限都返回 None。"""
    if value is None:
        return None
    try:
        num = float(str(value))
    except ValueError:
        return None
    return num if math.isfinite(num) else None


def as_utc_datetime(value: object) -> datetime | None:
    """epoch 毫秒整数或 ISO 文本 → UTC datetime；缺失或非法都返回 None。"""
    if isinstance(value, int):
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    if isinstance(value, str) and value.strip():
        try:
            return parse_iso_datetime(value)
        except ValueError:
            return None
    return None
