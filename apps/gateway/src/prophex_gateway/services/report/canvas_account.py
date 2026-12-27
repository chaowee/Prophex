"""人工画布资产的一句话读数摘要（中英双语同源渲染）。

输入是 `report_provenance._readout_map` 里的完整 readout（geometry 或 fibonacci），
输出仅服务报告「画布输入」账的 `readout_summary`：能稳定概括的族给一句话，概括不了返回
`None`——UI 只显示读数状态/原因，不编第二句话。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from prophex_gateway.localization import localize
from prophex_gateway.services.chart.fibonacci_readout import FIBONACCI_READOUT_KINDS
from prophex_gateway.services.geometry_readout import READOUT_KINDS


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


def _side_label(value: object, language: str) -> str | None:
    side = str(value)
    if side not in {"above", "below", "at"}:
        return None
    return localize(f"report.canvas.side.{side}", language)


def _dist_and_side(
    values: Mapping[str, Any], *, language: str, side_key: str = "side"
) -> tuple[str | None, str | None]:
    dist = _pct(values.get("distance_pct"))
    dist_part = localize("report.canvas.dist_to_live", language, dist=dist) if dist else None
    side_part = _side_label(values.get(side_key), language)
    return dist_part, side_part


def _range_position(pos_raw: str, language: str, *, channel: bool = False) -> str:
    allowed = {"above", "below", "inside"}
    pos_key = pos_raw if pos_raw in allowed else "inside"
    prefix = "channel_pos" if channel else "range_pos"
    pos_text = localize(f"report.canvas.{prefix}.{pos_key}", language)
    key = "report.canvas.channel_position" if channel else "report.canvas.range_position"
    return localize(key, language, pos=pos_text)


def _line_summary(kind: str, values: Mapping[str, Any], *, language: str) -> str | None:
    if kind == "horizontal_line":
        price = _text(values.get("price"))
        head = localize("report.canvas.price", language, price=price) if price else None
        return _join(head, *_dist_and_side(values, language=language))
    if kind in {"ray", "trend_line"}:
        line_price = _text(values.get("line_price"))
        if line_price is None:
            return None
        return _join(
            localize("report.canvas.line_price", language, price=line_price),
            *_dist_and_side(values, language=language),
        )
    if kind == "anchored_vwap":
        vwap_price = _text(values.get("vwap_price"))
        if vwap_price is None:
            return None
        return _join(
            localize("report.canvas.anchored_vwap", language, price=vwap_price),
            *_dist_and_side(values, language=language),
        )
    if kind == "parallel_channel":
        base, parallel = (
            _text(values.get("base_line_price")),
            _text(values.get("parallel_line_price")),
        )
        if base is None or parallel is None:
            return None
        width = _text(values.get("width"))
        pos_raw = str(values.get("position"))
        return _join(
            localize("report.canvas.channel", language, base=base, parallel=parallel),
            localize("report.canvas.width", language, width=width) if width else None,
            _range_position(pos_raw, language, channel=True),
        )
    return None


def _box_summary(kind: str, values: Mapping[str, Any], *, language: str) -> str | None:
    if kind == "rectangle":
        upper, lower = _text(values.get("upper_price")), _text(values.get("lower_price"))
        if upper is None or lower is None:
            return None
        height = _text(values.get("height"))
        pos_raw = str(values.get("position"))
        return _join(
            localize("report.canvas.range", language, lower=lower, upper=upper),
            localize("report.canvas.height", language, height=height) if height else None,
            _range_position(pos_raw, language),
        )
    if kind == "measure":
        start, end = _text(values.get("start_price")), _text(values.get("end_price"))
        if start is None or end is None:
            return None
        delta = _text(values.get("price_delta"))
        bar_span = values.get("bar_span")
        span_text: str | None = None
        if isinstance(bar_span, int) and not isinstance(bar_span, bool):
            unit_key = "singular" if bar_span == 1 else "plural"
            span_text = localize(
                "report.canvas.span",
                language,
                count=bar_span,
                unit=localize(f"report.canvas.span_unit.{unit_key}", language),
            )
        return _join(
            localize("report.canvas.from_to", language, start=start, end=end),
            localize("report.canvas.change", language, delta=delta) if delta else None,
            _pct(values.get("change_pct")),
            span_text,
        )
    if kind == "risk_reward":
        entry, target, stop = (
            _text(values.get("entry_price")),
            _text(values.get("target_price")),
            _text(values.get("stop_price")),
        )
        if entry is None or target is None or stop is None:
            return None
        rr = values.get("rr")
        direction = str(values.get("direction"))
        direction_label = (
            localize(f"report.canvas.direction.{direction}", language)
            if direction in {"long", "short"}
            else None
        )
        return _join(
            localize("report.canvas.entry", language, price=entry),
            localize("report.canvas.target", language, price=target),
            localize("report.canvas.stop", language, price=stop),
            localize("report.canvas.rr", language, rr=rr) if rr is not None else None,
            direction_label,
        )
    return None


def _pattern_summary(kind: str, values: Mapping[str, Any], *, language: str) -> str | None:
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
        bullish = values.get("bullish")
        bias: str | None = None
        if bullish is True:
            bias = localize("report.canvas.bias.bullish", language)
        elif bullish is False:
            bias = localize("report.canvas.bias.bearish", language)
        return _join(localize("report.canvas.harmonic", language, ratios=ratio_text), bias)
    if kind == "pattern_outline":
        upper, lower = _text(values.get("upper_line_price")), _text(values.get("lower_line_price"))
        if upper is None or lower is None:
            return None
        width = _text(values.get("width"))
        pos_raw = str(values.get("position"))
        return _join(
            localize("report.canvas.pattern_outline", language, upper=upper, lower=lower),
            localize("report.canvas.width", language, width=width) if width else None,
            _range_position(pos_raw, language),
        )
    if kind in {"elliott_impulse", "elliott_correction"}:
        legs = values.get("legs")
        if not isinstance(legs, list) or not legs:
            return None
        unit_key = "singular" if len(legs) == 1 else "plural"
        return localize(f"report.canvas.elliott.{unit_key}", language, count=len(legs))
    return None


def _fan_summary(kind: str, values: Mapping[str, Any], *, language: str) -> str | None:
    lines = values.get("lines")
    if not isinstance(lines, list) or not lines:
        return None
    origin = _text(values.get("origin_price"))
    name = localize(
        "report.canvas.fan.name.gann" if kind == "gann_fan" else "report.canvas.fan.name.fib",
        language,
    )
    head_key = "singular" if len(lines) == 1 else "plural"
    head = localize(f"report.canvas.fan.head.{head_key}", language, name=name, count=len(lines))
    return _join(
        head,
        localize("report.canvas.fan.origin", language, origin=origin) if origin else None,
    )


def _fibonacci_summary(readout: Mapping[str, Any], *, language: str) -> str | None:
    nearest = readout.get("nearest")
    if not isinstance(nearest, Mapping):
        return None
    ratio, price = nearest.get("ratio"), _text(nearest.get("price"))
    if ratio is None or price is None:
        return None
    return _join(
        localize("report.canvas.fib_nearest", language, ratio=ratio, price=price),
        *_dist_and_side(nearest, language=language, side_key="direction"),
    )


def canvas_readout_summary(
    kind: str,
    readout: Mapping[str, Any] | None,
    language: str = "zh-CN",
) -> str | None:
    """一条画布资产的读数一句话；不可用/无读数/无可概括字段一律 `None`。"""
    if readout is None or readout.get("readout_status") != "ok":
        return None
    if kind in FIBONACCI_READOUT_KINDS:
        return _fibonacci_summary(readout, language=language)
    if kind not in READOUT_KINDS:
        return None
    values = readout.get("values")
    if not isinstance(values, Mapping):
        return None
    for summarize in (_line_summary, _box_summary, _pattern_summary, _fan_summary):
        summary = summarize(kind, values, language=language)
        if summary is not None:
            return summary
    return None
