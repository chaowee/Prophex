"""已收盘识别结构的盘中只读状态叠加（只标注有效/击穿，绝不重绘已收盘几何）。"""

from __future__ import annotations

import math
from collections.abc import Sequence

from prophex_gateway._utils import safe_float
from prophex_gateway.localization import OutputLanguage
from prophex_gateway.models.recognition import RecognitionIntrabarStatus, RecognitionItem
from prophex_gateway.services.infra.number_format import format_adaptive_number

_INTRABAR_BUFFER_ATR = 0.35

_NON_PRICE_BOUNDARY_FAMILIES = frozenset(
    {
        "regular_divergence",
        "hidden_divergence",
        "candle_reversal",
    }
)

_BAND_OR_PATTERN_FAMILIES = frozenset(
    {
        "range_box",
        "volume_hvn",
        "volume_value_area",
        "volatility_squeeze",
        "parallel_channel",
        "ascending_triangle",
        "descending_triangle",
        "symmetric_triangle",
        "falling_wedge",
        "rising_wedge",
        "bull_flag",
        "bear_flag",
    }
)


def _anchor_price_bounds(item: RecognitionItem) -> tuple[float, float] | None:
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
) -> RecognitionIntrabarStatus:
    if item.family in _NON_PRICE_BOUNDARY_FAMILIES:
        return "unknown"

    if item.family in _BAND_OR_PATTERN_FAMILIES:
        bounds = _anchor_price_bounds(item)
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
    live_str = format_adaptive_number(live_price, min_digits=price_digits) or f"{live_price:.4f}"
    annotated: list[RecognitionItem] = []
    for item in items:
        status = _evaluate_item_intrabar(item, live_price=live_price, buffer=buffer)
        note: str | None = None
        if status == "breached":
            note = (
                f"盘中实时价 {live_str} 已越过该已收盘结构边界"
                if language == "zh-CN"
                else f"Live price {live_str} breached closed-bar boundary"
            )
        annotated.append(item.model_copy(update={"intrabar_status": status, "intrabar_note": note}))
    return annotated
