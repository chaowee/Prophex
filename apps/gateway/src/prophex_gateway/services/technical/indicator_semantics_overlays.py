"""主图叠加类指标（均线簇、波动率/成交量通道、一目均衡表、趋势跟踪轨）的结构化读数构建。"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from prophex_gateway.contracts.generated import (
    IndicatorBias,
    PriceVsAverage,
)
from prophex_gateway.models.technical import (
    IndicatorLineReading,
    IndicatorReading,
    IndicatorSpec,
    MaFan,
)
from prophex_gateway.services.infra.number_format import format_channel_price
from prophex_gateway.services.technical.average_fan import bars_since_pair_cross, multi_series_fan
from prophex_gateway.services.technical.indicator_catalog import IndicatorCatalogMeta
from prophex_gateway.services.technical.indicator_spec_series import (
    _ichimoku,
    _sar,
    _super_trend,
)
from prophex_gateway.services.technical.indicator_summary_copy import (
    channel_summary,
    ema_ma_summary,
    ichimoku_summary,
    trailing_trend_summary,
)
from prophex_gateway.services.technical.indicators import (
    _bollinger_bandwidth_state,
    _bollinger_price_position,
    _direction,
    _format_number,
)


def price_vs_level(
    price: float | None, level: float | None, tolerance_fraction: float = 1e-9
) -> PriceVsAverage:
    if price is None or level is None or not math.isfinite(price) or not math.isfinite(level):
        return "unknown"
    if abs(price - level) <= max(abs(level), 1e-12) * tolerance_fraction:
        return "at"
    return "above" if price > level else "below"


def _distance_pct(price: float | None, level: float | None) -> str | None:
    if price is None or level is None or level == 0 or not math.isfinite(level):
        return None
    return _format_number((price - level) / abs(level) * 100.0, 2)


def _slope_5b(series: Sequence[float | None], digits: int = 4) -> str | None:
    if len(series) < 6 or series[-1] is None or series[-6] is None:
        return None
    return _format_number((float(series[-1]) - float(series[-6])) / 5.0, digits)


def _percentile_20b(series: Sequence[float | None]) -> int | None:
    tail = [float(v) for v in series[-20:] if v is not None and math.isfinite(v)]
    if len(tail) < 5:
        return None
    latest = tail[-1]
    lo, hi = min(tail), max(tail)
    if hi == lo:
        return 50
    return int(round((latest - lo) / (hi - lo) * 100))


def line_reading(
    name: str,
    series: Sequence[float | None],
    *,
    price: float | None = None,
    is_price_level: bool = False,
    digits: int = 4,
) -> IndicatorLineReading:
    cur = series[-1] if series else None
    prev = series[-2] if len(series) > 1 else None
    val_str = _format_number(cur, digits)
    return IndicatorLineReading(
        name=name,
        value=val_str,
        previous=_format_number(prev, digits),
        direction=_direction(cur, prev),
        slope_5b=_slope_5b(series, digits),
        percentile_20b=_percentile_20b(series),
        price_vs_line=price_vs_level(price, cur) if is_price_level else None,
        distance_pct=_distance_pct(price, cur) if is_price_level else None,
        available=val_str is not None,
    )


def _bars_since_sign_flip(flags: Sequence[int | None]) -> int | None:
    if len(flags) < 2 or flags[-1] is None:
        return None
    cur = flags[-1]
    for idx in range(len(flags) - 2, -1, -1):
        if flags[idx] is not None and flags[idx] != cur:
            return len(flags) - 1 - (idx + 1)
    return None


OVERLAY_INDICATOR_TYPES = frozenset(
    {"ma", "ema", "boll", "kc", "vwap", "dc", "ichimoku", "superTrend", "sar"}
)


def _ema_stack_bias_state(
    lines: Sequence[IndicatorLineReading], fan: MaFan | None
) -> tuple[IndicatorBias, str]:
    above_count = sum(1 for line in lines if line.price_vs_line == "above")
    below_count = sum(1 for line in lines if line.price_vs_line == "below")
    if fan is not None and fan.available:
        if fan.order == "stacked_up" and above_count >= len(lines) - 1:
            return "bullish", "stacked_up"
        if fan.order == "stacked_down" and below_count >= len(lines) - 1:
            return "bearish", "stacked_down"
        if above_count == len(lines):
            return "bullish", "price_above_all"
        if below_count == len(lines):
            return "bearish", "price_below_all"
        return "neutral", "mixed"
    bias: IndicatorBias = (
        "bullish"
        if above_count > below_count
        else "bearish"
        if below_count > above_count
        else "neutral"
    )
    return bias, f"price_{lines[0].price_vs_line}"


def _channel_pair_extra(
    t: str,
    sorted_pairs: Sequence[tuple[int, list[float | None]]],
    latest_close: float,
) -> dict[str, str | int | float | bool | None]:
    extra: dict[str, str | int | float | bool | None] = {}
    for idx in range(len(sorted_pairs) - 1):
        p_fast, s_fast = sorted_pairs[idx]
        p_slow, s_slow = sorted_pairs[idx + 1]
        if (
            p_fast >= 50
            and 1.08 <= (p_slow / p_fast) <= 1.3
            and s_fast[-1] is not None
            and s_slow[-1] is not None
        ):
            lo_c, hi_c = min(s_fast[-1], s_slow[-1]), max(s_fast[-1], s_slow[-1])
            c_state = (
                "above_channel"
                if latest_close > hi_c
                else "below_channel"
                if latest_close < lo_c
                else "inside_channel"
            )
            extra["channel_pair"] = f"{t.upper()}{p_fast}/{p_slow}"
            extra["channel_bounds"] = f"{format_channel_price(lo_c)}-{format_channel_price(hi_c)}"
            extra["channel_state"] = c_state
            break
    return extra


def _ema_ma_overlay(
    spec: IndicatorSpec,
    *,
    meta: IndicatorCatalogMeta,
    label: str,
    warmup_bars: int,
    raw_map: Mapping[str, tuple[list[float | None], int]],
    atr_series: Sequence[float | None],
    latest_close: float | None,
    output_language: str,
) -> IndicatorReading:
    t = spec.type
    p = spec.params
    sorted_pairs = sorted(
        [(int(val), raw_map[f"{t}{int(val)}"][0]) for val in p], key=lambda item: item[0]
    )
    lines = [
        line_reading(f"{t}{per}", s, price=latest_close, is_price_level=True)
        for per, s in sorted_pairs
    ]
    avail = all(line.available for line in lines)
    fan = (
        multi_series_fan([s for _, s in sorted_pairs], atr_series)
        if len(sorted_pairs) >= 2
        else None
    )
    bias: IndicatorBias = "unknown"
    state = "warming_up"
    extra: dict[str, str | int | float | bool | None] = {}
    if avail and latest_close is not None:
        bias, state = _ema_stack_bias_state(lines, fan)
        extra = _channel_pair_extra(t, sorted_pairs, latest_close)
    summary = ema_ma_summary(
        label, avail=avail, state=state, extra=extra, output_language=output_language
    )
    return IndicatorReading(
        type=t,
        params=list(p),
        label=label,
        group=meta.group,
        pane=meta.pane,
        available=avail,
        warmup_bars=warmup_bars,
        bias=bias,
        state=state,
        summary=summary,
        bars_since_event=fan.bars_since_cross if fan else None,
        lines=lines,
        fan=fan,
        extra=extra,
    )


def _channel_overlay(
    spec: IndicatorSpec,
    *,
    meta: IndicatorCatalogMeta,
    label: str,
    warmup_bars: int,
    raw_map: Mapping[str, tuple[list[float | None], int]],
    latest_close: float | None,
    output_language: str,
) -> tuple[IndicatorReading, tuple[float, float] | None, tuple[float, float] | None]:
    t = spec.type
    p = spec.params
    prefix = "bb" if t == "boll" else t
    mid_s = raw_map[f"{prefix}_mid"][0]
    up_s = raw_map[f"{prefix}_upper"][0]
    dn_s = raw_map[f"{prefix}_lower"][0]
    lines = [
        line_reading(f"{prefix}_upper", up_s, price=latest_close, is_price_level=True),
        line_reading(f"{prefix}_mid", mid_s, price=latest_close, is_price_level=True),
        line_reading(f"{prefix}_lower", dn_s, price=latest_close, is_price_level=True),
    ]
    mid_v = mid_s[-1] if mid_s else None
    up_v = up_s[-1] if up_s else None
    dn_v = dn_s[-1] if dn_s else None
    avail = mid_v is not None and up_v is not None and dn_v is not None
    bw_state, bw_summary, bw_val = _bollinger_bandwidth_state(
        up_v,
        dn_v,
        mid_v,
        up_s[-2] if len(up_s) > 1 else None,
        dn_s[-2] if len(dn_s) > 1 else None,
        mid_s[-2] if len(mid_s) > 1 else None,
        output_language=output_language,
    )
    boll_rail: tuple[float, float] | None = None
    kc_rail: tuple[float, float] | None = None
    if avail and up_v is not None and dn_v is not None and latest_close is not None:
        if t == "boll":
            boll_rail = (up_v, dn_v)
        elif t == "kc":
            kc_rail = (up_v, dn_v)
        pos_pct = (latest_close - dn_v) / max(up_v - dn_v, 1e-9) * 100.0
        c_bias: IndicatorBias = (
            "bullish"
            if latest_close > (mid_v or 0)
            else "bearish"
            if latest_close < (mid_v or 0)
            else "neutral"
        )
        c_state = (
            "above_upper"
            if latest_close > up_v
            else "below_lower"
            if latest_close < dn_v
            else "upper_half"
            if c_bias == "bullish"
            else "lower_half"
        )
        summary = channel_summary(
            t,
            label,
            avail=True,
            pos_pct=pos_pct,
            c_state=c_state,
            c_bias=c_bias,
            boll_pos=_bollinger_price_position(
                latest_close, up_v, dn_v, mid_v, output_language=output_language
            )
            if t == "boll"
            else None,
            bw_summary=bw_summary,
            output_language=output_language,
        )
        extra_c: dict[str, str | int | float | bool | None] = {
            "channel_position_pct": _format_number(pos_pct, 1),
            "bandwidth_ratio": _format_number(bw_val, 4),
        }
    else:
        c_bias = "unknown"
        c_state = "warming_up"
        summary = channel_summary(t, label, avail=False, output_language=output_language)
        extra_c = {}
    reading = IndicatorReading(
        type=t,
        params=list(p),
        label=label,
        group=meta.group,
        pane=meta.pane,
        available=avail,
        warmup_bars=warmup_bars,
        bias=c_bias,
        state=c_state,
        summary=summary,
        lines=lines,
        bandwidth_state=bw_state if t in {"boll", "kc"} else None,
        squeeze_on=(bw_state == "squeeze") if t == "boll" and avail else None,
        extra=extra_c,
    )
    return reading, boll_rail, kc_rail


def _ichimoku_overlay(
    spec: IndicatorSpec,
    *,
    meta: IndicatorCatalogMeta,
    label: str,
    warmup_bars: int,
    highs: list[float],
    lows: list[float],
    latest_close: float | None,
    output_language: str,
) -> IndicatorReading:
    t = spec.type
    p = spec.params
    p0, p1, p2 = int(p[0]), int(p[1]), int(p[2])
    tenkan, kijun, sa, sb, fut_a, fut_b = _ichimoku(highs, lows, p0, p1, p2)
    lines = [
        line_reading("tenkan", tenkan, price=latest_close, is_price_level=True),
        line_reading("kijun", kijun, price=latest_close, is_price_level=True),
        line_reading("senkou_a", sa, price=latest_close, is_price_level=True),
        line_reading("senkou_b", sb, price=latest_close, is_price_level=True),
    ]
    avail = (
        tenkan[-1] is not None
        and kijun[-1] is not None
        and sa[-1] is not None
        and sb[-1] is not None
    )
    fa_cur, fb_cur = (fut_a[-1] if fut_a else None), (fut_b[-1] if fut_b else None)
    fut_bias = (
        "bullish"
        if fa_cur is not None and fb_cur is not None and fa_cur > fb_cur
        else "bearish"
        if fa_cur is not None and fb_cur is not None and fa_cur < fb_cur
        else "flat"
    )
    if avail and latest_close is not None and sa[-1] is not None and sb[-1] is not None:
        c_top, c_bot = max(sa[-1], sb[-1]), min(sa[-1], sb[-1])
        if latest_close > c_top:
            i_bias: IndicatorBias = "bullish"
            i_state = "above_cloud"
        elif latest_close < c_bot:
            i_bias = "bearish"
            i_state = "below_cloud"
        else:
            i_bias = "neutral"
            i_state = "inside_cloud"
        summary = ichimoku_summary(
            label,
            avail=True,
            i_state=i_state,
            p1=p1,
            fut_bias=fut_bias,
            output_language=output_language,
        )
    else:
        i_bias, i_state = "unknown", "warming_up"
        summary = ichimoku_summary(
            label,
            avail=False,
            i_state=i_state,
            p1=p1,
            fut_bias=fut_bias,
            output_language=output_language,
        )
    return IndicatorReading(
        type=t,
        params=list(p),
        label=label,
        group=meta.group,
        pane=meta.pane,
        available=avail,
        warmup_bars=warmup_bars,
        bias=i_bias,
        state=i_state,
        summary=summary,
        bars_since_event=bars_since_pair_cross(tenkan, kijun),
        lines=lines,
        extra={
            "future_senkou_a": _format_number(fa_cur),
            "future_senkou_b": _format_number(fb_cur),
            "future_cloud_bias": fut_bias,
        },
    )


def _trailing_overlay(
    spec: IndicatorSpec,
    *,
    meta: IndicatorCatalogMeta,
    label: str,
    warmup_bars: int,
    highs: list[float],
    lows: list[float],
    closes: list[float],
    latest_close: float | None,
    output_language: str,
) -> IndicatorReading:
    t = spec.type
    p = spec.params
    if t == "superTrend":
        line_s, dir_s = _super_trend(highs, lows, closes, int(p[0]), float(p[1]))
        line_name = "supertrend"
    else:
        line_s, dir_s = _sar(highs, lows, float(p[0]), float(p[1]), float(p[2]))
        line_name = "sar"
    lines = [line_reading(line_name, line_s, price=latest_close, is_price_level=True)]
    cur_dir = dir_s[-1] if dir_s else None
    avail = lines[0].available and cur_dir is not None
    flip_bars = _bars_since_sign_flip(dir_s)
    s_bias: IndicatorBias = "bullish" if cur_dir == 1 else "bearish" if cur_dir == -1 else "unknown"
    s_state = (
        "bullish_trend" if cur_dir == 1 else "bearish_trend" if cur_dir == -1 else "warming_up"
    )
    summary = trailing_trend_summary(
        label,
        avail=avail,
        cur_dir=cur_dir,
        flip_bars=flip_bars,
        output_language=output_language,
    )
    return IndicatorReading(
        type=t,
        params=list(p),
        label=label,
        group=meta.group,
        pane=meta.pane,
        available=avail,
        warmup_bars=warmup_bars,
        bias=s_bias,
        state=s_state,
        summary=summary,
        bars_since_event=flip_bars,
        lines=lines,
    )


def build_overlay_reading(
    spec: IndicatorSpec,
    *,
    meta: IndicatorCatalogMeta,
    label: str,
    warmup_bars: int,
    raw_map: Mapping[str, tuple[list[float | None], int]],
    highs: list[float],
    lows: list[float],
    closes: list[float],
    atr_series: Sequence[float | None],
    output_language: str = "zh-CN",
) -> tuple[IndicatorReading, tuple[float, float] | None, tuple[float, float] | None]:
    """构建主图趋势/通道叠加指标读数，并返回可选的 `(boll_rails, kc_rails)` 供 TTM Squeeze 合流。"""
    latest_close = closes[-1] if closes else None
    t = spec.type
    if t in {"ma", "ema"}:
        reading = _ema_ma_overlay(
            spec,
            meta=meta,
            label=label,
            warmup_bars=warmup_bars,
            raw_map=raw_map,
            atr_series=atr_series,
            latest_close=latest_close,
            output_language=output_language,
        )
        return reading, None, None
    if t in {"boll", "kc", "vwap", "dc"}:
        return _channel_overlay(
            spec,
            meta=meta,
            label=label,
            warmup_bars=warmup_bars,
            raw_map=raw_map,
            latest_close=latest_close,
            output_language=output_language,
        )
    if t == "ichimoku":
        reading = _ichimoku_overlay(
            spec,
            meta=meta,
            label=label,
            warmup_bars=warmup_bars,
            highs=highs,
            lows=lows,
            latest_close=latest_close,
            output_language=output_language,
        )
        return reading, None, None
    reading = _trailing_overlay(
        spec,
        meta=meta,
        label=label,
        warmup_bars=warmup_bars,
        highs=highs,
        lows=lows,
        closes=closes,
        latest_close=latest_close,
        output_language=output_language,
    )
    return reading, None, None
