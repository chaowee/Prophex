"""统一指标结构化语义读数引擎。

将任意 `IndicatorSpec` 组合转化为带斜率、分位、交叉距今根数、通道位置与同源背离输入的
`IndicatorReading` 列表，并在同时启用 `BOLL` 与 `KC` 时自动合成 TTM Squeeze 挤压标志。
"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.models.technical import (
    IndicatorBias,
    IndicatorLineReading,
    IndicatorReading,
    IndicatorSpec,
)
from prophex_gateway.services.technical.average_fan import bars_since_pair_cross
from prophex_gateway.services.technical.indicator_catalog import (
    format_indicator_spec,
    get_indicator_meta,
)
from prophex_gateway.services.technical.indicator_semantics_overlays import (
    OVERLAY_INDICATOR_TYPES,
    build_overlay_reading,
    line_reading,
    price_vs_level,
)
from prophex_gateway.services.technical.indicators import (
    _adx_strength,
    _adx_trend_bias,
    _direction,
    _format_number,
    _macd_cross_signal,
    _macd_histogram_state,
    _macd_zero_axis,
    _obv,
    _rsi_regime,
    _rsi_zone,
)
from prophex_gateway.services.technical.indicators_extended import (
    _cvd,
    _pvt,
    compute_spec_series,
)

_FLOW_RATIO_WINDOW = 20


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
        raw_map = compute_spec_series(
            spec,
            opens=opens,
            highs=highs,
            lows=lows,
            closes=closes,
            volumes=volumes,
            taker_buy_volumes=taker_buy_volumes,
        )
        w_bars = max((warmup for _, warmup in raw_map.values()), default=1)
        t = spec.type
        p = spec.params

        if t in OVERLAY_INDICATOR_TYPES:
            overlay_reading, b_rail, k_rail = build_overlay_reading(
                spec,
                meta=meta,
                label=label,
                warmup_bars=w_bars,
                raw_map=raw_map,
                highs=highs,
                lows=lows,
                closes=closes,
                atr_series=atr_series,
            )
            if b_rail is not None:
                boll_rails = b_rail
            if k_rail is not None:
                kc_rails = k_rail
            readings.append(overlay_reading)
            continue

        if t == "macd":
            m_line = raw_map["macd_line"][0]
            m_sig = raw_map["macd_signal"][0]
            m_hist = raw_map["macd_histogram"][0]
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
            cross_age = bars_since_pair_cross(m_line, m_sig)
            div_key = f"macd_histogram({int(p[0])},{int(p[1])},{int(p[2])})"
            divergence_map[div_key] = m_hist
            readings.append(
                IndicatorReading(
                    type=t,
                    params=list(p),
                    label=label,
                    group=meta.group,
                    pane=meta.pane,
                    available=avail,
                    warmup_bars=w_bars,
                    bias=m_bias,
                    state=f"{zero_axis}:{hist_state}",
                    summary=(
                        f"{label}：DIF 位于零轴{'上方' if zero_axis == 'above_zero' else '下方' if zero_axis == 'below_zero' else '附近'}，柱体{'多头' if m_bias == 'bullish' else '空头'}{hist_state}"
                        if avail
                        else f"{label} 预热不足"
                    ),
                    bars_since_event=cross_age,
                    lines=lines,
                    macd_zero_axis=zero_axis,
                    macd_cross_signal=cross_sig,
                    macd_histogram_state=hist_state,
                )
            )
            continue

        if t == "rsi":
            lines = []
            primary_rsi: float | None = None
            primary_period = int(p[0])
            for idx, val in enumerate(p):
                per = int(val)
                key_name = "rsi" if (len(p) == 1 and per == 14) else f"rsi{per}"
                s = raw_map[key_name][0]
                lines.append(line_reading(key_name, s, digits=2))
                divergence_map["rsi" if (len(p) == 1 and per == 14) else f"rsi({per})"] = s
                if idx == 0:
                    primary_rsi = s[-1] if s else None
            z_state, z_summary = _rsi_zone(primary_rsi, primary_period)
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
            readings.append(
                IndicatorReading(
                    type=t,
                    params=list(p),
                    label=label,
                    group=meta.group,
                    pane=meta.pane,
                    available=all(item.available for item in lines),
                    warmup_bars=w_bars,
                    bias=r_bias,
                    state=z_state,
                    summary=z_summary,
                    lines=lines,
                    rsi_zone_state=z_state,
                    rsi_regime=reg,
                )
            )
            continue

        if t == "dmi":
            pdi_s, mdi_s, adx_s, adxr_s = (
                raw_map["plus_di"][0],
                raw_map["minus_di"][0],
                raw_map["adx"][0],
                raw_map["adxr"][0],
            )
            lines = [
                line_reading("plus_di", pdi_s, digits=2),
                line_reading("minus_di", mdi_s, digits=2),
                line_reading("adx", adx_s, digits=2),
                line_reading("adxr", adxr_s, digits=2),
            ]
            adx_cur = adx_s[-1] if adx_s else None
            str_state, str_summary = _adx_strength(adx_cur)
            d_bias = _adx_trend_bias(
                pdi_s[-1] if pdi_s else None,
                mdi_s[-1] if mdi_s else None,
            )
            readings.append(
                IndicatorReading(
                    type=t,
                    params=list(p),
                    label=label,
                    group=meta.group,
                    pane=meta.pane,
                    available=adx_cur is not None,
                    warmup_bars=w_bars,
                    bias=d_bias,
                    state=str_state,
                    summary=str_summary,
                    bars_since_event=bars_since_pair_cross(pdi_s, mdi_s),
                    lines=lines,
                    adx_strength_state=str_state,
                )
            )
            continue

        if t in {"cvd", "obv", "pvt"}:
            ma_win = int(p[0]) if p else None
            ratio_win = int(p[0]) if (t == "cvd" and p) else _FLOW_RATIO_WINDOW
            if t == "cvd":
                d_s, cum_s, ma_s, ratio_s = _cvd(volumes, taker_buy_volumes, ma_win)
                cur_ratio = ratio_s[-1] if ratio_s else None
                prev_ratio = ratio_s[-ratio_win - 1] if len(ratio_s) > ratio_win else None
                lines = [
                    line_reading("cvd_delta", d_s, digits=2),
                    line_reading("cvd_window_ratio", ratio_s, digits=4),
                ]
                if ma_win is not None:
                    lines.append(line_reading(f"ma_cvd{ma_win}", ma_s, digits=2))
                avail = cur_ratio is not None
                if any(v is not None for v in cum_s):
                    divergence_map[f"cvd({ma_win})" if ma_win is not None else "cvd"] = cum_s
            elif t == "obv":
                obv_raw: list[float | None] = [float(v) for v in _obv(closes, volumes)]
                cur_ratio, prev_ratio = _window_flow_ratio(obv_raw, volumes, _FLOW_RATIO_WINDOW)
                lines = [
                    IndicatorLineReading(
                        name="obv_window_ratio",
                        value=_format_number(cur_ratio, 4),
                        previous=_format_number(prev_ratio, 4),
                        direction=_direction(cur_ratio, prev_ratio),
                        available=cur_ratio is not None,
                    )
                ]
                if ma_win is not None and f"ma_obv{ma_win}" in raw_map:
                    lines.append(
                        line_reading(f"ma_obv{ma_win}", raw_map[f"ma_obv{ma_win}"][0], digits=2)
                    )
                avail = cur_ratio is not None
                divergence_map[f"obv({ma_win})" if ma_win is not None else "obv"] = obv_raw
            else:
                pvt_raw = _pvt(closes, volumes)
                cur_ratio, prev_ratio = _window_flow_ratio(pvt_raw, volumes, _FLOW_RATIO_WINDOW)
                lines = [
                    IndicatorLineReading(
                        name="pvt_window_ratio",
                        value=_format_number(cur_ratio, 4),
                        previous=_format_number(prev_ratio, 4),
                        direction=_direction(cur_ratio, prev_ratio),
                        available=cur_ratio is not None,
                    )
                ]
                avail = cur_ratio is not None
                divergence_map["pvt"] = pvt_raw
            price_5b = (closes[-1] - closes[-6]) if len(closes) >= 6 else 0.0
            if not avail or cur_ratio is None:
                f_bias: IndicatorBias = "unknown"
                f_state = (
                    "missing_taker_volume"
                    if t == "cvd" and not any(v is not None for v in taker_buy_volumes)
                    else "unavailable"
                )
                summary = f"{label} 缺少主动成交明细或样本不足，未计算净流量比"
            else:
                f_bias = (
                    "bullish" if cur_ratio > 0.02 else "bearish" if cur_ratio < -0.02 else "neutral"
                )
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
                summary = f"{label}：近 {ratio_win} 根归一化净流量比 {cur_ratio:+.4f}（{'买盘主导' if f_bias == 'bullish' else '卖盘主导' if f_bias == 'bearish' else '买卖均衡'}{'，与近5根价格背离提示被动吸收' if 'absorption' in f_state else ''}）"
            readings.append(
                IndicatorReading(
                    type=t,
                    params=list(p),
                    label=label,
                    group=meta.group,
                    pane=meta.pane,
                    available=avail,
                    warmup_bars=w_bars,
                    bias=f_bias,
                    state=f_state,
                    summary=summary,
                    lines=lines,
                )
            )
            continue

        is_price_overlay = meta.pane == "main"
        lines = [
            line_reading(
                line_name,
                series,
                price=latest_close if is_price_overlay else None,
                is_price_level=is_price_overlay,
                digits=4 if t in {"trix", "dma", "mtm", "ao", "atr"} else 2,
            )
            for line_name, (series, _) in raw_map.items()
        ]
        avail = any(item.available for item in lines)
        first_series = next(iter(raw_map.values()))[0]
        cur_v = first_series[-1] if first_series else None
        g_bias: IndicatorBias = "neutral" if avail else "unknown"
        g_state = "active" if avail else "warming_up"
        cross_bars: int | None = None
        series_list = [s for s, _ in raw_map.values()]
        if len(series_list) >= 2 and t in {
            "stochRsi",
            "kdj",
            "trix",
            "dma",
            "roc",
            "mtm",
            "psy",
            "emv",
            "vr",
        }:
            cross_bars = bars_since_pair_cross(series_list[0], series_list[1])

        if avail and cur_v is not None:
            if t == "stochRsi":
                d_v = series_list[1][-1] if len(series_list) > 1 else None
                g_bias = (
                    "bullish"
                    if (d_v is not None and cur_v > d_v)
                    else "bearish"
                    if (d_v is not None and cur_v < d_v)
                    else "neutral"
                )
                g_state = (
                    "overbought" if cur_v >= 80 else "oversold" if cur_v <= 20 else "mid_range"
                )
                divergence_map[f"stochRsi_k({','.join(str(int(x)) for x in p)})"] = first_series
            elif t == "mfi":
                g_bias = "bullish" if cur_v >= 55 else "bearish" if cur_v <= 45 else "neutral"
                g_state = "overbought" if cur_v >= 80 else "oversold" if cur_v <= 20 else "neutral"
                divergence_map[f"mfi({int(p[0])})"] = first_series
            elif t == "kdj":
                d_v = series_list[1][-1] if len(series_list) > 1 else None
                g_bias = (
                    "bullish"
                    if (d_v is not None and cur_v > d_v)
                    else "bearish"
                    if (d_v is not None and cur_v < d_v)
                    else "neutral"
                )
                g_state = (
                    "golden_alignment"
                    if g_bias == "bullish"
                    else "dead_alignment"
                    if g_bias == "bearish"
                    else "flat"
                )
                divergence_map[f"kdj_k({','.join(str(int(x)) for x in p)})"] = first_series
            elif t == "cci":
                g_bias = "bullish" if cur_v > 100 else "bearish" if cur_v < -100 else "neutral"
                g_state = (
                    "above_100" if cur_v > 100 else "below_minus_100" if cur_v < -100 else "normal"
                )
                divergence_map[f"cci({int(p[0])})"] = first_series
            elif t == "vr":
                g_bias = "bullish" if cur_v > 160 else "bearish" if cur_v < 70 else "neutral"
                divergence_map[f"vr({int(p[0])},{int(p[1])})"] = first_series
            elif t in {"sma", "bbi"} and latest_close is not None:
                g_bias = (
                    "bullish"
                    if latest_close > cur_v
                    else "bearish"
                    if latest_close < cur_v
                    else "neutral"
                )
                g_state = f"price_{price_vs_level(latest_close, cur_v)}"
            elif t in {"trix", "dma", "roc", "mtm", "ao", "emv", "bias"}:
                g_bias = "bullish" if cur_v > 0 else "bearish" if cur_v < 0 else "neutral"
                g_state = "above_zero" if cur_v > 0 else "below_zero" if cur_v < 0 else "at_zero"
            elif t == "wr":
                g_bias = "bullish" if cur_v > -50 else "bearish"
                g_state = (
                    "overbought" if cur_v >= -20 else "oversold" if cur_v <= -80 else "mid_range"
                )
            elif t == "volume":
                vol_ma = series_list[1][-1] if len(series_list) > 1 else None
                if vol_ma is not None and vol_ma > 0:
                    rel = cur_v / vol_ma
                    g_state = (
                        "volume_surge"
                        if rel >= 1.5
                        else "volume_dry"
                        if rel <= 0.6
                        else "normal_volume"
                    )

        summary_parts = [f"{ln.name}={ln.value}" for ln in lines[:3] if ln.value is not None]
        readings.append(
            IndicatorReading(
                type=t,
                params=list(p),
                label=label,
                group=meta.group,
                pane=meta.pane,
                available=avail,
                warmup_bars=w_bars,
                bias=g_bias,
                state=g_state,
                summary=f"{label}（{', '.join(summary_parts)}）" if avail else f"{label} 预热不足",
                bars_since_event=cross_bars,
                lines=lines,
            )
        )

    if boll_rails is not None and kc_rails is not None:
        ttm_squeeze = boll_rails[0] < kc_rails[0] and boll_rails[1] > kc_rails[1]
        for idx, item in enumerate(readings):
            if item.type in {"boll", "kc"}:
                updated_extra = dict(item.extra)
                updated_extra["ttm_squeeze"] = ttm_squeeze
                suffix = (
                    "；TTM 挤压成立（BOLL 收于 KC 内部，蓄势待突破）"
                    if ttm_squeeze
                    else "；TTM 挤压已释放"
                )
                readings[idx] = item.model_copy(
                    update={
                        "squeeze_on": ttm_squeeze or item.squeeze_on,
                        "bandwidth_state": "squeeze" if ttm_squeeze else item.bandwidth_state,
                        "summary": item.summary + suffix,
                        "extra": updated_extra,
                    }
                )

    return readings, divergence_map
