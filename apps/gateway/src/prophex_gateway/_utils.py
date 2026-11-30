from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any


def dt_from_iso(value: str) -> datetime:
    """Parse an ISO 8601 timestamp, accepting trailing 'Z' as UTC.

    `datetime.fromisoformat` (pre-3.11) does not accept 'Z' as a timezone
    designator, so we normalize it to '+00:00' first.
    """
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def utc_now_iso() -> str:
    """当前时刻的 UTC ISO 串：落库时间戳的唯一写法。"""
    return datetime.now(UTC).isoformat()


def safe_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, str):
            normalized = value.replace(",", "").replace("%", "").replace("$", "").strip()
            if not normalized:
                return None
            f = float(normalized)
        else:
            f = float(value)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except (TypeError, ValueError):
        return None
