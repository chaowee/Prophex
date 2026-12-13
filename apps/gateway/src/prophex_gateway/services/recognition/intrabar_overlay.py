"""已收盘识别结构的盘中只读状态叠加（只标注有效/击穿，绝不重绘已收盘几何）。"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import datetime

from prophex_gateway._utils import safe_float
from prophex_gateway.localization import OutputLanguage
from prophex_gateway.models.recognition import RecognitionIntrabarStatus, RecognitionItem
from prophex_gateway.services.infra.number_format import format_adaptive_number

_INTRABAR_BUFFER_ATR = 0.35

_NON_PRICE_BOUNDARY_FAMILIES = frozenset(
    {
        "divergence",
        "regular_divergence",
        "hidden_divergence",
        "key_candle",
        "candle_reversal",
    }
)

_SLOPED_PATTERN_FAMILIES = frozenset(
    {
        "parallel_channel",
        "ascending_triangle",
        "descending_triangle",
        "converging_triangle",
        "symmetric_triangle",
        "falling_wedge",
        "rising_wedge",
        "bull_flag",
        "bear_flag",
    }
)

_BAND_OR_PATTERN_FAMILIES = frozenset(
    {
        "range_box",
        "volume_hvn",
        "volume_value_area",
        "volatility_squeeze",
        *_SLOPED_PATTERN_FAMILIES,
    }
)


def _projected_sloped_bounds(
    item: RecognitionItem, *, as_of_ts: float | None
) -> tuple[float, float] | None:
    anchors = item.preview_draft.anchors
    pts: list[tuple[float, float]] = []
    for anchor in anchors:
        val = safe_float(anchor.price)
        if val is None or not math.isfinite(val) or val <= 0 or anchor.time is None:
            return None
        pts.append((anchor.time.timestamp(), val))
    if len(pts) < 3:
        return None

    eval_ts = as_of_ts if as_of_ts is not None else max(t for t, _ in pts)
    if item.family == "parallel_channel" and len(pts) == 3:
        (t0, p0), (t1, p1), (t2, p2) = pts
        dt = t1 - t0
        if abs(dt) <= 1e-6:
            return None
        slope = (p1 - p0) / dt
        base_at_2 = p0 + slope * (t2 - t0)
        offset = p2 - base_at_2
        base_now = p0 + slope * (eval_ts - t0)
        opp_now = base_now + offset
        low, high = min(base_now, opp_now), max(base_now, opp_now)
        return (low, high) if high > low and low > 0 else None

    if len(pts) == 4:
        (th1, ph1), (th2, ph2), (tl1, pl1), (tl2, pl2) = pts
        if abs(th2 - th1) <= 1e-6 or abs(tl2 - tl1) <= 1e-6:
            return None
        upper_now = ph1 + ((ph2 - ph1) / (th2 - th1)) * (eval_ts - th1)
        lower_now = pl1 + ((pl2 - pl1) / (tl2 - tl1)) * (eval_ts - tl1)
        if upper_now <= lower_now or lower_now <= 0:
            return None
        return (lower_now, upper_now)
    return None


def _anchor_price_bounds(
    item: RecognitionItem, *, as_of_ts: float | None
) -> tuple[float, float] | None:
    if item.family in _SLOPED_PATTERN_FAMILIES:
        projected = _projected_sloped_bounds(item, as_of_ts=as_of_ts)
        if projected is not None:
            return projected
    prices: list[float] = []
    for anchor in item.preview_draft.anchors:
        val = safe_float(anchor.price)
        if val is not None and math.isfinite(val) and val > 0:
            prices.append(val)
    if len(prices) < 2:
        return None
    low, high = min(prices), max(prices)
    return (low, high) if high > low else None


def _evaluate_item_intrabar(
    item: RecognitionItem,
    *,
    live_price: float,
    buffer: float,
    as_of_ts: float | None,
) -> RecognitionIntrabarStatus:
    if item.family in _NON_PRICE_BOUNDARY_FAMILIES:
        return "unknown"

    if item.family in _BAND_OR_PATTERN_FAMILIES:
        bounds = _anchor_price_bounds(item, as_of_ts=as_of_ts)
        if bounds is not None:
            low, high = bounds
            if item.state == "breakout":
                if item.direction == "bullish":
                    return "breached" if live_price < high - buffer else "intact"
                if item.direction == "bearish":
                    return "breached" if live_price > low + buffer else "intact"
            if live_price > high + buffer or live_price < low - buffer:
                return "breached"
            return "intact"

    ref = safe_float(item.reference_price)
    if ref is None or not math.isfinite(ref) or ref <= 0:
        return "unknown"
    if item.direction == "bullish":
        return "breached" if live_price < ref - buffer else "intact"
    if item.direction == "bearish":
        return "breached" if live_price > ref + buffer else "intact"
    return "intact"


def annotate_intrabar_status(
    items: Sequence[RecognitionItem],
    *,
    live_price: float | None,
    latest_atr: float,
    price_digits: int,
    language: OutputLanguage,
    as_of: datetime | None = None,
) -> list[RecognitionItem]:
    """按当前实时价对已收盘识别项只读标注 `intrabar_status`，不改动任何几何锚点或评分。"""
    if (
        live_price is None
        or not math.isfinite(live_price)
        or live_price <= 0
        or not math.isfinite(latest_atr)
        or latest_atr <= 0
    ):
        return list(items)

    buffer = _INTRABAR_BUFFER_ATR * latest_atr
    as_of_ts = as_of.timestamp() if as_of is not None else None
    live_str = format_adaptive_number(live_price, min_digits=price_digits) or f"{live_price:.4f}"
    annotated: list[RecognitionItem] = []
    for item in items:
        status = _evaluate_item_intrabar(
            item, live_price=live_price, buffer=buffer, as_of_ts=as_of_ts
        )
        note: str | None = None
        if status == "breached":
            note = (
                f"盘中实时价 {live_str} 已越过该已收盘结构边界"
                if language == "zh-CN"
                else f"Live price {live_str} breached closed-bar boundary"
            )
        annotated.append(item.model_copy(update={"intrabar_status": status, "intrabar_note": note}))
    return annotated
