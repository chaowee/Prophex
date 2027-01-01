"""统一指标结构化语义读数引擎。

将任意 `IndicatorSpec` 组合转化为带斜率、分位、交叉距今根数、通道位置与同源背离输入的
`IndicatorReading` 列表，并在同时启用 `BOLL` 与 `KC` 时自动合成 TTM Squeeze 挤压标志。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from prophex_gateway.contracts.generated import (
    IndicatorBias,
)
from prophex_gateway.models.technical import (
    IndicatorLineReading,
    IndicatorReading,
    IndicatorSpec,
)
from prophex_gateway.services.technical.average_fan import bars_since_pair_cross
from prophex_gateway.services.technical.indicator_catalog import (
    IndicatorCatalogMeta,
    format_indicator_spec,
    get_indicator_meta,
)
from prophex_gateway.services.technical.indicator_semantics_overlays import (
    OVERLAY_INDICATOR_TYPES,
    build_overlay_reading,
    line_reading,
    price_vs_level,
)
from prophex_gateway.services.technical.indicator_spec_series import (
    _cvd,
    compute_spec_series,
)
from prophex_gateway.services.technical.indicator_summary_copy import (
    flow_ratio_summary,
    generic_indicator_summary,
    macd_summary,
    ttm_squeeze_suffix,
)
from prophex_gateway.services.technical.indicators import (
    _adx_strength,
    _adx_trend_bias,
    _direction,
    _format_number,
    _macd_cross_signal,
    _macd_histogram_state,
    _macd_zero_axis,
    _rsi_regime,
    _rsi_zone,
)

_FLOW_RATIO_WINDOW = 20
_FOUR_DIGIT_GENERIC_TYPES = frozenset({"trix", "dma", "mtm", "ao", "atr"})
_PAIR_CROSS_GENERIC_TYPES = frozenset(
    {"stochRsi", "kdj", "trix", "dma", "roc", "mtm", "psy", "emv", "vr"}
)


@dataclass(frozen=True)
class _EvalInput:
    spec: IndicatorSpec
    meta: IndicatorCatalogMeta
    label: str
    warmup_bars: int
    raw_map: Mapping[str, tuple[list[float | None], int]]
    closes: list[float]
    volumes: list[float]
    taker_buy_volumes: Sequence[float | None]
    latest_close: float | None
    output_language: str


@dataclass(frozen=True)
class _GenericClassification:
    bias: IndicatorBias
    state: str
    divergence_entry: tuple[str, Sequence[float | None]] | None = None


_DedicatedEvaluator = Callable[[_EvalInput, dict[str, Sequence[float | None]]], IndicatorReading]
_GenericClassifier = Callable[
    [IndicatorSpec, float, list[list[float | None]], float | None], _GenericClassification
]


def _window_flow_ratio(
    cum_series: Sequence[float | None], volumes: Sequence[float], window: int
) -> tuple[float | None, float | None]:
    w = max(5, window)
    if len(cum_series) < w * 2 + 1:
        return None, None
    c_now, c_mid, c_old = cum_series[-1], cum_series[-w - 1], cum_series[-2 * w - 1]
    if c_now is None or c_mid is None or c_old is None:
        return None, None
    v_now = sum(volumes[-w:])
    v_old = sum(volumes[-2 * w : -w])
    if v_now <= 0 or v_old <= 0:
        return None, None
    return (c_now - c_mid) / v_now, (c_mid - c_old) / v_old


def _eval_macd(
    inp: _EvalInput, divergence_map: dict[str, Sequence[float | None]]
) -> IndicatorReading:
    p = inp.spec.params
    m_line = inp.raw_map["macd_line"][0]
    m_sig = inp.raw_map["macd_signal"][0]
    m_hist = inp.raw_map["macd_histogram"][0]
    lines = [
        line_reading("macd_line", m_line),
        line_reading("macd_signal", m_sig),
        line_reading("macd_histogram", m_hist),
    ]
    avail = all(item.available for item in lines)
    zero_axis = _macd_zero_axis(m_line[-1] if m_line else None)
    cross_sig = _macd_cross_signal(
        m_line[-1] if m_line else None,
        m_line[-2] if len(m_line) > 1 else None,
        m_sig[-1] if m_sig else None,
        m_sig[-2] if len(m_sig) > 1 else None,
    )
    hist_state = _macd_histogram_state(
        m_hist[-1] if m_hist else None,
        m_hist[-2] if len(m_hist) > 1 else None,
    )
    h_cur = m_hist[-1] if m_hist else None
    m_bias: IndicatorBias = (
        "bullish"
        if h_cur is not None and h_cur > 0
        else "bearish"
        if h_cur is not None and h_cur < 0
        else "neutral"
        if avail
        else "unknown"
    )
    divergence_map[f"macd_histogram({int(p[0])},{int(p[1])},{int(p[2])})"] = m_hist
    return IndicatorReading(
        type=inp.spec.type,
        params=list(p),
        label=inp.label,
        group=inp.meta.group,
        pane=inp.meta.pane,
        available=avail,
        warmup_bars=inp.warmup_bars,
        bias=m_bias,
        state=f"{zero_axis}:{hist_state}",
        summary=macd_summary(
            inp.label,
            avail=avail,
            zero_axis=zero_axis,
            bias=m_bias,
            hist_state=hist_state,
            output_language=inp.output_language,
        ),
        bars_since_event=bars_since_pair_cross(m_line, m_sig),
        lines=lines,
        macd_zero_axis=zero_axis,
        macd_cross_signal=cross_sig,
        macd_histogram_state=hist_state,
    )


def _eval_rsi(
    inp: _EvalInput, divergence_map: dict[str, Sequence[float | None]]
) -> IndicatorReading:
    p = inp.spec.params
    lines: list[IndicatorLineReading] = []
    primary_rsi: float | None = None
    primary_period = int(p[0])
    for idx, val in enumerate(p):
        per = int(val)
        key_name = "rsi" if (len(p) == 1 and per == 14) else f"rsi{per}"
        series = inp.raw_map[key_name][0]
        lines.append(line_reading(key_name, series, digits=2))
        divergence_map["rsi" if (len(p) == 1 and per == 14) else f"rsi({per})"] = series
        if idx == 0:
            primary_rsi = series[-1] if series else None
    z_state, z_summary = _rsi_zone(primary_rsi, primary_period, output_language=inp.output_language)
    reg = _rsi_regime(primary_rsi)
    r_bias: IndicatorBias = (
        "bullish"
        if reg == "bull_range"
        else "bearish"
        if reg == "bear_range"
        else "neutral"
        if reg == "neutral_range"
        else "unknown"
    )
    return IndicatorReading(
        type=inp.spec.type,
        params=list(p),
        label=inp.label,
        group=inp.meta.group,
        pane=inp.meta.pane,
        available=all(item.available for item in lines),
        warmup_bars=inp.warmup_bars,
        bias=r_bias,
        state=z_state,
        summary=z_summary,
        lines=lines,
        rsi_zone_state=z_state,
        rsi_regime=reg,
    )


def _eval_dmi(
    inp: _EvalInput, _divergence_map: dict[str, Sequence[float | None]]
) -> IndicatorReading:
    pdi_s, mdi_s, adx_s, adxr_s = (
        inp.raw_map["plus_di"][0],
        inp.raw_map["minus_di"][0],
        inp.raw_map["adx"][0],
        inp.raw_map["adxr"][0],
    )
    lines = [
        line_reading("plus_di", pdi_s, digits=2),
        line_reading("minus_di", mdi_s, digits=2),
        line_reading("adx", adx_s, digits=2),
        line_reading("adxr", adxr_s, digits=2),
    ]
    adx_cur = adx_s[-1] if adx_s else None
    str_state, str_summary = _adx_strength(adx_cur, output_language=inp.output_language)
    d_bias = _adx_trend_bias(
        pdi_s[-1] if pdi_s else None,
        mdi_s[-1] if mdi_s else None,
    )
    return IndicatorReading(
        type=inp.spec.type,
        params=list(inp.spec.params),
        label=inp.label,
        group=inp.meta.group,
        pane=inp.meta.pane,
        available=adx_cur is not None,
        warmup_bars=inp.warmup_bars,
        bias=d_bias,
        state=str_state,
        summary=str_summary,
        bars_since_event=bars_since_pair_cross(pdi_s, mdi_s),
        lines=lines,
        adx_strength_state=str_state,
    )


def _eval_flow_indicator(
    inp: _EvalInput, divergence_map: dict[str, Sequence[float | None]]
) -> IndicatorReading:
    t = inp.spec.type
    p = inp.spec.params
    ma_win = int(p[0]) if p else None
    ratio_win = int(p[0]) if (t == "cvd" and p) else _FLOW_RATIO_WINDOW
    if t == "cvd":
        d_s, cum_s, ma_s, ratio_s = _cvd(inp.volumes, inp.taker_buy_volumes, ma_win)
        cur_ratio = ratio_s[-1] if ratio_s else None
        lines = [
            line_reading("cvd_delta", d_s, digits=2),
            line_reading("cvd_window_ratio", ratio_s, digits=4),
        ]
        if ma_win is not None:
            # 累计曲线绝对值随窗口起点零点平移，输出 (cum - ma) 相对偏离以保持严格平移不变性。
            cvd_vs_ma = [
                (c - m) if (c is not None and m is not None) else None
                for c, m in zip(cum_s, ma_s, strict=True)
            ]
            lines.append(line_reading(f"cvd_vs_ma{ma_win}", cvd_vs_ma, digits=2))
        if any(v is not None for v in cum_s):
            divergence_map[f"cvd({ma_win})" if ma_win is not None else "cvd"] = cum_s
    elif t == "obv":
        obv_raw = inp.raw_map["obv"][0]
        cur_ratio, prev_ratio = _window_flow_ratio(obv_raw, inp.volumes, _FLOW_RATIO_WINDOW)
        lines = [
            IndicatorLineReading(
                name="obv_window_ratio",
                value=_format_number(cur_ratio, 4),
                previous=_format_number(prev_ratio, 4),
                direction=_direction(cur_ratio, prev_ratio),
                available=cur_ratio is not None,
            )
        ]
        if ma_win is not None and f"ma_obv{ma_win}" in inp.raw_map:
            ma_obv = inp.raw_map[f"ma_obv{ma_win}"][0]
            obv_vs_ma = [
                (o - m) if (o is not None and m is not None) else None
                for o, m in zip(obv_raw, ma_obv, strict=True)
            ]
            lines.append(line_reading(f"obv_vs_ma{ma_win}", obv_vs_ma, digits=2))
        divergence_map[f"obv({ma_win})" if ma_win is not None else "obv"] = obv_raw
    else:
        pvt_raw = inp.raw_map["pvt"][0]
        cur_ratio, prev_ratio = _window_flow_ratio(pvt_raw, inp.volumes, _FLOW_RATIO_WINDOW)
        lines = [
            IndicatorLineReading(
                name="pvt_window_ratio",
                value=_format_number(cur_ratio, 4),
                previous=_format_number(prev_ratio, 4),
                direction=_direction(cur_ratio, prev_ratio),
                available=cur_ratio is not None,
            )
        ]
        divergence_map["pvt"] = pvt_raw

    avail = cur_ratio is not None
    price_5b = (inp.closes[-1] - inp.closes[-6]) if len(inp.closes) >= 6 else 0.0
    if not avail or cur_ratio is None:
        f_bias: IndicatorBias = "unknown"
        f_state = (
            "missing_taker_volume"
            if t == "cvd" and not any(v is not None for v in inp.taker_buy_volumes)
            else "unavailable"
        )
        summary = flow_ratio_summary(
            inp.label,
            avail=False,
            ratio_win=ratio_win,
            cur_ratio=None,
            bias=f_bias,
            state=f_state,
            output_language=inp.output_language,
        )
    else:
        f_bias = "bullish" if cur_ratio > 0.02 else "bearish" if cur_ratio < -0.02 else "neutral"
        if price_5b > 0 and cur_ratio < -0.03:
            f_state = "bearish_absorption"
        elif price_5b < 0 and cur_ratio > 0.03:
            f_state = "bullish_absorption"
        else:
            f_state = (
                "aggressive_buying"
                if f_bias == "bullish"
                else "aggressive_selling"
                if f_bias == "bearish"
                else "balanced"
            )
        summary = flow_ratio_summary(
            inp.label,
            avail=True,
            ratio_win=ratio_win,
            cur_ratio=cur_ratio,
            bias=f_bias,
            state=f_state,
            output_language=inp.output_language,
        )
    return IndicatorReading(
        type=t,
        params=list(p),
        label=inp.label,
        group=inp.meta.group,
        pane=inp.meta.pane,
        available=avail,
        warmup_bars=inp.warmup_bars,
        bias=f_bias,
        state=f_state,
        summary=summary,
        lines=lines,
    )


def _classify_stoch_rsi(
    spec: IndicatorSpec,
    cur_v: float,
    series_list: list[list[float | None]],
    _latest_close: float | None,
) -> _GenericClassification:
    d_v = series_list[1][-1] if len(series_list) > 1 else None
    bias: IndicatorBias = (
        "bullish"
        if (d_v is not None and cur_v > d_v)
        else "bearish"
        if (d_v is not None and cur_v < d_v)
        else "neutral"
    )
    state = "overbought" if cur_v >= 80 else "oversold" if cur_v <= 20 else "mid_range"
    div_key = f"stochRsi_k({','.join(str(int(x)) for x in spec.params)})"
    return _GenericClassification(
        bias=bias, state=state, divergence_entry=(div_key, series_list[0])
    )


def _classify_mfi(
    spec: IndicatorSpec,
    cur_v: float,
    series_list: list[list[float | None]],
    _latest_close: float | None,
) -> _GenericClassification:
    bias: IndicatorBias = "bullish" if cur_v >= 55 else "bearish" if cur_v <= 45 else "neutral"
    state = "overbought" if cur_v >= 80 else "oversold" if cur_v <= 20 else "neutral"
    return _GenericClassification(
        bias=bias, state=state, divergence_entry=(f"mfi({int(spec.params[0])})", series_list[0])
    )


def _classify_kdj(
    spec: IndicatorSpec,
    cur_v: float,
    series_list: list[list[float | None]],
    _latest_close: float | None,
) -> _GenericClassification:
    d_v = series_list[1][-1] if len(series_list) > 1 else None
    bias: IndicatorBias = (
        "bullish"
        if (d_v is not None and cur_v > d_v)
        else "bearish"
        if (d_v is not None and cur_v < d_v)
        else "neutral"
    )
    state = (
        "golden_alignment"
        if bias == "bullish"
        else "dead_alignment"
        if bias == "bearish"
        else "flat"
    )
    div_key = f"kdj_k({','.join(str(int(x)) for x in spec.params)})"
    return _GenericClassification(
        bias=bias, state=state, divergence_entry=(div_key, series_list[0])
    )


def _classify_cci(
    spec: IndicatorSpec,
    cur_v: float,
    series_list: list[list[float | None]],
    _latest_close: float | None,
) -> _GenericClassification:
    bias: IndicatorBias = "bullish" if cur_v > 100 else "bearish" if cur_v < -100 else "neutral"
    state = "above_100" if cur_v > 100 else "below_minus_100" if cur_v < -100 else "normal"
    return _GenericClassification(
        bias=bias, state=state, divergence_entry=(f"cci({int(spec.params[0])})", series_list[0])
    )


def _classify_vr(
    spec: IndicatorSpec,
    cur_v: float,
    series_list: list[list[float | None]],
    _latest_close: float | None,
) -> _GenericClassification:
    bias: IndicatorBias = "bullish" if cur_v > 160 else "bearish" if cur_v < 70 else "neutral"
    div_key = f"vr({int(spec.params[0])},{int(spec.params[1])})"
    return _GenericClassification(
        bias=bias, state="active", divergence_entry=(div_key, series_list[0])
    )


def _classify_price_level(
    _spec: IndicatorSpec,
    cur_v: float,
    _series_list: list[list[float | None]],
    latest_close: float | None,
) -> _GenericClassification:
    if latest_close is None:
        return _GenericClassification(bias="neutral", state="active")
    bias: IndicatorBias = (
        "bullish" if latest_close > cur_v else "bearish" if latest_close < cur_v else "neutral"
    )
    return _GenericClassification(bias=bias, state=f"price_{price_vs_level(latest_close, cur_v)}")


def _classify_zero_axis(
    _spec: IndicatorSpec,
    cur_v: float,
    _series_list: list[list[float | None]],
    _latest_close: float | None,
) -> _GenericClassification:
    bias: IndicatorBias = "bullish" if cur_v > 0 else "bearish" if cur_v < 0 else "neutral"
    state = "above_zero" if cur_v > 0 else "below_zero" if cur_v < 0 else "at_zero"
    return _GenericClassification(bias=bias, state=state)


def _classify_wr(
    _spec: IndicatorSpec,
    cur_v: float,
    _series_list: list[list[float | None]],
    _latest_close: float | None,
) -> _GenericClassification:
    bias: IndicatorBias = "bullish" if cur_v > -50 else "bearish"
    state = "overbought" if cur_v >= -20 else "oversold" if cur_v <= -80 else "mid_range"
    return _GenericClassification(bias=bias, state=state)


def _classify_volume(
    _spec: IndicatorSpec,
    cur_v: float,
    series_list: list[list[float | None]],
    _latest_close: float | None,
) -> _GenericClassification:
    vol_ma = series_list[1][-1] if len(series_list) > 1 else None
    if vol_ma is None or vol_ma <= 0:
        return _GenericClassification(bias="neutral", state="active")
    rel = cur_v / vol_ma
    state = "volume_surge" if rel >= 1.5 else "volume_dry" if rel <= 0.6 else "normal_volume"
    return _GenericClassification(bias="neutral", state=state)


_DEDICATED_HANDLERS: Mapping[str, _DedicatedEvaluator] = {
    "macd": _eval_macd,
    "rsi": _eval_rsi,
    "dmi": _eval_dmi,
    "cvd": _eval_flow_indicator,
    "obv": _eval_flow_indicator,
    "pvt": _eval_flow_indicator,
}

_GENERIC_CLASSIFIERS: Mapping[str, _GenericClassifier] = {
    "stochRsi": _classify_stoch_rsi,
    "mfi": _classify_mfi,
    "kdj": _classify_kdj,
    "cci": _classify_cci,
    "vr": _classify_vr,
    "sma": _classify_price_level,
    "bbi": _classify_price_level,
    "trix": _classify_zero_axis,
    "dma": _classify_zero_axis,
    "roc": _classify_zero_axis,
    "mtm": _classify_zero_axis,
    "ao": _classify_zero_axis,
    "emv": _classify_zero_axis,
    "bias": _classify_zero_axis,
    "wr": _classify_wr,
    "volume": _classify_volume,
}


def _eval_generic_indicator(
    inp: _EvalInput, divergence_map: dict[str, Sequence[float | None]]
) -> IndicatorReading:
    t = inp.spec.type
    is_price_overlay = inp.meta.pane == "main"
    lines = [
        line_reading(
            line_name,
            series,
            price=inp.latest_close if is_price_overlay else None,
            is_price_level=is_price_overlay,
            digits=4 if t in _FOUR_DIGIT_GENERIC_TYPES else 2,
        )
        for line_name, (series, _) in inp.raw_map.items()
    ]
    avail = any(item.available for item in lines)
    series_list = [series for series, _ in inp.raw_map.values()]
    cur_v = series_list[0][-1] if series_list and series_list[0] else None
    g_bias: IndicatorBias = "neutral" if avail else "unknown"
    g_state = "active" if avail else "warming_up"
    cross_bars = (
        bars_since_pair_cross(series_list[0], series_list[1])
        if len(series_list) >= 2 and t in _PAIR_CROSS_GENERIC_TYPES
        else None
    )
    classifier = _GENERIC_CLASSIFIERS.get(t)
    if avail and cur_v is not None and classifier is not None:
        classified = classifier(inp.spec, cur_v, series_list, inp.latest_close)
        g_bias = classified.bias
        g_state = classified.state
        if classified.divergence_entry is not None:
            div_key, div_series = classified.divergence_entry
            divergence_map[div_key] = div_series

    summary_parts = [f"{ln.name}={ln.value}" for ln in lines[:3] if ln.value is not None]
    return IndicatorReading(
        type=t,
        params=list(inp.spec.params),
        label=inp.label,
        group=inp.meta.group,
        pane=inp.meta.pane,
        available=avail,
        warmup_bars=inp.warmup_bars,
        bias=g_bias,
        state=g_state,
        summary=generic_indicator_summary(
            inp.label,
            avail=avail,
            summary_parts=summary_parts,
            output_language=inp.output_language,
        ),
        bars_since_event=cross_bars,
        lines=lines,
    )


def _apply_ttm_squeeze(
    readings: list[IndicatorReading],
    boll_rails: tuple[float, float] | None,
    kc_rails: tuple[float, float] | None,
    *,
    output_language: str,
) -> None:
    if boll_rails is None or kc_rails is None:
        return
    ttm_squeeze = boll_rails[0] < kc_rails[0] and boll_rails[1] > kc_rails[1]
    for idx, item in enumerate(readings):
        if item.type not in {"boll", "kc"}:
            continue
        updated_extra = dict(item.extra)
        updated_extra["ttm_squeeze"] = ttm_squeeze
        suffix = ttm_squeeze_suffix(squeeze_on=ttm_squeeze, output_language=output_language)
        readings[idx] = item.model_copy(
            update={
                "squeeze_on": ttm_squeeze or item.squeeze_on,
                "bandwidth_state": "squeeze" if ttm_squeeze else item.bandwidth_state,
                "summary": item.summary + suffix,
                "extra": updated_extra,
            }
        )


def evaluate_indicators(
    specs: Sequence[IndicatorSpec],
    *,
    opens: list[float],
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
    taker_buy_volumes: Sequence[float | None],
    atr_series: Sequence[float | None],
    output_language: str = "zh-CN",
) -> tuple[list[IndicatorReading], dict[str, Sequence[float | None]]]:
    """对一组 `IndicatorSpec` 同步产出结构化读数清单与同源背离候选序列字典。"""
    latest_close = closes[-1] if closes else None
    readings: list[IndicatorReading] = []
    divergence_map: dict[str, Sequence[float | None]] = {}
    boll_rails: tuple[float, float] | None = None
    kc_rails: tuple[float, float] | None = None

    for spec in specs:
        meta = get_indicator_meta(spec.type)
        label = format_indicator_spec(spec)
        if spec.type in {"ichimoku", "superTrend", "sar", "cvd"}:
            p = spec.params
            raw_map: dict[str, tuple[list[float | None], int]] = {}
            if spec.type == "ichimoku":
                warmup_bars = max(int(p[0]), int(p[1]), int(p[2])) + int(p[1])
            elif spec.type == "superTrend":
                warmup_bars = int(p[0]) + 1
            elif spec.type == "sar":
                warmup_bars = 2
            else:
                warmup_bars = int(p[0]) if p else 1
        else:
            raw_map = compute_spec_series(
                spec,
                opens=opens,
                highs=highs,
                lows=lows,
                closes=closes,
                volumes=volumes,
                taker_buy_volumes=taker_buy_volumes,
            )
            warmup_bars = max((warmup for _, warmup in raw_map.values()), default=1)
        if spec.type in OVERLAY_INDICATOR_TYPES:
            overlay_reading, b_rail, k_rail = build_overlay_reading(
                spec,
                meta=meta,
                label=label,
                warmup_bars=warmup_bars,
                raw_map=raw_map,
                highs=highs,
                lows=lows,
                closes=closes,
                atr_series=atr_series,
                output_language=output_language,
            )
            if b_rail is not None:
                boll_rails = b_rail
            if k_rail is not None:
                kc_rails = k_rail
            readings.append(overlay_reading)
            continue

        inp = _EvalInput(
            spec=spec,
            meta=meta,
            label=label,
            warmup_bars=warmup_bars,
            raw_map=raw_map,
            closes=closes,
            volumes=volumes,
            taker_buy_volumes=taker_buy_volumes,
            latest_close=latest_close,
            output_language=output_language,
        )
        handler = _DEDICATED_HANDLERS.get(spec.type, _eval_generic_indicator)
        readings.append(handler(inp, divergence_map))

    _apply_ttm_squeeze(readings, boll_rails, kc_rails, output_language=output_language)
    return readings, divergence_map
