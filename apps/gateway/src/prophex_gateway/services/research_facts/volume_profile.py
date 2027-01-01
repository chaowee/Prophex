"""长周期价格分桶筹码分布（POC / 70% 价值区 / HVN / LVN 低成交量真空带）。"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime

from prophex_gateway.contracts.generated import (
    VolumeProfileZoneKind,
)
from prophex_gateway.models.research import (
    VolumeProfileBucket,
    VolumeProfileSummary,
    VolumeProfileZoneBand,
)
from prophex_gateway.services.infra.number_format import adaptive_decimals
from prophex_gateway.services.infra.value_parsing import (
    as_finite_float,
    as_utc_datetime,
)
from prophex_gateway.services.market.volume_profile_core import (
    VolumeProfileBar,
    buckets_by_count,
    expand_value_area,
    poc_index,
)

_MIN_BARS = 14
_DEFAULT_BUCKETS = 32


def _round_profile_price(value: float) -> float:
    return round(value, adaptive_decimals(value, min_digits=6, max_digits=10))


def _parse_profile_rows(
    candles: Sequence[Mapping[str, object]],
) -> list[tuple[datetime | None, float, float, float, float, float]]:
    parsed: list[tuple[datetime | None, float, float, float, float, float]] = []
    for row in candles:
        hi = as_finite_float(row.get("high"))
        lo = as_finite_float(row.get("low"))
        cl = as_finite_float(row.get("close"))
        vol = as_finite_float(row.get("volume"))
        qvol = as_finite_float(row.get("quote_volume"))
        if hi is None or lo is None or cl is None or vol is None or hi <= 0 or lo <= 0 or vol < 0:
            continue
        if hi < lo:
            hi, lo = lo, hi
        eff_qvol = qvol if (qvol is not None and qvol >= 0) else vol * cl
        parsed.append((as_utc_datetime(row.get("ts")), lo, hi, cl, vol, eff_qvol))
    return parsed


def _insufficient_profile_summary(
    *,
    symbol: str,
    timeframe: str,
    lookback_days: int,
    bars_scanned: int,
    start_at: datetime | None,
    end_at: datetime | None,
) -> VolumeProfileSummary:
    return VolumeProfileSummary(
        symbol=symbol.upper(),
        timeframe=timeframe,
        status="insufficient_bars",
        lookback_days=lookback_days,
        bars_scanned=bars_scanned,
        start_at=start_at,
        end_at=end_at,
    )


def _base_profile_zones(
    base_vols: Sequence[float],
    poc_idx: int,
    hvn_threshold: float,
) -> list[VolumeProfileZoneKind]:
    zones: list[VolumeProfileZoneKind] = ["normal"] * len(base_vols)
    for idx in range(len(base_vols)):
        if idx == poc_idx:
            zones[idx] = "poc"
        elif base_vols[idx] >= hvn_threshold:
            zones[idx] = "hvn"
    return zones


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
    parsed = _parse_profile_rows(candles)
    if not parsed:
        return VolumeProfileSummary(
            symbol=symbol.upper(),
            timeframe=timeframe,
            status="no_data",
            lookback_days=lookback_days,
            bars_scanned=0,
        )
    if len(parsed) < _MIN_BARS:
        return _insufficient_profile_summary(
            symbol=symbol,
            timeframe=timeframe,
            lookback_days=lookback_days,
            bars_scanned=len(parsed),
            start_at=parsed[0][0],
            end_at=parsed[-1][0],
        )

    bars = [
        VolumeProfileBar(
            low=lo,
            high=hi,
            volume=vol,
            close=cl,
            quote_volume=qvol,
        )
        for _dt, lo, hi, cl, vol, qvol in parsed
    ]
    buckets_result = buckets_by_count(
        bars,
        bucket_count=bucket_count,
        include_quote_volume=True,
    )
    if buckets_result is None:
        return _insufficient_profile_summary(
            symbol=symbol,
            timeframe=timeframe,
            lookback_days=lookback_days,
            bars_scanned=len(parsed),
            start_at=parsed[0][0],
            end_at=parsed[-1][0],
        )
    min_p = buckets_result.base
    step = buckets_result.width
    base_vols = buckets_result.volumes
    quote_vols = buckets_result.quote_volumes or [0.0] * len(base_vols)
    n_buckets = len(base_vols)
    total_vol = sum(base_vols)
    if total_vol <= 0:
        return _insufficient_profile_summary(
            symbol=symbol,
            timeframe=timeframe,
            lookback_days=lookback_days,
            bars_scanned=len(parsed),
            start_at=parsed[0][0],
            end_at=parsed[-1][0],
        )

    poc_idx = poc_index(base_vols)
    poc_price = buckets_result.bucket_mid(poc_idx)

    # 标准 70% 价值区：从 POC 向左右双步扩展高量侧；研究口径并列取上方。
    va_lo, va_hi, _acc = expand_value_area(base_vols, poc_idx, tie="upper")
    val_price = buckets_result.bucket_low(va_lo)
    vah_price = buckets_result.bucket_high(va_hi)

    avg_vol = total_vol / n_buckets
    hvn_threshold = avg_vol * 1.45
    lvn_threshold = avg_vol * 0.45
    zones = _base_profile_zones(base_vols, poc_idx, hvn_threshold)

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
                price_low=_round_profile_price(b_lo),
                price_high=_round_profile_price(b_hi),
                price_mid=_round_profile_price((b_lo + b_hi) / 2),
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
        current_price=_round_profile_price(ref_price),
        poc_price=_round_profile_price(poc_price),
        vah_price=_round_profile_price(vah_price),
        val_price=_round_profile_price(val_price),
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
