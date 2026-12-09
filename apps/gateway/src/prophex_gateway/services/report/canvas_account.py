"""人工画布资产的**一句话读数摘要**。

输入是 `report_provenance._readout_map` 里那一条 readout（geometry 或 fibonacci 的完整条目），
输出只服务报告「画布输入」账的 `readout_summary`：能稳定概括的族给一句话，概括不了的返回
`None`——UI 只显示读数状态/原因，不编第二句话。

纯函数：不读库、不读时钟、不调用 LLM；数字直接取 readout 里已经算好的字符串/两位小数。
原始 anchors 与完整 values 仍住 `ReportInputSnapshot`，这里不复制。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

from prophex_gateway.localization import normalize_output_language
from prophex_gateway.services.chart.fibonacci_readout import FIBONACCI_READOUT_KINDS
from prophex_gateway.services.geometry_readout import READOUT_KINDS
from prophex_gateway.services.report import canvas_copy

_SIDE_LABELS: Final[dict[str, str]] = {
    "above": "现价在线上方",
    "below": "现价在线下方",
    "at": "现价贴线",
}
_CHANNEL_POSITION_LABELS: Final[dict[str, str]] = {
    "above": "上方",
    "below": "下方",
    "inside": "通道内",
}
_RANGE_POSITION_LABELS: Final[dict[str, str]] = {
    "above": "上方",
    "below": "下方",
    "inside": "区间内",
}
_DIRECTION_LABELS: Final[dict[str, str]] = {"long": "做多", "short": "做空"}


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
            f"价位 {price}" if price else None,
            f"距现价 {_pct(values.get('distance_pct'))}"
            if _pct(values.get("distance_pct"))
            else None,
            _SIDE_LABELS.get(str(values.get("side"))),
        )
    if kind in {"ray", "trend_line"}:
        line_price = _text(values.get("line_price"))
        if line_price is None:
            return None
        return _join(
            f"线价 {line_price}",
            f"距现价 {_pct(values.get('distance_pct'))}"
            if _pct(values.get("distance_pct"))
            else None,
            _SIDE_LABELS.get(str(values.get("side"))),
        )
    if kind == "anchored_vwap":
        vwap_price = _text(values.get("vwap_price"))
        if vwap_price is None:
            return None
        return _join(
            f"锚定 VWAP {vwap_price}",
            f"距现价 {_pct(values.get('distance_pct'))}"
            if _pct(values.get("distance_pct"))
            else None,
            _SIDE_LABELS.get(str(values.get("side"))),
        )
    if kind == "parallel_channel":
        base = _text(values.get("base_line_price"))
        parallel = _text(values.get("parallel_line_price"))
        if base is None or parallel is None:
            return None
        return _join(
            f"通道 {base}–{parallel}",
            f"宽 {_text(values.get('width'))}" if _text(values.get("width")) else None,
            f"价格在{_CHANNEL_POSITION_LABELS.get(str(values.get('position')), '通道内')}",
        )
    return None


def _box_summary(kind: str, values: Mapping[str, Any]) -> str | None:
    if kind == "rectangle":
        upper = _text(values.get("upper_price"))
        lower = _text(values.get("lower_price"))
        if upper is None or lower is None:
            return None
        return _join(
            f"区间 {lower}–{upper}",
            f"高 {_text(values.get('height'))}" if _text(values.get("height")) else None,
            f"价格在{_RANGE_POSITION_LABELS.get(str(values.get('position')), '区间内')}",
        )
    if kind == "measure":
        start = _text(values.get("start_price"))
        end = _text(values.get("end_price"))
        if start is None or end is None:
            return None
        return _join(
            f"从 {start} 到 {end}",
            f"变动 {_text(values.get('price_delta'))}"
            if _text(values.get("price_delta"))
            else None,
            f"{_pct(values.get('change_pct'))}" if _pct(values.get("change_pct")) else None,
            f"{values.get('bar_span')} 根" if isinstance(values.get("bar_span"), int) else None,
        )
    if kind == "risk_reward":
        entry = _text(values.get("entry_price"))
        target = _text(values.get("target_price"))
        stop = _text(values.get("stop_price"))
        if entry is None or target is None or stop is None:
            return None
        return _join(
            f"入场 {entry}",
            f"目标 {target}",
            f"止损 {stop}",
            f"盈亏比 {values.get('rr')}" if values.get("rr") is not None else None,
            _DIRECTION_LABELS.get(str(values.get("direction"))),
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
            f"XABCD 比例 {ratio_text}",
            "看涨"
            if values.get("bullish") is True
            else "看跌"
            if values.get("bullish") is False
            else None,
        )
    if kind == "pattern_outline":
        upper = _text(values.get("upper_line_price"))
        lower = _text(values.get("lower_line_price"))
        if upper is None or lower is None:
            return None
        return _join(
            f"上轨 {upper} · 下轨 {lower}",
            f"宽 {_text(values.get('width'))}" if _text(values.get("width")) else None,
            f"价格在{_RANGE_POSITION_LABELS.get(str(values.get('position')), '区间内')}",
        )
    if kind in {"elliott_impulse", "elliott_correction"}:
        legs = values.get("legs")
        if not isinstance(legs, list) or not legs:
            return None
        return f"艾略特 {len(legs)} 条腿"
    return None


def _fan_summary(kind: str, values: Mapping[str, Any]) -> str | None:
    lines = values.get("lines")
    if not isinstance(lines, list) or not lines:
        return None
    origin = _text(values.get("origin_price"))
    name = "江恩扇形" if kind == "gann_fan" else "斐波那契扇形"
    return _join(f"{name} {len(lines)} 条线", f"基点 {origin}" if origin else None)


def _fibonacci_summary(readout: Mapping[str, Any]) -> str | None:
    nearest = readout.get("nearest")
    if not isinstance(nearest, Mapping):
        return None
    ratio = nearest.get("ratio")
    price = _text(nearest.get("price"))
    if ratio is None or price is None:
        return None
    return _join(
        f"最近 {ratio} 档 {price}",
        f"距现价 {_pct(nearest.get('distance_pct'))}"
        if _pct(nearest.get("distance_pct"))
        else None,
        _SIDE_LABELS.get(str(nearest.get("direction"))),
    )


def canvas_readout_summary(
    kind: str,
    readout: Mapping[str, Any] | None,
    language: str = "zh-CN",
) -> str | None:
    """一条画布资产的读数一句话；不可用/无读数/无可概括字段一律 `None`。"""
    if normalize_output_language(language) == "en-US":
        return canvas_copy.canvas_readout_summary_en(kind, readout)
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
