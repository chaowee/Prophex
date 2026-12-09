"""English canvas-readout summaries.

The Chinese summaries live in ``canvas_account`` and are kept byte-for-byte for zh-CN
reports. This module renders the same readings for en-US reports; both languages share
the readout payload and only the sentence shape differs.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from prophex_gateway.services.chart.fibonacci_readout import FIBONACCI_READOUT_KINDS
from prophex_gateway.services.geometry_readout import READOUT_KINDS

_SIDE = {"above": "price above line", "below": "price below line", "at": "price at line"}
_POSITION = {"above": "above", "below": "below", "inside": "inside"}
_DIRECTION = {"long": "long", "short": "short"}


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _pct(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return f"{value:.2f}".rstrip("0").rstrip(".") + "%"
    if isinstance(value, str) and value:
        return value if value.endswith("%") else f"{value}%"
    return None


def _join(*parts: str | None) -> str | None:
    kept = [part for part in parts if part]
    return " · ".join(kept) if kept else None


def _line_summary(kind: str, values: Mapping[str, Any]) -> str | None:
    if kind == "horizontal_line":
        price = _text(values.get("price"))
        return _join(
            f"Price {price}" if price else None,
            f"distance to live {_pct(values.get('distance_pct'))}"
            if _pct(values.get("distance_pct"))
            else None,
            _SIDE.get(str(values.get("side"))),
        )
    if kind in {"ray", "trend_line"}:
        line_price = _text(values.get("line_price"))
        if line_price is None:
            return None
        return _join(
            f"Line price {line_price}",
            f"distance to live {_pct(values.get('distance_pct'))}"
            if _pct(values.get("distance_pct"))
            else None,
            _SIDE.get(str(values.get("side"))),
        )
    if kind == "anchored_vwap":
        vwap_price = _text(values.get("vwap_price"))
        if vwap_price is None:
            return None
        return _join(
            f"Anchored VWAP {vwap_price}",
            f"distance to live {_pct(values.get('distance_pct'))}"
            if _pct(values.get("distance_pct"))
            else None,
            _SIDE.get(str(values.get("side"))),
        )
    if kind == "parallel_channel":
        base = _text(values.get("base_line_price"))
        parallel = _text(values.get("parallel_line_price"))
        if base is None or parallel is None:
            return None
        return _join(
            f"Channel {base}–{parallel}",
            f"width {_text(values.get('width'))}" if _text(values.get("width")) else None,
            f"price is {_POSITION.get(str(values.get('position')), 'inside')} the channel",
        )
    return None


def _box_summary(kind: str, values: Mapping[str, Any]) -> str | None:
    if kind == "rectangle":
        upper = _text(values.get("upper_price"))
        lower = _text(values.get("lower_price"))
        if upper is None or lower is None:
            return None
        return _join(
            f"Range {lower}–{upper}",
            f"height {_text(values.get('height'))}" if _text(values.get("height")) else None,
            f"price is {_POSITION.get(str(values.get('position')), 'inside')} the range",
        )
    if kind == "measure":
        start = _text(values.get("start_price"))
        end = _text(values.get("end_price"))
        if start is None or end is None:
            return None
        return _join(
            f"From {start} to {end}",
            f"change {_text(values.get('price_delta'))}"
            if _text(values.get("price_delta"))
            else None,
            _pct(values.get("change_pct")),
            f"{values.get('bar_span')} {'bar' if values.get('bar_span') == 1 else 'bars'}"
            if isinstance(values.get("bar_span"), int)
            else None,
        )
    if kind == "risk_reward":
        entry = _text(values.get("entry_price"))
        target = _text(values.get("target_price"))
        stop = _text(values.get("stop_price"))
        if entry is None or target is None or stop is None:
            return None
        return _join(
            f"Entry {entry}",
            f"target {target}",
            f"stop {stop}",
            f"R/R {values.get('rr')}" if values.get("rr") is not None else None,
            _DIRECTION.get(str(values.get("direction"))),
        )
    return None


def _pattern_summary(kind: str, values: Mapping[str, Any]) -> str | None:
    if kind == "harmonic":
        ratios = values.get("ratios")
        if not isinstance(ratios, Mapping):
            return None
        ratio_text = "/".join(
            str(ratios.get(key))
            for key in ("ab_xa", "bc_ab", "cd_bc", "ad_xa")
            if ratios.get(key) is not None
        )
        if not ratio_text:
            return None
        return _join(
            f"XABCD ratios {ratio_text}",
            "bullish"
            if values.get("bullish") is True
            else "bearish"
            if values.get("bullish") is False
            else None,
        )
    if kind == "pattern_outline":
        upper = _text(values.get("upper_line_price"))
        lower = _text(values.get("lower_line_price"))
        if upper is None or lower is None:
            return None
        return _join(
            f"Upper {upper} · lower {lower}",
            f"width {_text(values.get('width'))}" if _text(values.get("width")) else None,
            f"price is {_POSITION.get(str(values.get('position')), 'inside')} the range",
        )
    if kind in {"elliott_impulse", "elliott_correction"}:
        legs = values.get("legs")
        if not isinstance(legs, list) or not legs:
            return None
        return f"Elliott {len(legs)} {'leg' if len(legs) == 1 else 'legs'}"
    return None


def _fan_summary(kind: str, values: Mapping[str, Any]) -> str | None:
    lines = values.get("lines")
    if not isinstance(lines, list) or not lines:
        return None
    origin = _text(values.get("origin_price"))
    name = "Gann fan" if kind == "gann_fan" else "Fibonacci fan"
    return _join(
        f"{name} {len(lines)} {'line' if len(lines) == 1 else 'lines'}",
        f"origin {origin}" if origin else None,
    )


def _fibonacci_summary(readout: Mapping[str, Any]) -> str | None:
    nearest = readout.get("nearest")
    if not isinstance(nearest, Mapping):
        return None
    ratio = nearest.get("ratio")
    price = _text(nearest.get("price"))
    if ratio is None or price is None:
        return None
    return _join(
        f"Nearest {ratio} level at {price}",
        f"distance to live {_pct(nearest.get('distance_pct'))}"
        if _pct(nearest.get("distance_pct"))
        else None,
        _SIDE.get(str(nearest.get("direction"))),
    )


def canvas_readout_summary_en(kind: str, readout: Mapping[str, Any] | None) -> str | None:
    if readout is None or readout.get("readout_status") != "ok":
        return None
    if kind in FIBONACCI_READOUT_KINDS:
        return _fibonacci_summary(readout)
    if kind not in READOUT_KINDS:
        return None
    values = readout.get("values")
    if not isinstance(values, Mapping):
        return None
    for summarize in (_line_summary, _box_summary, _pattern_summary, _fan_summary):
        summary = summarize(kind, values)
        if summary is not None:
            return summary
    return None
