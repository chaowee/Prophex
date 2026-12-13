"""人工画布资产的一句话读数摘要（中英双语同源渲染）。

输入是 `report_provenance._readout_map` 里的完整 readout（geometry 或 fibonacci），
输出仅服务报告「画布输入」账的 `readout_summary`：能稳定概括的族给一句话，概括不了返回
`None`——UI 只显示读数状态/原因，不编第二句话。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.services.chart.fibonacci_readout import FIBONACCI_READOUT_KINDS
from prophex_gateway.services.geometry_readout import READOUT_KINDS

_SIDE_ZH: Final[dict[str, str]] = {
    "above": "现价在线上方",
    "below": "现价在线下方",
    "at": "现价贴线",
}
_SIDE_EN: Final[dict[str, str]] = {
    "above": "price above line",
    "below": "price below line",
    "at": "price at line",
}
_POS_ZH: Final[dict[str, str]] = {"above": "上方", "below": "下方", "inside": "区间内"}
_CHANNEL_POS_ZH: Final[dict[str, str]] = {"above": "上方", "below": "下方", "inside": "通道内"}
_POS_EN: Final[dict[str, str]] = {"above": "above", "below": "below", "inside": "inside"}
_DIR_ZH: Final[dict[str, str]] = {"long": "做多", "short": "做空"}
_DIR_EN: Final[dict[str, str]] = {"long": "long", "short": "short"}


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


def _dist_and_side(
    values: Mapping[str, Any], *, en: bool, side_key: str = "side"
) -> tuple[str | None, str | None]:
    dist = _pct(values.get("distance_pct"))
    dist_part = (f"distance to live {dist}" if en else f"距现价 {dist}") if dist else None
    side_part = (_SIDE_EN if en else _SIDE_ZH).get(str(values.get(side_key)))
    return dist_part, side_part


def _line_summary(kind: str, values: Mapping[str, Any], *, en: bool) -> str | None:
    if kind == "horizontal_line":
        price = _text(values.get("price"))
        head = (f"Price {price}" if en else f"价位 {price}") if price else None
        return _join(head, *_dist_and_side(values, en=en))
    if kind in {"ray", "trend_line"}:
        line_price = _text(values.get("line_price"))
        if line_price is None:
            return None
        return _join(
            f"Line price {line_price}" if en else f"线价 {line_price}",
            *_dist_and_side(values, en=en),
        )
    if kind == "anchored_vwap":
        vwap_price = _text(values.get("vwap_price"))
        if vwap_price is None:
            return None
        return _join(
            f"Anchored VWAP {vwap_price}" if en else f"锚定 VWAP {vwap_price}",
            *_dist_and_side(values, en=en),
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
            f"Channel {base}–{parallel}" if en else f"通道 {base}–{parallel}",
            (f"width {width}" if en else f"宽 {width}") if width else None,
            f"price is {_POS_EN.get(pos_raw, 'inside')} the channel"
            if en
            else f"价格在{_CHANNEL_POS_ZH.get(pos_raw, '通道内')}",
        )
    return None


def _box_summary(kind: str, values: Mapping[str, Any], *, en: bool) -> str | None:
    if kind == "rectangle":
        upper, lower = _text(values.get("upper_price")), _text(values.get("lower_price"))
        if upper is None or lower is None:
            return None
        height = _text(values.get("height"))
        pos_raw = str(values.get("position"))
        return _join(
            f"Range {lower}–{upper}" if en else f"区间 {lower}–{upper}",
            (f"height {height}" if en else f"高 {height}") if height else None,
            f"price is {_POS_EN.get(pos_raw, 'inside')} the range"
            if en
            else f"价格在{_POS_ZH.get(pos_raw, '区间内')}",
        )
    if kind == "measure":
        start, end = _text(values.get("start_price")), _text(values.get("end_price"))
        if start is None or end is None:
            return None
        delta = _text(values.get("price_delta"))
        bar_span = values.get("bar_span")
        span_text: str | None = None
        if isinstance(bar_span, int):
            span_text = (
                f"{bar_span} {'bar' if bar_span == 1 else 'bars'}" if en else f"{bar_span} 根"
            )
        return _join(
            f"From {start} to {end}" if en else f"从 {start} 到 {end}",
            (f"change {delta}" if en else f"变动 {delta}") if delta else None,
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
        return _join(
            f"Entry {entry}" if en else f"入场 {entry}",
            f"target {target}" if en else f"目标 {target}",
            f"stop {stop}" if en else f"止损 {stop}",
            (f"R/R {rr}" if en else f"盈亏比 {rr}") if rr is not None else None,
            (_DIR_EN if en else _DIR_ZH).get(str(values.get("direction"))),
        )
    return None


def _pattern_summary(kind: str, values: Mapping[str, Any], *, en: bool) -> str | None:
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
        bias = (
            ("bullish" if en else "看涨")
            if bullish is True
            else ("bearish" if en else "看跌")
            if bullish is False
            else None
        )
        return _join(f"XABCD ratios {ratio_text}" if en else f"XABCD 比例 {ratio_text}", bias)
    if kind == "pattern_outline":
        upper, lower = _text(values.get("upper_line_price")), _text(values.get("lower_line_price"))
        if upper is None or lower is None:
            return None
        width = _text(values.get("width"))
        pos_raw = str(values.get("position"))
        return _join(
            f"Upper {upper} · lower {lower}" if en else f"上轨 {upper} · 下轨 {lower}",
            (f"width {width}" if en else f"宽 {width}") if width else None,
            f"price is {_POS_EN.get(pos_raw, 'inside')} the range"
            if en
            else f"价格在{_POS_ZH.get(pos_raw, '区间内')}",
        )
    if kind in {"elliott_impulse", "elliott_correction"}:
        legs = values.get("legs")
        if not isinstance(legs, list) or not legs:
            return None
        return (
            f"Elliott {len(legs)} {'leg' if len(legs) == 1 else 'legs'}"
            if en
            else f"艾略特 {len(legs)} 条腿"
        )
    return None


def _fan_summary(kind: str, values: Mapping[str, Any], *, en: bool) -> str | None:
    lines = values.get("lines")
    if not isinstance(lines, list) or not lines:
        return None
    origin = _text(values.get("origin_price"))
    if en:
        name = "Gann fan" if kind == "gann_fan" else "Fibonacci fan"
        head = f"{name} {len(lines)} {'line' if len(lines) == 1 else 'lines'}"
        return _join(head, f"origin {origin}" if origin else None)
    name = "江恩扇形" if kind == "gann_fan" else "斐波那契扇形"
    return _join(f"{name} {len(lines)} 条线", f"基点 {origin}" if origin else None)


def _fibonacci_summary(readout: Mapping[str, Any], *, en: bool) -> str | None:
    nearest = readout.get("nearest")
    if not isinstance(nearest, Mapping):
        return None
    ratio, price = nearest.get("ratio"), _text(nearest.get("price"))
    if ratio is None or price is None:
        return None
    return _join(
        f"Nearest {ratio} level at {price}" if en else f"最近 {ratio} 档 {price}",
        *_dist_and_side(nearest, en=en, side_key="direction"),
    )


def canvas_readout_summary(
    kind: str,
    readout: Mapping[str, Any] | None,
    language: str = "zh-CN",
) -> str | None:
    """一条画布资产的读数一句话；不可用/无读数/无可概括字段一律 `None`。"""
    if readout is None or readout.get("readout_status") != "ok":
        return None
    en = normalize_output_language(language) == "en-US"
    if kind in FIBONACCI_READOUT_KINDS:
        return _fibonacci_summary(readout, en=en)
    if kind not in READOUT_KINDS:
        return None
    values = readout.get("values")
    if not isinstance(values, Mapping):
        return None
    for summarize in (_line_summary, _box_summary, _pattern_summary, _fan_summary):
        summary = summarize(kind, values, en=en)
        if summary is not None:
            return summary
    return None
