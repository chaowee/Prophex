"""量分布位：POC/VAH/VAL。

这一层算的是**读数**，不是候选：真值可以直接算，所以它们没有 id、没有 keep/ignore 决定流。
进分析载荷时是只读事实，不落成图层。

判据逐条落在「客观事实层」，这里只落实现：

- **POC**：统计窗口 = 这次分析/识别那一档的已收盘 K 线窗口；**桶宽 = `reference_range / 5`**
  （一根典型 K 线五等分）；按 K 线区间**比例分摊**量（加密只有聚合量的通行做法）；
  POC = 最大量桶的**桶中值**。
- **VAH/VAL**：**价值区 = 70% 成交量**（CME 经典定值）；从 POC 桶起上下相邻桶**大者并入**，
  直到累计 ≥70%；VAH/VAL 取纳入桶的**上/下边界**（量分布是连续事实，桶中值是离散化假象）。
- **价值区迁移**：收盘站上 VAH / 下破 VAL 记 `state="migrated"`；POC 是量分布的轴心读数，**不设失效**。

"数据不足"与"位是某个值"分得开：算不出来的族由调用方记进响应的 `unavailable`，不是回一个 0
——0 是一个价位，会让人以为它是这个。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from prophex_gateway.models.levels import LevelKind
from prophex_gateway.models.technical import MarketSnapshotCandle
from prophex_gateway.services.infra.price_metrics import (
    finite_price,
    format_price,
    price_decimals,
)

#: 价值区占比（CME 扩展法的经典定值，§11.7）。
VALUE_AREA_SHARE: Final = 0.70

#: 桶宽 = 中位 K 线振幅 ÷ 这个数（"一根典型 K 线五等分"，§11.7）。
BUCKET_WIDTH_DIVISOR: Final = 5
#: 极端插针或跨度异常时的最大桶数护栏，防止 O(N) 桶列表分配暴涨。
MAX_BUCKETS: Final = 4000
#: 显著筹码峰簇门槛（相对最高桶量占比）与双峰间低量流动性真空带（LVN）相对密度上限。
PEAK_PROMINENCE_SHARE: Final = 0.35
LVN_MAX_DENSITY_RATIO: Final = 0.30
#: 足以对穿行目标构成实质摩擦阻挡的突出 POC 密度比（最高桶量 ÷ 非零桶均量）。
POC_WALL_PROMINENCE_RATIO: Final = 2.2


@dataclass(frozen=True)
class VolumeProfileZones:
    """同源量分布桶导出的连续高量密集带（HVN）、双峰间流动性真空带（LVN）与突出 POC 阻挡价。"""

    high_volume_clusters: list[dict[str, float | str]]
    low_volume_zones: list[dict[str, float | str]]
    poc_wall_price: str | None = None


@dataclass(frozen=True)
class LevelReadout:
    """一条位的读数。

    `time` 是这条读数所依据的那根 K 线（量分布 = 统计窗口末根）。`window_start` /
    `window_end` 是价值区的左右两沿；`window_bars` / `value_area_pct` 回答"这是**那个窗口**
    的价值区"。
    """

    kind: LevelKind
    price: str
    time: str
    window_start: str | None = None
    window_end: str | None = None
    window_bars: int | None = None
    value_area_pct: float | None = None
    state: str | None = None


def volume_profile_levels(
    candles: Sequence[MarketSnapshotCandle],
    reference_range: float,
    *,
    precomputed_buckets: tuple[float, float, list[float]] | None = None,
) -> list[LevelReadout]:
    """POC/VAH/VAL（§11.7 的三条口径）：桶宽、按区间比例分摊量、CME 扩展法 70% 价值区。

    三个都算不出来时返回空表（调用方记 `unavailable`）：窗口里一根可用的 K 线都没有、或者
    `reference_range` 为 0（"一根典型 K 线"量不出 ⇒ 桶没有宽度）。量全为 0 也是同一种情形
    ——没有量的分布画不出价值区，回一个"0 到 0"的带才是撒谎。
    """
    buckets = (
        precomputed_buckets
        if precomputed_buckets is not None
        else volume_buckets(candles, reference_range)
    )
    if buckets is None:
        return []
    base, width, volumes = buckets
    total = sum(volumes)
    if total <= 0:
        return []
    poc_index = max(range(len(volumes)), key=lambda index: (volumes[index], -index))
    low_index, high_index, share = _expand_value_area(volumes, poc_index)
    decimals = price_decimals(candles)
    close = finite_price(candles[-1].close) if candles else None
    vah = base + (high_index + 1) * width
    val = base + low_index * width
    state = "inside"
    if close is not None:
        # 收盘站上 VAH / 下破 VAL ⇒ 价值区迁移（§11.7）；POC 不设失效（轴心读数）。
        state = "migrated" if close > vah or close < val else "inside"
    bars = len(candles)
    last_stamp = candles[-1].ts.isoformat().replace("+00:00", "Z")
    first_stamp = candles[0].ts.isoformat().replace("+00:00", "Z")
    measured = round(share / total, 4)
    return [
        LevelReadout(
            kind="poc",
            price=format_price(base + (poc_index + 0.5) * width, decimals),
            time=last_stamp,
            window_start=first_stamp,
            window_end=last_stamp,
            window_bars=bars,
            value_area_pct=measured,
            state=None,
        ),
        LevelReadout(
            kind="vah",
            price=format_price(vah, decimals),
            time=last_stamp,
            window_start=first_stamp,
            window_end=last_stamp,
            window_bars=bars,
            value_area_pct=measured,
            state=state,
        ),
        LevelReadout(
            kind="val",
            price=format_price(val, decimals),
            time=last_stamp,
            window_start=first_stamp,
            window_end=last_stamp,
            window_bars=bars,
            value_area_pct=measured,
            state=state,
        ),
    ]


def volume_buckets(
    candles: Sequence[MarketSnapshotCandle], reference_range: float
) -> tuple[float, float, list[float]] | None:
    """`(基准价, 桶宽, 逐桶量)`：按 K 线区间比例把每根的量分摊到它横跨的那些桶里。

    基准取窗口最低价（桶的零点），桶宽 = `reference_range / 5`。**比例分摊**是加密标的的通行做法
    （只有聚合量，没有逐笔分布）。解析不出价格的 K 线既不分摊也不占位。

    公开给 `deterministic.price_volume` 的高量区共用：POC/VAH/VAL 与"高量价区"必须是同一套桶，
    否则同一段行情会在两处给出两套价位。绝对价步长（旧 `BUCKET_STEP=200`）对低价标的会把整窗
    塌进一两个桶，这里按中位 K 线振幅缩放，标的之间才可比。
    """
    if reference_range <= 0:
        return None
    width = reference_range / BUCKET_WIDTH_DIVISOR
    rows: list[tuple[float, float, float]] = []
    for candle in candles:
        high = finite_price(candle.high)
        low = finite_price(candle.low)
        volume = finite_price(candle.volume)
        if high is None or low is None or volume is None or high < low:
            continue
        rows.append((low, high, volume))
    if not rows:
        return None
    base = min(low for low, _high, _volume in rows)
    ceiling = max(high for _low, high, _volume in rows)
    span_all = ceiling - base
    if span_all > 0 and span_all / width > MAX_BUCKETS:
        width = span_all / MAX_BUCKETS
    bucket_count = int(span_all / width) + 1 if span_all > 0 else 1
    volumes = [0.0] * bucket_count
    max_written = -1
    for low, high, volume in rows:
        span = high - low
        first = int((low - base) / width)
        last = int((high - base) / width)
        if span <= 0:
            volumes[first] += volume
            if first > max_written:
                max_written = first
            continue
        inv_span = volume / span
        for index in range(first, last + 1):
            overlap = min(high, base + (index + 1) * width) - max(low, base + index * width)
            if overlap > 0:
                volumes[index] += overlap * inv_span
                if index > max_written:
                    max_written = index
    return base, width, volumes[: max_written + 1] if max_written >= 0 else []


def _expand_value_area(volumes: Sequence[float], poc_index: int) -> tuple[int, int, float]:
    """CME 扩展法：从 POC 桶起，上下相邻桶**大者并入**，直到累计 ≥ 价值区占比。

    并列时**取下方**（本仓既不发明优先级、也不许它取决于遍历顺序——同类的取向取舍在别处也有先例）。
    上下都没有可并入的桶时停（窗口边界）。
    """
    low_index = high_index = poc_index
    total = volumes[poc_index]
    target = VALUE_AREA_SHARE * sum(volumes)
    while total < target:
        below = volumes[low_index - 1] if low_index > 0 else None
        above = volumes[high_index + 1] if high_index + 1 < len(volumes) else None
        if below is None and above is None:
            break
        if above is None or (below is not None and below >= above):
            low_index -= 1
            total += volumes[low_index]
        else:
            high_index += 1
            total += volumes[high_index]
    return low_index, high_index, total


def volume_profile_zones(
    candles: Sequence[MarketSnapshotCandle],
    reference_range: float,
    *,
    precomputed_buckets: tuple[float, float, list[float]] | None = None,
) -> VolumeProfileZones:
    """基于同源 `volume_buckets` 提取连续高量筹码峰簇（HVN）、内部流动性真空带（LVN）与突出 POC 墙。"""
    buckets = (
        precomputed_buckets
        if precomputed_buckets is not None
        else volume_buckets(candles, reference_range)
    )
    if buckets is None:
        return VolumeProfileZones(high_volume_clusters=[], low_volume_zones=[], poc_wall_price=None)
    base, width, volumes = buckets
    total = sum(volumes)
    non_zero = [vol for vol in volumes if vol > 0]
    if total <= 0 or not non_zero:
        return VolumeProfileZones(high_volume_clusters=[], low_volume_zones=[], poc_wall_price=None)

    max_vol = max(volumes)
    mean_vol = sum(non_zero) / len(non_zero)
    poc_index = max(range(len(volumes)), key=lambda idx: (volumes[idx], -idx))
    raw_decimals = price_decimals(candles)
    zone_decimals = max(raw_decimals, 4)

    poc_wall_price: str | None = None
    if len(non_zero) >= 4 and mean_vol > 0 and (max_vol / mean_vol) >= POC_WALL_PROMINENCE_RATIO:
        poc_wall_price = format_price(base + (poc_index + 0.5) * width, raw_decimals)

    # 1. 合并相邻高量桶形成连续 HVN 筹码密集簇（门槛兼顾均量放大与峰值占比，兼容单桶与宽台地）。
    hvn_threshold = max(mean_vol * 1.15, max_vol * 0.45)
    clusters: list[tuple[int, int, float]] = []
    idx = 0
    while idx < len(volumes):
        if volumes[idx] >= hvn_threshold and volumes[idx] > 0:
            start = idx
            cluster_vol = 0.0
            while idx < len(volumes) and volumes[idx] >= hvn_threshold and volumes[idx] > 0:
                cluster_vol += volumes[idx]
                idx += 1
            clusters.append((start, idx - 1, cluster_vol))
        else:
            idx += 1
    if not clusters:
        ranked = sorted(range(len(volumes)), key=lambda i: volumes[i], reverse=True)[:3]
        clusters = [(i, i, volumes[i]) for i in ranked if volumes[i] > 0]
    else:
        clusters.sort(key=lambda item: item[2], reverse=True)

    raw_clusters = [(s, e, vol, round(vol / total * 100, 1)) for s, e, vol in clusters]
    significant_clusters = [item for item in raw_clusters if item[3] >= 3.0]
    chosen_clusters = significant_clusters[:3] if significant_clusters else raw_clusters[:1]
    high_volume_clusters: list[dict[str, float | str]] = [
        {
            "range": f"{base + s * width:.{zone_decimals}f}-{base + (e + 1) * width:.{zone_decimals}f}",
            "total_volume": round(vol, 0),
            "share_pct": share_pct,
        }
        for s, e, vol, share_pct in chosen_clusters
    ]

    # 2. 识别夹在两个显著筹码峰区域之间的内部低成交量流动性真空带（LVN），严格排除首尾外侧空影线。
    peak_floor = max_vol * PEAK_PROMINENCE_SHARE
    peak_regions: list[tuple[int, int, float]] = []
    cursor = 0
    while cursor < len(volumes):
        if volumes[cursor] >= peak_floor:
            p_start = cursor
            p_max = volumes[cursor]
            while cursor < len(volumes) and volumes[cursor] >= peak_floor:
                p_max = max(p_max, volumes[cursor])
                cursor += 1
            peak_regions.append((p_start, cursor - 1, p_max))
        else:
            cursor += 1

    lvn_candidates: list[tuple[float, int, int]] = []
    for region_idx in range(len(peak_regions) - 1):
        left_peak = peak_regions[region_idx]
        right_peak = peak_regions[region_idx + 1]
        gap_start = left_peak[1] + 1
        gap_end = right_peak[0] - 1
        if gap_start > gap_end:
            continue
        adj_peak_mean = (left_peak[2] + right_peak[2]) / 2.0
        if adj_peak_mean <= 0:
            continue
        vacuum_ceiling = adj_peak_mean * LVN_MAX_DENSITY_RATIO
        v_idx = gap_start
        while v_idx <= gap_end:
            if volumes[v_idx] <= vacuum_ceiling:
                v_start = v_idx
                v_sum = 0.0
                while v_idx <= gap_end and volumes[v_idx] <= vacuum_ceiling:
                    v_sum += volumes[v_idx]
                    v_idx += 1
                v_end = v_idx - 1
                density = (v_sum / (v_end - v_start + 1)) / adj_peak_mean
                lvn_candidates.append((density, v_start, v_end))
            else:
                v_idx += 1

    lvn_candidates.sort(key=lambda item: item[0])
    low_volume_zones: list[dict[str, float | str]] = [
        {
            "lower": f"{base + s * width:.{zone_decimals}f}",
            "upper": f"{base + (e + 1) * width:.{zone_decimals}f}",
            "range": f"{base + s * width:.{zone_decimals}f}-{base + (e + 1) * width:.{zone_decimals}f}",
            "density_ratio": round(density, 3),
        }
        for density, s, e in lvn_candidates[:3]
    ]

    return VolumeProfileZones(
        high_volume_clusters=high_volume_clusters,
        low_volume_zones=low_volume_zones,
        poc_wall_price=poc_wall_price,
    )
