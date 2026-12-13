"""长周期价格分桶筹码分布（POC / 70% 价值区 / HVN / LVN 低成交量真空带）。"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Literal

from prophex_gateway.models.research import (
    VolumeProfileBucket,
    VolumeProfileSummary,
    VolumeProfileZoneBand,
)

_MIN_BARS = 14
_DEFAULT_BUCKETS = 32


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


def compute_volume_profile(
    candles: Sequence[Mapping[str, object]],
    *,
    symbol: str,
    timeframe: str,
    lookback_days: int,
    bucket_count: int = _DEFAULT_BUCKETS,
    current_price: float | None = None,
) -> VolumeProfileSummary:
    """基于本地已收盘 K 线计算长周期分桶筹码分布并识别 HVN 与两峰间 LVN 真空带。"""
    parsed: list[tuple[datetime | None, float, float, float, float, float]] = []
    for row in candles:
        hi = _as_float(row.get("high"))
        lo = _as_float(row.get("low"))
        cl = _as_float(row.get("close"))
        vol = _as_float(row.get("volume"))
        qvol = _as_float(row.get("quote_volume"))
        if hi is None or lo is None or cl is None or vol is None or hi <= 0 or lo <= 0 or vol < 0:
            continue
        if hi < lo:
            hi, lo = lo, hi
        eff_qvol = qvol if (qvol is not None and qvol >= 0) else vol * cl
        parsed.append((_as_dt(row.get("ts")), lo, hi, cl, vol, eff_qvol))

    if not parsed:
        return VolumeProfileSummary(
            symbol=symbol.upper(),
            timeframe=timeframe,
            status="no_data",
            lookback_days=lookback_days,
            bars_scanned=0,
        )
    if len(parsed) < _MIN_BARS:
        return VolumeProfileSummary(
            symbol=symbol.upper(),
            timeframe=timeframe,
            status="insufficient_bars",
            lookback_days=lookback_days,
            bars_scanned=len(parsed),
            start_at=parsed[0][0],
            end_at=parsed[-1][0],
        )

    min_p = min(item[1] for item in parsed)
    max_p = max(item[2] for item in parsed)
    if max_p <= min_p:
        return VolumeProfileSummary(
            symbol=symbol.upper(),
            timeframe=timeframe,
            status="insufficient_bars",
            lookback_days=lookback_days,
            bars_scanned=len(parsed),
            start_at=parsed[0][0],
            end_at=parsed[-1][0],
        )

    n_buckets = max(12, min(bucket_count, 48))
    step = (max_p - min_p) / n_buckets
    base_vols = [0.0] * n_buckets
    quote_vols = [0.0] * n_buckets

    # 按 K 线高低区间与桶的重叠比例分摊成交量，兼顾影线覆盖与实体权重。
    for _dt, lo, hi, cl, vol, qvol in parsed:
        if vol <= 0:
            continue
        if hi == lo:
            idx = min(n_buckets - 1, max(0, int((cl - min_p) / step)))
            base_vols[idx] += vol
            quote_vols[idx] += qvol
            continue
        start_idx = min(n_buckets - 1, max(0, int((lo - min_p) / step)))
        end_idx = min(n_buckets - 1, max(0, int((hi - min_p) / step)))
        span = hi - lo
        for idx in range(start_idx, end_idx + 1):
            b_lo = min_p + idx * step
            b_hi = b_lo + step
            overlap = max(0.0, min(hi, b_hi) - max(lo, b_lo))
            weight = overlap / span if span > 0 else 1.0
            base_vols[idx] += vol * weight
            quote_vols[idx] += qvol * weight

    total_vol = sum(base_vols)
    if total_vol <= 0:
        return VolumeProfileSummary(
            symbol=symbol.upper(),
            timeframe=timeframe,
            status="insufficient_bars",
            lookback_days=lookback_days,
            bars_scanned=len(parsed),
            start_at=parsed[0][0],
            end_at=parsed[-1][0],
        )

    poc_idx = max(range(n_buckets), key=lambda i: base_vols[i])
    poc_price = min_p + (poc_idx + 0.5) * step

    # 标准 70% 价值区：从 POC 向左右双步扩展高量侧。
    va_lo = poc_idx
    va_hi = poc_idx
    acc = base_vols[poc_idx]
    target_va = total_vol * 0.70
    while acc < target_va and (va_lo > 0 or va_hi < n_buckets - 1):
        left_v = base_vols[va_lo - 1] if va_lo > 0 else -1.0
        right_v = base_vols[va_hi + 1] if va_hi < n_buckets - 1 else -1.0
        if right_v >= left_v and va_hi < n_buckets - 1:
            va_hi += 1
            acc += base_vols[va_hi]
        elif va_lo > 0:
            va_lo -= 1
            acc += base_vols[va_lo]
        else:
            break

    val_price = min_p + va_lo * step
    vah_price = min_p + (va_hi + 1) * step

    avg_vol = total_vol / n_buckets
    hvn_threshold = avg_vol * 1.45
    lvn_threshold = avg_vol * 0.45

    zones: list[Literal["poc", "hvn", "lvn", "normal"]] = ["normal"] * n_buckets
    for idx in range(n_buckets):
        if idx == poc_idx:
            zones[idx] = "poc"
        elif base_vols[idx] >= hvn_threshold:
            zones[idx] = "hvn"

    # LVN 仅标注在两个较显著筹码峰之间的内部低量带（避免把极端上下尾端空桶误报为真空带）。
    peak_indices = [i for i in range(n_buckets) if zones[i] in {"poc", "hvn"}]
    first_peak = peak_indices[0] if peak_indices else 0
    last_peak = peak_indices[-1] if peak_indices else n_buckets - 1
    for idx in range(first_peak + 1, last_peak):
        if zones[idx] == "normal" and base_vols[idx] <= lvn_threshold:
            zones[idx] = "lvn"

    buckets: list[VolumeProfileBucket] = []
    for idx in range(n_buckets):
        b_lo = min_p + idx * step
        b_hi = b_lo + step
        buckets.append(
            VolumeProfileBucket(
                price_low=round(b_lo, 6),
                price_high=round(b_hi, 6),
                price_mid=round((b_lo + b_hi) / 2, 6),
                base_volume=round(base_vols[idx], 4),
                quote_volume=round(quote_vols[idx], 2),
                share_pct=round(base_vols[idx] / total_vol * 100.0, 2),
                zone=zones[idx],
            )
        )

    hvn_bands = _group_bands(
        buckets, target_zones={"poc", "hvn"}, band_kind="hvn", total_vol=total_vol
    )
    lvn_bands = _group_bands(buckets, target_zones={"lvn"}, band_kind="lvn", total_vol=total_vol)

    ref_price = (
        current_price
        if current_price is not None and math.isfinite(current_price) and current_price > 0
        else parsed[-1][3]
    )
    in_lvn = any(band.price_low <= ref_price <= band.price_high for band in lvn_bands)

    return VolumeProfileSummary(
        symbol=symbol.upper(),
        timeframe=timeframe,
        status="ok",
        lookback_days=lookback_days,
        bars_scanned=len(parsed),
        start_at=parsed[0][0],
        end_at=parsed[-1][0],
        current_price=round(ref_price, 6),
        poc_price=round(poc_price, 6),
        vah_price=round(vah_price, 6),
        val_price=round(val_price, 6),
        hvn_bands=hvn_bands[:4],
        lvn_bands=lvn_bands[:4],
        current_in_lvn=in_lvn,
        buckets=buckets,
    )


def _group_bands(
    buckets: Sequence[VolumeProfileBucket],
    *,
    target_zones: set[str],
    band_kind: str,
    total_vol: float,
) -> list[VolumeProfileZoneBand]:
    bands: list[VolumeProfileZoneBand] = []
    run: list[VolumeProfileBucket] = []

    def flush() -> None:
        if not run:
            return
        vol_sum = sum(item.base_volume for item in run)
        bands.append(
            VolumeProfileZoneBand(
                kind="hvn" if band_kind == "hvn" else "lvn",
                price_low=run[0].price_low,
                price_high=run[-1].price_high,
                volume_share_pct=round(vol_sum / total_vol * 100.0, 2),
                avg_bucket_volume=round(vol_sum / len(run), 4),
            )
        )
        run.clear()

    for bucket in buckets:
        if bucket.zone in target_zones:
            run.append(bucket)
        else:
            flush()
    flush()
    if band_kind == "hvn":
        bands.sort(key=lambda item: item.volume_share_pct, reverse=True)
    else:
        bands.sort(key=lambda item: item.avg_bucket_volume)
    return bands
