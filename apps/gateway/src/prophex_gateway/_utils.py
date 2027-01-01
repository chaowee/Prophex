from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from prophex_gateway.services.infra.time_utils import parse_iso_datetime


def dt_from_iso(value: str) -> datetime:
    """Parse an ISO 8601 timestamp, accepting trailing 'Z' as UTC."""
    return parse_iso_datetime(value)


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
