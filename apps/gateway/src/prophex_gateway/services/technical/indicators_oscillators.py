"""振荡与量能子算子（与前端画布逐根同源）。"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.services.technical.indicators import _ema, _sma


def _sma_optional(values: Sequence[float | None], period: int) -> list[float | None]:
    """对允许前导空值的序列按有效窗口求算术平均（与前端 `rollingSma` 同源）。"""
    import math

    n = max(1, period)
    out: list[float | None] = [None] * len(values)
    window: list[float] = []
    running = 0.0
    for idx, val in enumerate(values):
        if val is None or not math.isfinite(val):
            continue
        window.append(val)
        running += val
        if len(window) > n:
            running -= window.pop(0)
        if len(window) == n:
            out[idx] = running / n
    return out


def _trix(
    closes: list[float], period: int = 12, signal: int = 9
) -> tuple[list[float | None], list[float | None]]:
    n = max(1, period)
    ema1 = _ema(closes, n)
    s1 = next((i for i, v in enumerate(ema1) if v is not None), None)
    ema2: list[float | None] = [None] * len(closes)
    if s1 is not None:
        ema2[s1:] = _ema([float(v) for v in ema1[s1:] if v is not None], n)
    s2 = next((i for i, v in enumerate(ema2) if v is not None), None)
    ema3: list[float | None] = [None] * len(closes)
    if s2 is not None:
        ema3[s2:] = _ema([float(v) for v in ema2[s2:] if v is not None], n)
    trix_vals: list[float | None] = [None] * len(closes)
    s3 = next((i for i, v in enumerate(ema3) if v is not None), None)
    if s3 is not None:
        trix_vals[s3] = 0.0
        for idx in range(s3 + 1, len(closes)):
            cur, prev = ema3[idx], ema3[idx - 1]
            if cur is not None and prev is not None and prev != 0:
                trix_vals[idx] = (cur - prev) / prev * 100.0
    ma_trix = _sma_optional(trix_vals, max(1, signal))
    return trix_vals, ma_trix


def _dma(
    closes: list[float], fast: int = 10, slow: int = 50, signal: int = 10
) -> tuple[list[float | None], list[float | None]]:
    ma_fast = _sma(closes, max(1, fast))
    ma_slow = _sma(closes, max(1, slow))
    dif = [None if f is None or s is None else f - s for f, s in zip(ma_fast, ma_slow, strict=True)]
    ama = _sma_optional(dif, max(1, signal))
    return dif, ama


def _wr_single(
    highs: Sequence[float], lows: Sequence[float], closes: Sequence[float], period: int
) -> list[float | None]:
    n = max(1, period)
    out: list[float | None] = []
    for idx in range(len(closes)):
        if idx + 1 < n:
            out.append(None)
            continue
        hh = max(highs[idx + 1 - n : idx + 1])
        ll = min(lows[idx + 1 - n : idx + 1])
        out.append(0.0 if hh == ll else (closes[idx] - hh) / (hh - ll) * 100.0)
    return out


def _bias_single(closes: list[float], period: int) -> list[float | None]:
    ma = _sma(closes, max(1, period))
    return [
        None if m is None or m == 0 else (c - m) / m * 100.0
        for c, m in zip(closes, ma, strict=True)
    ]


def _roc(
    closes: Sequence[float], period: int = 12, signal: int = 6
) -> tuple[list[float | None], list[float | None]]:
    n = max(1, period)
    roc_vals: list[float | None] = [None] * len(closes)
    for idx in range(n - 1, len(closes)):
        ago = closes[idx - n] if idx >= n else closes[idx - (n - 1)]
        roc_vals[idx] = 0.0 if ago == 0 else (closes[idx] - ago) / ago * 100.0
    return roc_vals, _sma_optional(roc_vals, max(1, signal))


def _mtm(
    closes: Sequence[float], period: int = 12, signal: int = 6
) -> tuple[list[float | None], list[float | None]]:
    n = max(1, period)
    mtm_vals: list[float | None] = [None] * len(closes)
    for idx in range(n, len(closes)):
        mtm_vals[idx] = closes[idx] - closes[idx - n]
    return mtm_vals, _sma_optional(mtm_vals, max(1, signal))


def _psy(
    closes: Sequence[float], period: int = 12, signal: int = 6
) -> tuple[list[float | None], list[float | None]]:
    n = max(1, period)
    up_flags = [0]
    for idx in range(1, len(closes)):
        up_flags.append(1 if closes[idx] > closes[idx - 1] else 0)
    psy_vals: list[float | None] = [None] * len(closes)
    for idx in range(n - 1, len(closes)):
        psy_vals[idx] = sum(up_flags[idx + 1 - n : idx + 1]) / n * 100.0
    return psy_vals, _sma_optional(psy_vals, max(1, signal))


def _cr(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    period: int = 26,
    ma_periods: Sequence[int] = (10, 20, 40, 60),
) -> tuple[list[float | None], list[list[float | None]]]:
    n = max(1, period)
    length = len(closes)
    cr_series: list[float | None] = [None] * length
    up_win: list[float] = []
    dn_win: list[float] = []
    sum_up = 0.0
    sum_dn = 0.0
    for idx in range(1, length):
        mid = (highs[idx - 1] + lows[idx - 1] + opens[idx - 1] + closes[idx - 1]) / 4.0
        up = max(0.0, highs[idx] - mid)
        dn = max(0.0, mid - lows[idx])
        up_win.append(up)
        dn_win.append(dn)
        sum_up += up
        sum_dn += dn
        if len(up_win) > n:
            sum_up -= up_win.pop(0)
            sum_dn -= dn_win.pop(0)
        if len(up_win) == n:
            cr_series[idx] = 100.0 if sum_dn == 0 else (sum_up / sum_dn) * 100.0
    shifted: list[list[float | None]] = []
    for ma_p in ma_periods:
        raw_ma = _sma_optional(cr_series, max(1, ma_p))
        shift = int(max(1, ma_p) / 2.5 + 1)
        shifted.append([raw_ma[idx - shift] if idx >= shift else None for idx in range(length)])
    return cr_series, shifted


def _brar(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    period: int = 26,
) -> tuple[list[float | None], list[float | None]]:
    """标准情绪指标 `BRAR`：修复上游跳空阴线未截断负值的缺陷，前后端共用 `max(0, ...)`。"""
    n = max(1, period)
    length = len(closes)
    ar_vals: list[float | None] = [None] * length
    br_vals: list[float | None] = [None] * length
    ho_list: list[float] = []
    ol_list: list[float] = []
    hcy_list: list[float] = []
    cyl_list: list[float] = []
    for idx in range(length):
        prev_c = closes[idx - 1] if idx > 0 else closes[idx]
        ho_list.append(max(0.0, highs[idx] - opens[idx]))
        ol_list.append(max(0.0, opens[idx] - lows[idx]))
        hcy_list.append(max(0.0, highs[idx] - prev_c))
        cyl_list.append(max(0.0, prev_c - lows[idx]))
        if idx + 1 >= n:
            s_ho = sum(ho_list[idx + 1 - n : idx + 1])
            s_ol = sum(ol_list[idx + 1 - n : idx + 1])
            s_hcy = sum(hcy_list[idx + 1 - n : idx + 1])
            s_cyl = sum(cyl_list[idx + 1 - n : idx + 1])
            ar_vals[idx] = 0.0 if s_ol == 0 else s_ho / s_ol * 100.0
            br_vals[idx] = 0.0 if s_cyl == 0 else s_hcy / s_cyl * 100.0
    return br_vals, ar_vals


def _emv(
    highs: Sequence[float],
    lows: Sequence[float],
    volumes: Sequence[float],
    period: int = 14,
    signal: int = 9,
) -> tuple[list[float | None], list[float | None]]:
    n = max(1, period)
    avg_vol = _sma(list(volumes), n)
    raw: list[float | None] = [None] * len(highs)
    for idx in range(1, len(highs)):
        rng = highs[idx] - lows[idx]
        cur_vol = volumes[idx]
        base_vol = avg_vol[idx] if avg_vol[idx] is not None else cur_vol
        prev_mid = (highs[idx - 1] + lows[idx - 1]) / 2.0
        if rng > 0 and cur_vol > 0 and base_vol is not None and base_vol > 0 and prev_mid > 0:
            dist_pct = (((highs[idx] + lows[idx]) / 2.0 - prev_mid) / prev_mid) * 100.0
            rel_vol = cur_vol / base_vol
            rng_pct = (rng / prev_mid) * 100.0
            raw[idx] = (dist_pct * rng_pct) / rel_vol
        else:
            raw[idx] = 0.0
    emv_series = _sma_optional(raw, n)
    ma_emv = _sma_optional(emv_series, max(1, signal))
    return emv_series, ma_emv


def _ao(
    highs: Sequence[float], lows: Sequence[float], fast: int = 5, slow: int = 34
) -> list[float | None]:
    mids = [(h + l_) / 2.0 for h, l_ in zip(highs, lows, strict=True)]
    s_fast = _sma(mids, max(1, fast))
    s_slow = _sma(mids, max(1, slow))
    return [None if f is None or s is None else f - s for f, s in zip(s_fast, s_slow, strict=True)]


def _vr(
    closes: Sequence[float], volumes: Sequence[float], period: int = 26, signal: int = 6
) -> tuple[list[float | None], list[float | None]]:
    n = max(1, period)
    length = len(closes)
    up_v: list[float] = []
    dn_v: list[float] = []
    fl_v: list[float] = []
    vr_vals: list[float | None] = [None] * length
    for idx in range(length):
        prev_c = closes[idx - 1] if idx > 0 else closes[idx]
        vol = volumes[idx]
        if closes[idx] > prev_c:
            up_v.append(vol)
            dn_v.append(0.0)
            fl_v.append(0.0)
        elif closes[idx] < prev_c:
            up_v.append(0.0)
            dn_v.append(vol)
            fl_v.append(0.0)
        else:
            up_v.append(0.0)
            dn_v.append(0.0)
            fl_v.append(vol)
        if idx + 1 >= n:
            uvs = sum(up_v[idx + 1 - n : idx + 1])
            dvs = sum(dn_v[idx + 1 - n : idx + 1])
            half_pvs = sum(fl_v[idx + 1 - n : idx + 1]) / 2.0
            denom = dvs + half_pvs
            vr_vals[idx] = 0.0 if denom == 0 else (uvs + half_pvs) / denom * 100.0
    return vr_vals, _sma_optional(vr_vals, max(1, signal))
