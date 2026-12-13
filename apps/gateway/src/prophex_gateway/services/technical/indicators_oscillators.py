"""振荡与量能子算子（与前端画布逐根同源）。"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Sequence

from prophex_gateway.services.technical.indicators import _ema, _rolling_extrema, _sma


def _sma_optional(values: Sequence[float | None], period: int) -> list[float | None]:
    """对允许前导空值的序列按有效窗口求算术平均（与前端 `rollingSma` 同源）。"""
    n = max(1, period)
    out: list[float | None] = [None] * len(values)
    window: deque[float] = deque()
    running = 0.0
    for idx, val in enumerate(values):
        if val is None or not math.isfinite(val):
            continue
        window.append(val)
        running += val
        if len(window) > n:
            old = window.popleft()
            running -= old
            if (idx & 255) == 0 or abs(old) > abs(running):
                running = sum(window)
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
    highs_n, lows_n = _rolling_extrema(highs, lows, max(1, period))
    return [
        None if hh is None or ll is None else (0.0 if hh == ll else (c - hh) / (hh - ll) * 100.0)
        for hh, ll, c in zip(highs_n, lows_n, closes, strict=True)
    ]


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
    length = len(closes)
    up_flags = [0] + [1 if closes[idx] > closes[idx - 1] else 0 for idx in range(1, length)]
    psy_vals: list[float | None] = [None] * length
    if length >= n:
        running = sum(up_flags[:n])
        psy_vals[n - 1] = running / n * 100.0
        for idx in range(n, length):
            running += up_flags[idx] - up_flags[idx - n]
            psy_vals[idx] = running / n * 100.0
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
    up_win: deque[float] = deque()
    dn_win: deque[float] = deque()
    sum_up = 0.0
    sum_dn = 0.0
    up_nz = dn_nz = 0
    for idx in range(1, length):
        mid = (highs[idx - 1] + lows[idx - 1] + opens[idx - 1] + closes[idx - 1]) / 4.0
        up = max(0.0, highs[idx] - mid)
        dn = max(0.0, mid - lows[idx])
        up_win.append(up)
        dn_win.append(dn)
        if up > 0.0:
            up_nz += 1
        if dn > 0.0:
            dn_nz += 1
        sum_up += up
        sum_dn += dn
        if len(up_win) > n:
            old_up = up_win.popleft()
            old_dn = dn_win.popleft()
            if old_up > 0.0:
                up_nz -= 1
            if old_dn > 0.0:
                dn_nz -= 1
            sum_up -= old_up
            sum_dn -= old_dn
            if up_nz == 0:
                sum_up = 0.0
            elif sum_up <= 0.0 or old_up > sum_up or (idx & 255) == 0:
                sum_up = sum(up_win)
            if dn_nz == 0:
                sum_dn = 0.0
            elif sum_dn <= 0.0 or old_dn > sum_dn or (idx & 255) == 0:
                sum_dn = sum(dn_win)
        if len(up_win) == n:
            cr_series[idx] = 100.0 if dn_nz == 0 or sum_dn <= 0.0 else (sum_up / sum_dn) * 100.0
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
    ho_win: deque[float] = deque()
    ol_win: deque[float] = deque()
    hcy_win: deque[float] = deque()
    cyl_win: deque[float] = deque()
    s_ho = s_ol = s_hcy = s_cyl = 0.0
    ho_nz = ol_nz = hcy_nz = cyl_nz = 0
    for idx in range(length):
        prev_c = closes[idx - 1] if idx > 0 else closes[idx]
        ho = max(0.0, highs[idx] - opens[idx])
        ol = max(0.0, opens[idx] - lows[idx])
        hcy = max(0.0, highs[idx] - prev_c)
        cyl = max(0.0, prev_c - lows[idx])
        ho_win.append(ho)
        ol_win.append(ol)
        hcy_win.append(hcy)
        cyl_win.append(cyl)
        if ho > 0.0:
            ho_nz += 1
        if ol > 0.0:
            ol_nz += 1
        if hcy > 0.0:
            hcy_nz += 1
        if cyl > 0.0:
            cyl_nz += 1
        s_ho += ho
        s_ol += ol
        s_hcy += hcy
        s_cyl += cyl
        if len(ho_win) > n:
            old_ho = ho_win.popleft()
            old_ol = ol_win.popleft()
            old_hcy = hcy_win.popleft()
            old_cyl = cyl_win.popleft()
            if old_ho > 0.0:
                ho_nz -= 1
            if old_ol > 0.0:
                ol_nz -= 1
            if old_hcy > 0.0:
                hcy_nz -= 1
            if old_cyl > 0.0:
                cyl_nz -= 1
            s_ho -= old_ho
            s_ol -= old_ol
            s_hcy -= old_hcy
            s_cyl -= old_cyl
            if ho_nz == 0:
                s_ho = 0.0
            elif s_ho <= 0.0 or old_ho > s_ho or (idx & 255) == 0:
                s_ho = sum(ho_win)
            if ol_nz == 0:
                s_ol = 0.0
            elif s_ol <= 0.0 or old_ol > s_ol or (idx & 255) == 0:
                s_ol = sum(ol_win)
            if hcy_nz == 0:
                s_hcy = 0.0
            elif s_hcy <= 0.0 or old_hcy > s_hcy or (idx & 255) == 0:
                s_hcy = sum(hcy_win)
            if cyl_nz == 0:
                s_cyl = 0.0
            elif s_cyl <= 0.0 or old_cyl > s_cyl or (idx & 255) == 0:
                s_cyl = sum(cyl_win)
        if len(ho_win) == n:
            ar_vals[idx] = 0.0 if ol_nz == 0 or s_ol <= 0.0 else s_ho / s_ol * 100.0
            br_vals[idx] = 0.0 if cyl_nz == 0 or s_cyl <= 0.0 else s_hcy / s_cyl * 100.0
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
    up_w: deque[float] = deque()
    dn_w: deque[float] = deque()
    fl_w: deque[float] = deque()
    uvs = dvs = pvs = 0.0
    u_nz = d_nz = f_nz = 0
    vr_vals: list[float | None] = [None] * length
    for idx in range(length):
        prev_c = closes[idx - 1] if idx > 0 else closes[idx]
        vol = volumes[idx]
        u = vol if closes[idx] > prev_c else 0.0
        d = vol if closes[idx] < prev_c else 0.0
        f = vol if closes[idx] == prev_c else 0.0
        up_w.append(u)
        dn_w.append(d)
        fl_w.append(f)
        if u > 0.0:
            u_nz += 1
        if d > 0.0:
            d_nz += 1
        if f > 0.0:
            f_nz += 1
        uvs += u
        dvs += d
        pvs += f
        if len(up_w) > n:
            old_u = up_w.popleft()
            old_d = dn_w.popleft()
            old_f = fl_w.popleft()
            if old_u > 0.0:
                u_nz -= 1
            if old_d > 0.0:
                d_nz -= 1
            if old_f > 0.0:
                f_nz -= 1
            uvs -= old_u
            dvs -= old_d
            pvs -= old_f
            if u_nz == 0:
                uvs = 0.0
            elif uvs <= 0.0 or old_u > uvs or (idx & 255) == 0:
                uvs = sum(up_w)
            if d_nz == 0:
                dvs = 0.0
            elif dvs <= 0.0 or old_d > dvs or (idx & 255) == 0:
                dvs = sum(dn_w)
            if f_nz == 0:
                pvs = 0.0
            elif pvs <= 0.0 or old_f > pvs or (idx & 255) == 0:
                pvs = sum(fl_w)
        if len(up_w) == n:
            half_pvs = pvs / 2.0
            denom = dvs + half_pvs
            vr_vals[idx] = (
                0.0
                if (d_nz == 0 and f_nz == 0) or denom <= 0.0
                else (uvs + half_pvs) / denom * 100.0
            )
    return vr_vals, _sma_optional(vr_vals, max(1, signal))
