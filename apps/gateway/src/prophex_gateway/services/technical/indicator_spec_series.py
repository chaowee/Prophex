"""扩展指标算子与统一 35 项规格序列分派器。

与前端画布自研/内置指标保持逐根同源口径，供技术语义引擎与核对端点共同调用。
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence

from prophex_gateway.models.technical import IndicatorSpec
from prophex_gateway.services.technical.indicators import (
    _atr,
    _cci,
    _dmi,
    _ema,
    _kdj,
    _macd,
    _obv,
    _rolling_extrema,
    _rolling_std,
    _rsi,
    _sma,
)
from prophex_gateway.services.technical.indicators_oscillators import (
    _ao,
    _bias_single,
    _brar,
    _cr,
    _dma,
    _emv,
    _mtm,
    _psy,
    _roc,
    _sma_optional,
    _trix,
    _vr,
    _wr_single,
)


def _sma_cn(values: Sequence[float], period: int, weight: int) -> list[float | None]:
    """中国式加权移动平均 `SMA(X, N, M)`：权重 `M/N`（前 `N-1` 根均值播种，其后 `(M*X + (N-M)*Y)/N`）。"""
    n = max(1, period)
    m = max(1, min(weight, n))
    if len(values) < n:
        return [None] * len(values)
    out: list[float | None] = [None] * (n - 1)
    prev = sum(values[:n]) / n
    out.append(prev)
    for raw in values[n:]:
        prev = (m * raw + (n - m) * prev) / n
        out.append(prev)
    return out


def _vwap(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    volumes: Sequence[float],
    period: int = 20,
    mult: float = 2.0,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """滚动成交量加权平均价及标准差上下轨 `(vwap, upper, lower)`。"""
    n = max(1, period)
    length = len(closes)
    if length < n:
        empty: list[float | None] = [None] * length
        return empty, list(empty), list(empty)
    tps = [(h + l_ + c) / 3.0 for h, l_, c in zip(highs, lows, closes, strict=True)]
    mid: list[float | None] = [None] * (n - 1)
    upper: list[float | None] = [None] * (n - 1)
    lower: list[float | None] = [None] * (n - 1)
    anchor = tps[0]
    sum_v = 0.0
    sum_vu = 0.0
    sum_vu2 = 0.0
    sum_u = 0.0
    sum_u2 = 0.0
    vol_nz = 0
    for idx in range(length):
        v_new = volumes[idx]
        if v_new > 0.0:
            vol_nz += 1
        v_old = 0.0
        if idx >= n:
            v_old = volumes[idx - n]
            if v_old > 0.0:
                vol_nz -= 1
        need_reanchor = idx >= n and (idx & 255) == 0
        if not need_reanchor:
            u_new = tps[idx] - anchor
            sum_v += v_new
            sum_vu += v_new * u_new
            sum_vu2 += v_new * u_new * u_new
            sum_u += u_new
            sum_u2 += u_new * u_new
            if idx >= n:
                u_old = tps[idx - n] - anchor
                sum_v -= v_old
                sum_vu -= v_old * u_old
                sum_vu2 -= v_old * u_old * u_old
                sum_u -= u_old
                sum_u2 -= u_old * u_old
                if vol_nz == 0:
                    sum_v = sum_vu = sum_vu2 = 0.0
                elif sum_v <= 0.0 or v_old > sum_v:
                    need_reanchor = True
                if not need_reanchor and (sum_u2 < 0.0 or u_old * u_old > sum_u2):
                    need_reanchor = True
        if need_reanchor:
            anchor = tps[idx]
            sum_v = sum_vu = sum_vu2 = sum_u = sum_u2 = 0.0
            for j in range(idx + 1 - n, idx + 1):
                u = tps[j] - anchor
                v = volumes[j]
                sum_v += v
                sum_vu += v * u
                sum_vu2 += v * u * u
                sum_u += u
                sum_u2 += u * u
        if idx + 1 < n:
            continue
        if vol_nz > 0 and sum_v > 0.0:
            mean_u = sum_vu / sum_v
            var = sum_vu2 / sum_v - mean_u * mean_u
        else:
            mean_u = sum_u / n
            var = sum_u2 / n - mean_u * mean_u
        mean = anchor + mean_u
        std = math.sqrt(var) if var > 0.0 else 0.0
        mid.append(mean)
        upper.append(mean + mult * std)
        lower.append(mean - mult * std)
    return mid, upper, lower


def _kc(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    period: int = 20,
    mult: float = 1.5,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """肯特纳通道 `(mid, upper, lower)`：`EMA(period) ± mult × WilderATR(period)`。"""
    mid = _ema(closes, period)
    atr = _atr(highs, lows, closes, period)
    upper = [
        None if m is None or a is None else m + mult * a for m, a in zip(mid, atr, strict=True)
    ]
    lower = [
        None if m is None or a is None else m - mult * a for m, a in zip(mid, atr, strict=True)
    ]
    return mid, upper, lower


def _dc(
    highs: Sequence[float],
    lows: Sequence[float],
    period: int = 20,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """唐奇安通道 `(mid, upper, lower)`。"""
    upper, lower = _rolling_extrema(highs, lows, max(1, period))
    mid = [
        None if hh is None or ll is None else (hh + ll) / 2.0
        for hh, ll in zip(upper, lower, strict=True)
    ]
    return mid, upper, lower


def _stoch_rsi(
    closes: list[float],
    rsi_period: int = 14,
    stoch_period: int = 14,
    k_smooth: int = 3,
    d_smooth: int = 3,
) -> tuple[list[float | None], list[float | None]]:
    """随机相对强弱 `(k, d)`。"""
    rsi_vals = _rsi(closes, rsi_period)
    stoch: list[float | None] = [None] * len(closes)
    n = max(1, stoch_period)
    max_q: deque[int] = deque()
    min_q: deque[int] = deque()
    valid_run = 0
    for idx, cur_r in enumerate(rsi_vals):
        if cur_r is None:
            valid_run = 0
            max_q.clear()
            min_q.clear()
            continue
        valid_run += 1
        while max_q and (rsi_vals[max_q[-1]] or 0.0) <= cur_r:
            max_q.pop()
        max_q.append(idx)
        while min_q and (rsi_vals[min_q[-1]] or 0.0) >= cur_r:
            min_q.pop()
        min_q.append(idx)
        expired = idx - n
        if max_q[0] <= expired:
            max_q.popleft()
        if min_q[0] <= expired:
            min_q.popleft()
        if valid_run >= n:
            high_r = rsi_vals[max_q[0]]
            low_r = rsi_vals[min_q[0]]
            if high_r is not None and low_r is not None:
                stoch[idx] = 0.0 if high_r == low_r else (cur_r - low_r) / (high_r - low_r) * 100.0
    k_vals = _sma_optional(stoch, max(1, k_smooth))
    d_vals = _sma_optional(k_vals, max(1, d_smooth))
    return k_vals, d_vals


def _mfi(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    volumes: Sequence[float],
    period: int = 14,
) -> list[float | None]:
    """资金流量指标 `MFI(period)`。"""
    n = max(1, period)
    length = len(closes)
    if length <= n:
        return [None] * length
    tps = [(h + l_ + c) / 3.0 for h, l_, c in zip(highs, lows, closes, strict=True)]
    pos_flow = [0.0] * length
    neg_flow = [0.0] * length
    for idx in range(1, length):
        mf = tps[idx] * volumes[idx]
        if tps[idx] > tps[idx - 1]:
            pos_flow[idx] = mf
        elif tps[idx] < tps[idx - 1]:
            neg_flow[idx] = mf
    out: list[float | None] = [None] * length
    p_sum = sum(pos_flow[1 : n + 1])
    n_sum = sum(neg_flow[1 : n + 1])
    pos_nz = sum(1 for val in pos_flow[1 : n + 1] if val > 0.0)
    neg_nz = sum(1 for val in neg_flow[1 : n + 1] if val > 0.0)
    out[n] = (
        (100.0 if pos_nz > 0 and p_sum > 0.0 else 50.0)
        if neg_nz == 0 or n_sum <= 0.0
        else 100.0 - 100.0 / (1.0 + p_sum / n_sum)
    )
    for idx in range(n + 1, length):
        p_in = pos_flow[idx]
        p_out = pos_flow[idx - n]
        n_in = neg_flow[idx]
        n_out = neg_flow[idx - n]
        if p_in > 0.0:
            pos_nz += 1
        if p_out > 0.0:
            pos_nz -= 1
        if n_in > 0.0:
            neg_nz += 1
        if n_out > 0.0:
            neg_nz -= 1
        p_sum += p_in - p_out
        n_sum += n_in - n_out
        if pos_nz == 0:
            p_sum = 0.0
        elif p_sum <= 0.0 or p_out > p_sum or (idx & 255) == 0:
            p_sum = sum(pos_flow[idx + 1 - n : idx + 1])
        if neg_nz == 0:
            n_sum = 0.0
        elif n_sum <= 0.0 or n_out > n_sum or (idx & 255) == 0:
            n_sum = sum(neg_flow[idx + 1 - n : idx + 1])
        if neg_nz == 0 or n_sum <= 0.0:
            out[idx] = 100.0 if pos_nz > 0 and p_sum > 0.0 else 50.0
        else:
            out[idx] = 100.0 - 100.0 / (1.0 + p_sum / n_sum)
    return out


def _cvd(
    volumes: Sequence[float],
    taker_buy_volumes: Sequence[float | None],
    ma_period: int | None = 20,
) -> tuple[list[float | None], list[float | None], list[float | None], list[float | None]]:
    """真实主动买卖量差 `(delta, cvd, ma_cvd, window_delta_ratio)`。

    仅使用真实 `taker_buy_base_volume`（`delta = 2 * taker_buy - volume`）；缺失时如实返回空值，
    绝不以收盘涨跌近似伪造主动成交方向。
    """
    length = len(volumes)
    if length == 0 or len(taker_buy_volumes) != length:
        empty: list[float | None] = [None] * length
        return empty, list(empty), list(empty), list(empty)
    delta: list[float | None] = [None] * length
    cvd_vals: list[float | None] = [None] * length
    cumulative = 0.0
    started = False
    for idx in range(length):
        tb = taker_buy_volumes[idx]
        vol = volumes[idx]
        if tb is None or not math.isfinite(tb) or not math.isfinite(vol):
            continue
        d = 2.0 * tb - vol
        delta[idx] = d
        if not started:
            started = True
            cumulative = d
        else:
            cumulative += d
        cvd_vals[idx] = cumulative
    empty_ma: list[float | None] = [None] * length
    ma_cvd = (
        _sma_optional(cvd_vals, max(1, ma_period))
        if ma_period is not None and ma_period >= 1
        else empty_ma
    )
    ratio_window = max(1, ma_period if ma_period is not None and ma_period >= 1 else 20)
    delta_ratio: list[float | None] = [None] * length
    valid_run = 0
    sum_delta = 0.0
    sum_vol = 0.0
    vol_nz = 0
    for idx in range(length):
        cur_d = delta[idx]
        if cur_d is None:
            valid_run = 0
            sum_delta = 0.0
            sum_vol = 0.0
            vol_nz = 0
            continue
        valid_run += 1
        cur_vol = volumes[idx]
        if cur_vol > 0.0:
            vol_nz += 1
        sum_delta += cur_d
        sum_vol += cur_vol
        if valid_run > ratio_window:
            old_idx = idx - ratio_window
            old_d = delta[old_idx]
            old_vol = volumes[old_idx]
            if old_vol > 0.0:
                vol_nz -= 1
            if old_d is not None:
                sum_delta -= old_d
            sum_vol -= old_vol
            if vol_nz == 0:
                sum_vol = 0.0
                sum_delta = 0.0
            elif (
                sum_vol <= 0.0
                or old_vol > sum_vol
                or (old_d is not None and abs(old_d) > abs(sum_delta))
                or (idx & 255) == 0
            ):
                start = idx + 1 - ratio_window
                sum_vol = sum(volumes[start : idx + 1])
                sum_delta = sum(d for d in delta[start : idx + 1] if d is not None)
        if valid_run >= ratio_window and vol_nz > 0 and sum_vol > 0.0:
            delta_ratio[idx] = sum_delta / sum_vol
    return delta, cvd_vals, ma_cvd, delta_ratio


def _super_trend(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    period: int = 10,
    mult: float = 3.0,
) -> tuple[list[float | None], list[int | None]]:
    """SuperTrend `(line, direction)`，与前端 `calcSuperTrend` 逐根同源（`direction`: `1` 多 / `-1` 空）。"""
    n = max(1, period)
    m = max(0.1, mult)
    length = len(closes)
    line: list[float | None] = [None] * length
    dirs: list[int | None] = [None] * length
    tr_samples: list[float] = []
    prev_close = math.nan
    prev_atr = math.nan
    prev_upper = math.nan
    prev_lower = math.nan
    trend = 1
    for idx in range(length):
        h, l_, c = highs[idx], lows[idx], closes[idx]
        if idx > 0:
            tr = max(h - l_, abs(h - prev_close), abs(l_ - prev_close))
            if idx < n:
                tr_samples.append(tr)
            elif idx == n:
                tr_samples.append(tr)
                prev_atr = sum(tr_samples) / len(tr_samples)
            else:
                prev_atr = (prev_atr * (n - 1) + tr) / n
        prior_close = prev_close
        prev_close = c
        if idx < n or not math.isfinite(prev_atr):
            continue
        mid = (h + l_) / 2.0
        basic_upper = mid + m * prev_atr
        basic_lower = mid - m * prev_atr
        final_upper = (
            basic_upper
            if (
                not math.isfinite(prev_upper)
                or prior_close > prev_upper
                or basic_upper < prev_upper
            )
            else prev_upper
        )
        final_lower = (
            basic_lower
            if (
                not math.isfinite(prev_lower)
                or prior_close < prev_lower
                or basic_lower > prev_lower
            )
            else prev_lower
        )
        if not math.isfinite(prev_upper):
            trend = 1 if c > final_lower else -1
        elif trend == 1 and c < final_lower:
            trend = -1
        elif trend == -1 and c > final_upper:
            trend = 1
        line[idx] = final_lower if trend == 1 else final_upper
        dirs[idx] = trend
        prev_upper = final_upper
        prev_lower = final_lower
    return line, dirs


def _sar(
    highs: Sequence[float],
    lows: Sequence[float],
    start_pct: float = 2.0,
    step_pct: float = 2.0,
    max_pct: float = 20.0,
) -> tuple[list[float | None], list[int | None]]:
    """抛物线转向 `SAR` `(sar, bull)`，与前端 `calcSar` 逐根同源。"""
    length = len(highs)
    if length < 2:
        return [None] * length, [None] * length
    start_af = max(0.001, start_pct / 100.0)
    step_af = max(0.001, step_pct / 100.0)
    max_af = max(start_af, max_pct / 100.0)
    sar_out: list[float | None] = [None]
    bull_out: list[int | None] = [None]
    is_bull = (highs[1] + lows[1]) >= (highs[0] + lows[0])
    sar_val = min(lows[0], lows[1]) if is_bull else max(highs[0], highs[1])
    ep = max(highs[0], highs[1]) if is_bull else min(lows[0], lows[1])
    af = start_af
    sar_out.append(sar_val)
    bull_out.append(1 if is_bull else -1)
    for idx in range(2, length):
        h, l_ = highs[idx], lows[idx]
        next_sar = sar_val + af * (ep - sar_val)
        if is_bull:
            next_sar = min(next_sar, lows[idx - 1], lows[idx - 2])
            if l_ < next_sar:
                is_bull = False
                next_sar = max(ep, h)
                ep = l_
                af = start_af
            elif h > ep:
                ep = h
                af = min(max_af, af + step_af)
        else:
            next_sar = max(next_sar, highs[idx - 1], highs[idx - 2])
            if h > next_sar:
                is_bull = True
                next_sar = min(ep, l_)
                ep = h
                af = start_af
            elif l_ < ep:
                ep = l_
                af = min(max_af, af + step_af)
        sar_val = next_sar
        sar_out.append(sar_val)
        bull_out.append(1 if is_bull else -1)
    return sar_out, bull_out


def _midpoint(highs: Sequence[float], lows: Sequence[float], period: int) -> list[float | None]:
    n = max(1, period)
    out: list[float | None] = []
    for idx in range(len(highs)):
        if idx + 1 < n:
            out.append(None)
            continue
        out.append((max(highs[idx + 1 - n : idx + 1]) + min(lows[idx + 1 - n : idx + 1])) / 2.0)
    return out


def _ichimoku(
    highs: Sequence[float],
    lows: Sequence[float],
    tenkan_period: int = 9,
    kijun_period: int = 26,
    senkou_b_period: int = 52,
) -> tuple[
    list[float | None],
    list[float | None],
    list[float | None],
    list[float | None],
    list[float | None],
    list[float | None],
]:
    """一目均衡表：`(tenkan, kijun, senkou_a, senkou_b, raw_future_senkou_a, raw_future_senkou_b)`。"""
    tenkan = _midpoint(highs, lows, tenkan_period)
    kijun = _midpoint(highs, lows, kijun_period)
    raw_a = [
        None if t is None or k is None else (t + k) / 2.0
        for t, k in zip(tenkan, kijun, strict=True)
    ]
    raw_b = _midpoint(highs, lows, senkou_b_period)
    disp = max(1, kijun_period)
    pad: list[float | None] = [None] * disp
    empty_span: list[float | None] = [None] * len(raw_a)
    senkou_a = pad + raw_a[:-disp] if len(raw_a) > disp else list(empty_span)
    senkou_b = pad + raw_b[:-disp] if len(raw_b) > disp else list(empty_span)
    return tenkan, kijun, senkou_a, senkou_b, raw_a, raw_b


def _bbi(closes: list[float], p1: int, p2: int, p3: int, p4: int) -> list[float | None]:
    mas = [_sma(closes, p1), _sma(closes, p2), _sma(closes, p3), _sma(closes, p4)]
    out: list[float | None] = []
    for idx in range(len(closes)):
        vals = [ma[idx] for ma in mas]
        out.append(
            None
            if any(v is None for v in vals)
            else sum(float(v) for v in vals if v is not None) / 4.0
        )
    return out


def _pvt(closes: Sequence[float], volumes: Sequence[float]) -> list[float | None]:
    if not closes:
        return []
    out: list[float | None] = [0.0]
    cum = 0.0
    for idx in range(1, len(closes)):
        prev_c = closes[idx - 1]
        if prev_c > 0 and math.isfinite(prev_c):
            cum += volumes[idx] * ((closes[idx] - prev_c) / prev_c)
        out.append(cum)
    return out


def _oscillator_spec_series(
    spec: IndicatorSpec,
    *,
    opens: list[float],
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
) -> dict[str, tuple[list[float | None], int]] | None:
    p = spec.params
    t = spec.type
    if t == "dmi":
        n, m = int(p[0]), int(p[1])
        pdi, mdi, adx, adxr = _dmi(highs, lows, closes, n, m)
        return {
            "plus_di": (pdi, n),
            "minus_di": (mdi, n),
            "adx": (adx, n),
            "adxr": (adxr, n + m),
        }
    if t == "trix":
        n, m = int(p[0]), int(p[1])
        tr, ma_tr = _trix(closes, n, m)
        return {"trix": (tr, n * 3 - 2), "ma_trix": (ma_tr, n * 3 + m - 3)}
    if t == "dma":
        f, s, m = int(p[0]), int(p[1]), int(p[2])
        dif, ama = _dma(closes, f, s, m)
        base = max(f, s)
        return {"dma": (dif, base), "ama": (ama, base + m - 1)}
    if t == "macd":
        f, s, sig = int(p[0]), int(p[1]), int(p[2])
        line, dea, hist = _macd(closes, f, s, sig)
        base = max(f, s)
        return {
            "macd_line": (line, base),
            "macd_signal": (dea, base + sig - 1),
            "macd_histogram": (hist, base + sig - 1),
        }
    if t == "rsi":
        if len(p) == 1 and int(p[0]) == 14:
            return {"rsi": (_rsi(closes, 14), 15)}
        return {f"rsi{int(v)}": (_rsi(closes, int(v)), int(v) + 1) for v in p}
    if t == "stochRsi":
        rp, sp, ks, ds = int(p[0]), int(p[1]), int(p[2]), int(p[3])
        k, d = _stoch_rsi(closes, rp, sp, ks, ds)
        wb = rp + sp + ks - 1
        return {"stoch_rsi_k": (k, wb), "stoch_rsi_d": (d, wb + ds - 1)}
    if t == "mfi":
        n = int(p[0])
        return {"mfi": (_mfi(highs, lows, closes, volumes, n), n + 1)}
    if t == "kdj":
        n, m1, m2 = int(p[0]), int(p[1]), int(p[2])
        k, d, j = _kdj(highs, lows, closes, n, m1, m2)
        wk = n + m1 - 1
        wd = wk + m2 - 1
        return {"kdj_k": (k, wk), "kdj_d": (d, wd), "kdj_j": (j, wd)}
    if t == "cci":
        n = int(p[0])
        return {"cci": (_cci(highs, lows, closes, n), n)}
    if t == "wr":
        return {f"wr{int(v)}": (_wr_single(highs, lows, closes, int(v)), int(v)) for v in p}
    if t == "bias":
        return {f"bias{int(v)}": (_bias_single(closes, int(v)), int(v)) for v in p}
    if t == "roc":
        n, m = int(p[0]), int(p[1])
        r, mr = _roc(closes, n, m)
        return {"roc": (r, n + 1), "ma_roc": (mr, n + m)}
    if t == "mtm":
        n, m = int(p[0]), int(p[1])
        mv, mmv = _mtm(closes, n, m)
        return {"mtm": (mv, n + 1), "ma_mtm": (mmv, n + m)}
    if t == "psy":
        n, m = int(p[0]), int(p[1])
        pv, mpv = _psy(closes, n, m)
        return {"psy": (pv, n), "ma_psy": (mpv, n + m - 1)}
    if t == "cr":
        n = int(p[0])
        ma_ps = [int(v) for v in p[1:]]
        cr_v, mas = _cr(opens, highs, lows, closes, n, ma_ps)
        out: dict[str, tuple[list[float | None], int]] = {"cr": (cr_v, n + 1)}
        for idx, (ma_p, series) in enumerate(zip(ma_ps, mas, strict=True), start=1):
            out[f"cr_ma{idx}"] = (series, n + ma_p + int(ma_p / 2.5 + 1))
        return out
    if t == "brar":
        n = int(p[0])
        br, ar = _brar(opens, highs, lows, closes, n)
        return {"br": (br, n), "ar": (ar, n)}
    if t == "emv":
        n, m = int(p[0]), int(p[1])
        ev, mev = _emv(highs, lows, volumes, n, m)
        return {"emv": (ev, n + 1), "ma_emv": (mev, n + m)}
    if t == "ao":
        f, s = int(p[0]), int(p[1])
        return {"ao": (_ao(highs, lows, f, s), max(f, s))}
    return None


def compute_spec_series(
    spec: IndicatorSpec,
    *,
    opens: list[float],
    highs: list[float],
    lows: list[float],
    closes: list[float],
    volumes: list[float],
    taker_buy_volumes: Sequence[float | None] = (),
) -> dict[str, tuple[list[float | None], int]]:
    """按单个 `IndicatorSpec` 计算全部输出子序列及其最小预热根数 `(series, warmup_bars)`。"""
    p = spec.params
    t = spec.type
    if t == "ma":
        return {f"ma{int(v)}": (_sma(closes, int(v)), int(v)) for v in p}
    if t == "ema":
        return {f"ema{int(v)}": (_ema(closes, int(v)), int(v)) for v in p}
    if t == "sma":
        n, m = int(p[0]), int(p[1])
        return {f"sma({n},{m})": (_sma_cn(closes, n, m), n)}
    if t == "vwap":
        n, mult = int(p[0]), float(p[1])
        mid, up, dn = _vwap(highs, lows, closes, volumes, n, mult)
        return {"vwap_mid": (mid, n), "vwap_upper": (up, n), "vwap_lower": (dn, n)}
    if t == "boll":
        n, mult = int(p[0]), float(p[1])
        mid = _sma(closes, n)
        std = _rolling_std(closes, n, ddof=0)
        up = [
            None if m is None or s is None else m + mult * s for m, s in zip(mid, std, strict=True)
        ]
        dn = [
            None if m is None or s is None else m - mult * s for m, s in zip(mid, std, strict=True)
        ]
        return {"bb_mid": (mid, n), "bb_upper": (up, n), "bb_lower": (dn, n)}
    if t == "kc":
        n, mult = int(p[0]), float(p[1])
        mid, up, dn = _kc(highs, lows, closes, n, mult)
        return {"kc_mid": (mid, n), "kc_upper": (up, n), "kc_lower": (dn, n)}
    if t == "dc":
        n = int(p[0])
        mid, up, dn = _dc(highs, lows, n)
        return {"dc_mid": (mid, n), "dc_upper": (up, n), "dc_lower": (dn, n)}
    if t == "ichimoku":
        p0, p1, p2 = int(p[0]), int(p[1]), int(p[2])
        tenkan, kijun, sa, sb, _, _ = _ichimoku(highs, lows, p0, p1, p2)
        return {
            "ichimoku_tenkan": (tenkan, p0),
            "ichimoku_kijun": (kijun, p1),
            "ichimoku_senkou_a": (sa, max(p0, p1) + p1),
            "ichimoku_senkou_b": (sb, p2 + p1),
        }
    if t == "sar":
        sar_line, _ = _sar(highs, lows, float(p[0]), float(p[1]), float(p[2]))
        return {"sar": (sar_line, 2)}
    if t == "bbi":
        p0, p1, p2, p3 = int(p[0]), int(p[1]), int(p[2]), int(p[3])
        return {"bbi": (_bbi(closes, p0, p1, p2, p3), max(p0, p1, p2, p3))}
    if t == "superTrend":
        n, mult = int(p[0]), float(p[1])
        st_line, _ = _super_trend(highs, lows, closes, n, mult)
        return {"supertrend": (st_line, n + 1)}
    if t == "atr":
        n = int(p[0])
        return {"atr": (_atr(highs, lows, closes, n), n)}
    if t == "volume":
        vol_series: list[float | None] = [float(v) for v in volumes]
        out_vol: dict[str, tuple[list[float | None], int]] = {"volume": (vol_series, 1)}
        for v in p:
            out_vol[f"vol_ma{int(v)}"] = (_sma(volumes, int(v)), int(v))
        return out_vol
    if t == "cvd":
        has_ma = bool(p)
        ma_period_val = int(p[0]) if has_ma else None
        d, cvd_s, ma_c, _ = _cvd(volumes, taker_buy_volumes, ma_period_val)
        res: dict[str, tuple[list[float | None], int]] = {"cvd_delta": (d, 1), "cvd": (cvd_s, 1)}
        if ma_period_val is not None:
            res[f"ma_cvd{ma_period_val}"] = (ma_c, ma_period_val)
        return res
    if t == "obv":
        obv_s: list[float | None] = [float(v) for v in _obv(closes, volumes)]
        res_obv: dict[str, tuple[list[float | None], int]] = {"obv": (obv_s, 1)}
        if p:
            mp = int(p[0])
            res_obv[f"ma_obv{mp}"] = (_sma_optional(obv_s, mp), mp)
        return res_obv
    if t == "vr":
        n, m = int(p[0]), int(p[1])
        vv, mvv = _vr(closes, volumes, n, m)
        return {"vr": (vv, n), "ma_vr": (mvv, n + m - 1)}
    if t == "pvt":
        return {"pvt": (_pvt(closes, volumes), 1)}
    oscillator = _oscillator_spec_series(
        spec, opens=opens, highs=highs, lows=lows, closes=closes, volumes=volumes
    )
    if oscillator is not None:
        return oscillator
    raise ValueError(f"Unsupported indicator type: {t}")
