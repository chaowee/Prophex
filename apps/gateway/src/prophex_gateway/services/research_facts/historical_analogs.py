"""历史条件样本客观基率扫描器（正交预设族 + 诚实样本闸门 + 全量失效日期清单）。"""

from __future__ import annotations

import math
from bisect import bisect_left, bisect_right, insort
from collections import deque
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from statistics import median
from typing import Final

from prophex_gateway.models.research import (
    AnalogPresetId,
    HistoricalAnalogMatch,
    HistoricalAnalogSummary,
)

MIN_HISTORY_DAYS: Final[int] = 365
MIN_SAMPLE_COUNT: Final[int] = 5
_COOLDOWN_BARS: Final[int] = 20


def _as_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        num = float(str(value))
    except ValueError:
        return None
    return num if math.isfinite(num) else None


def _as_dt(value: object) -> datetime | None:
    if isinstance(value, int):
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    if isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value)
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


def _wilder_rsi(closes: Sequence[float], period: int = 14) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    gains: list[float] = []
    losses: list[float] = []
    for idx in range(1, period + 1):
        diff = closes[idx] - closes[idx - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    for idx in range(period + 1, n):
        diff = closes[idx] - closes[idx - 1]
        gain = max(diff, 0.0)
        loss = max(-diff, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[idx] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    return out


def _sma(values: Sequence[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    running = sum(values[:period])
    out[period - 1] = running / period
    for idx in range(period, len(values)):
        leaving = values[idx - period]
        running += values[idx] - leaving
        if (idx & 255) == 0 or abs(leaving) > abs(running):
            running = sum(values[idx + 1 - period : idx + 1])
        out[idx] = running / period
    return out


def _realized_vol_20d(closes: Sequence[float]) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n < 22:
        return out
    rets = [0.0] * n
    for idx in range(1, n):
        if closes[idx - 1] > 0 and closes[idx] > 0:
            rets[idx] = math.log(closes[idx] / closes[idx - 1])
    for idx in range(20, n):
        window = rets[idx - 19 : idx + 1]
        mean = sum(window) / 20.0
        var = sum((r - mean) ** 2 for r in window) / 20.0
        out[idx] = math.sqrt(var) if var > 0.0 else 0.0
    return out


def _rule_copy(preset: AnalogPresetId, *, threshold: float | None, language: str) -> str:
    en = language == "en-US"
    if preset == "extreme_oversold_volume":
        rsi_t = int(threshold) if threshold is not None else 25
        return (
            f"Daily RSI14 <= {rsi_t} and 20D RVOL >= 1.5x"
            if en
            else f"日线 RSI14 ≤ {rsi_t} 且 20 日相对成交量 RVOL ≥ 1.5 倍"
        )
    if preset == "extreme_overbought_volume":
        rsi_t = int(threshold) if threshold is not None else 75
        return (
            f"Daily RSI14 >= {rsi_t} and 20D RVOL >= 1.5x"
            if en
            else f"日线 RSI14 ≥ {rsi_t} 且 20 日相对成交量 RVOL ≥ 1.5 倍"
        )
    if preset == "deep_drawdown":
        dd_t = int(threshold) if threshold is not None else 25
        return (
            f"Drawdown >= {dd_t}% from 180D rolling high"
            if en
            else f"距近 180 日滚动高点回撤 ≥ {dd_t}%"
        )
    if preset == "volatility_squeeze":
        return (
            "20D realized volatility in bottom 10% of 180D range"
            if en
            else "20 日实现波动率处于近 180 日最低 10% 分位"
        )
    return "First daily close breaking below 200D SMA" if en else "日线收盘首次有效跌破 200 日均线"


def scan_historical_analogs(
    daily_candles: Sequence[Mapping[str, object]],
    *,
    symbol: str,
    preset: AnalogPresetId = "extreme_oversold_volume",
    threshold: float | None = None,
    language: str = "zh-CN",
) -> HistoricalAnalogSummary:
    """在本地全历史 1D 日线中检索客观同特征样本并输出分布与全部失效日期。"""
    parsed: list[tuple[datetime, float, float, float, float]] = []
    for row in daily_candles:
        dt = _as_dt(row.get("ts"))
        hi = _as_float(row.get("high"))
        lo = _as_float(row.get("low"))
        cl = _as_float(row.get("close"))
        vol = _as_float(row.get("volume"))
        if dt is None or hi is None or lo is None or cl is None or vol is None or cl <= 0:
            continue
        parsed.append((dt, hi, lo, cl, max(0.0, vol)))
    parsed.sort(key=lambda item: item[0])

    rule_desc = _rule_copy(preset, threshold=threshold, language=language)
    if not parsed:
        return HistoricalAnalogSummary(
            symbol=symbol.upper(),
            preset=preset,
            rule_description=rule_desc,
            status="no_data",
            history_days_covered=0,
        )

    history_days = max(1, (parsed[-1][0] - parsed[0][0]).days + 1)
    as_of = parsed[-1][0]
    if len(parsed) < MIN_HISTORY_DAYS or history_days < MIN_HISTORY_DAYS:
        return HistoricalAnalogSummary(
            symbol=symbol.upper(),
            preset=preset,
            rule_description=rule_desc,
            status="insufficient_history",
            history_days_covered=min(len(parsed), history_days),
            as_of=as_of,
        )

    highs = [item[1] for item in parsed]
    lows = [item[2] for item in parsed]
    closes = [item[3] for item in parsed]
    vols = [item[4] for item in parsed]

    rsi14 = (
        _wilder_rsi(closes, 14)
        if preset in {"extreme_oversold_volume", "extreme_overbought_volume"}
        else []
    )
    vol_ma20 = (
        _sma(vols, 20) if preset in {"extreme_oversold_volume", "extreme_overbought_volume"} else []
    )
    sma200 = _sma(closes, 200) if preset == "ma200_breakdown" else []
    rv20 = _realized_vol_20d(closes) if preset == "volatility_squeeze" else []

    trigger_indices: list[int] = []
    last_trigger = -_COOLDOWN_BARS - 1

    # 预留最后 7 根避免当下正在发生的事件被误当成已完成样本
    scan_end = max(0, len(parsed) - 7)
    dd_dq: deque[int] = deque()
    rv_sorted: list[float] = []
    if preset == "deep_drawdown":
        for pre in range(min(20, scan_end)):
            h = highs[pre]
            while dd_dq and highs[dd_dq[-1]] <= h:
                dd_dq.pop()
            dd_dq.append(pre)
    elif preset == "volatility_squeeze":
        for pre in range(min(20, scan_end)):
            val = rv20[pre]
            if val is not None:
                insort(rv_sorted, val)

    for idx in range(20, scan_end):
        if preset == "deep_drawdown":
            h = highs[idx]
            while dd_dq and highs[dd_dq[-1]] <= h:
                dd_dq.pop()
            dd_dq.append(idx)
            if dd_dq[0] < idx - 180:
                dd_dq.popleft()
        elif preset == "volatility_squeeze":
            cur_val = rv20[idx]
            if cur_val is not None:
                insort(rv_sorted, cur_val)
            if idx >= 180:
                old_val = rv20[idx - 180]
                if old_val is not None:
                    pos = bisect_left(rv_sorted, old_val)
                    if pos < len(rv_sorted) and rv_sorted[pos] == old_val:
                        rv_sorted.pop(pos)

        if idx - last_trigger < _COOLDOWN_BARS:
            continue
        matched = False
        if preset == "extreme_oversold_volume":
            rsi_lim = float(threshold) if threshold is not None else 25.0
            r_val = rsi14[idx]
            v_avg = vol_ma20[idx]
            if r_val is not None and v_avg and v_avg > 0:
                matched = r_val <= rsi_lim and (vols[idx] / v_avg) >= 1.5
        elif preset == "extreme_overbought_volume":
            rsi_lim = float(threshold) if threshold is not None else 75.0
            r_val = rsi14[idx]
            v_avg = vol_ma20[idx]
            if r_val is not None and v_avg and v_avg > 0:
                matched = r_val >= rsi_lim and (vols[idx] / v_avg) >= 1.5
        elif preset == "deep_drawdown":
            dd_lim = float(threshold) if threshold is not None else 25.0
            peak = highs[dd_dq[0]]
            if peak > 0:
                dd_pct = (peak - closes[idx]) / peak * 100.0
                matched = dd_pct >= dd_lim
        elif preset == "volatility_squeeze":
            cur_rv = rv20[idx]
            if cur_rv is not None and idx >= 180 and len(rv_sorted) >= 90:
                rank = bisect_right(rv_sorted, cur_rv) / len(rv_sorted)
                matched = rank <= 0.10
        elif preset == "ma200_breakdown":
            ma_now = sma200[idx]
            ma_prev = sma200[idx - 1]
            if ma_now is not None and ma_prev is not None:
                matched = closes[idx - 1] >= ma_prev and closes[idx] < ma_now

        if matched:
            trigger_indices.append(idx)
            last_trigger = idx

    matches: list[HistoricalAnalogMatch] = []
    is_bearish_event = preset in {"extreme_overbought_volume", "ma200_breakdown"}

    for idx in trigger_indices:
        dt = parsed[idx][0]
        base_close = closes[idx]
        base_high = highs[idx]
        base_low = lows[idx]
        ret7 = (
            round((closes[idx + 7] - base_close) / base_close * 100.0, 2)
            if idx + 7 < len(parsed)
            else None
        )
        ret30 = (
            round((closes[idx + 30] - base_close) / base_close * 100.0, 2)
            if idx + 30 < len(parsed)
            else None
        )
        ret90 = (
            round((closes[idx + 90] - base_close) / base_close * 100.0, 2)
            if idx + 90 < len(parsed)
            else None
        )

        retested_30d: bool | None = None
        mae_30d: float | None = None
        if idx + 30 < len(parsed):
            if is_bearish_event:
                max_30 = max(highs[idx + 1 : idx + 31])
                retested_30d = max_30 >= base_high * 0.98
                mae_30d = round((base_close - max_30) / base_close * 100.0, 2)
            else:
                min_30 = min(lows[idx + 1 : idx + 31])
                retested_30d = min_30 <= base_low * 1.02
                mae_30d = round((min_30 - base_close) / base_close * 100.0, 2)

        mfe_90d: float | None = None
        if idx + 90 < len(parsed):
            if is_bearish_event:
                min_90 = min(lows[idx + 1 : idx + 91])
                mfe_90d = round((base_close - min_90) / base_close * 100.0, 2)
            else:
                fut90_highs = highs[idx + 1 : idx + 91]
                mfe_90d = round((max(fut90_highs) - base_close) / base_close * 100.0, 2)

        failed_90d = (ret90 > 0 if is_bearish_event else ret90 < 0) if ret90 is not None else False
        matches.append(
            HistoricalAnalogMatch(
                trigger_date=dt.strftime("%Y-%m-%d"),
                trigger_close=round(base_close, 6),
                return_7d_pct=ret7,
                return_30d_pct=ret30,
                return_90d_pct=ret90,
                retested_within_30d=retested_30d,
                mae_30d_pct=mae_30d,
                mfe_90d_pct=mfe_90d,
                failed_90d=failed_90d,
            )
        )

    if len(matches) < MIN_SAMPLE_COUNT:
        return HistoricalAnalogSummary(
            symbol=symbol.upper(),
            preset=preset,
            rule_description=rule_desc,
            status="insufficient_samples",
            history_days_covered=history_days,
            sample_count=len(matches),
            matches=matches,
            failed_sample_dates=[m.trigger_date for m in matches if m.failed_90d],
            as_of=as_of,
        )

    r30_vals = [m.return_30d_pct for m in matches if m.return_30d_pct is not None]
    r90_vals = [m.return_90d_pct for m in matches if m.return_90d_pct is not None]
    retest_vals = [m.retested_within_30d for m in matches if m.retested_within_30d is not None]
    mae_vals = [m.mae_30d_pct for m in matches if m.mae_30d_pct is not None]
    mfe_vals = [m.mfe_90d_pct for m in matches if m.mfe_90d_pct is not None]

    def win_rate(vals: Sequence[float]) -> float | None:
        if not vals:
            return None
        wins = sum(1 for v in vals if (v < 0 if is_bearish_event else v > 0))
        return round(wins / len(vals) * 100.0, 1)

    return HistoricalAnalogSummary(
        symbol=symbol.upper(),
        preset=preset,
        rule_description=rule_desc,
        status="ok",
        history_days_covered=history_days,
        sample_count=len(matches),
        win_rate_30d_pct=win_rate(r30_vals),
        win_rate_90d_pct=win_rate(r90_vals),
        median_return_30d_pct=round(median(r30_vals), 2) if r30_vals else None,
        median_return_90d_pct=round(median(r90_vals), 2) if r90_vals else None,
        retest_rate_30d_pct=(
            round(sum(1 for flag in retest_vals if flag) / len(retest_vals) * 100.0, 1)
            if retest_vals
            else None
        ),
        median_mae_30d_pct=round(median(mae_vals), 2) if mae_vals else None,
        median_mfe_90d_pct=round(median(mfe_vals), 2) if mfe_vals else None,
        failed_sample_dates=[m.trigger_date for m in matches if m.failed_90d],
        matches=matches[-20:],
        as_of=as_of,
    )
