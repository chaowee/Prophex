"""成交量分布的共享算术：分桶、成交量归因、POC、70% 价值区与连续区段扫描。

行情分析用「按参考振幅的宽度」分桶、基础量权重、下方优先的价值区扩张；研究事实用
「固定 12–48 桶」分桶、基础量+报价量、上方优先的价值区扩张。两种口径共享这里的
算术，只在参数与输出适配器上分叉，避免同一段行情出现两套 POC/价值区。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

VALUE_AREA_SHARE = 0.70
BUCKET_WIDTH_DIVISOR = 5
MAX_ADAPTIVE_BUCKETS = 4000
MIN_FIXED_BUCKETS = 12
MAX_FIXED_BUCKETS = 48


@dataclass(frozen=True)
class VolumeProfileBar:
    low: float
    high: float
    volume: float
    quote_volume: float | None = None
    close: float | None = None


@dataclass(frozen=True)
class VolumeProfileBuckets:
    base: float
    width: float
    volumes: list[float]
    quote_volumes: list[float] | None = None

    def bucket_low(self, index: int) -> float:
        return self.base + index * self.width

    def bucket_high(self, index: int) -> float:
        return self.base + (index + 1) * self.width

    def bucket_mid(self, index: int) -> float:
        return self.base + (index + 0.5) * self.width

    @property
    def total_volume(self) -> float:
        return sum(self.volumes)


def buckets_by_width(
    bars: Sequence[VolumeProfileBar],
    reference_range: float,
    *,
    width_divisor: float = BUCKET_WIDTH_DIVISOR,
    max_buckets: int = MAX_ADAPTIVE_BUCKETS,
) -> VolumeProfileBuckets | None:
    """行情分析口径：基准=窗口最低价，桶宽=参考振幅/5，极端跨度按最大桶数护栏加宽。"""
    if reference_range <= 0 or not bars:
        return None
    width = reference_range / width_divisor
    base = min(bar.low for bar in bars)
    ceiling = max(bar.high for bar in bars)
    span_all = ceiling - base
    if span_all > 0 and span_all / width > max_buckets:
        width = span_all / max_buckets
    bucket_count = int(span_all / width) + 1 if span_all > 0 else 1
    volumes = [0.0] * bucket_count
    max_written = -1
    for bar in bars:
        span = bar.high - bar.low
        first = int((bar.low - base) / width)
        last = int((bar.high - base) / width)
        if span <= 0:
            volumes[first] += bar.volume
            if first > max_written:
                max_written = first
            continue
        inv_span = bar.volume / span
        for index in range(first, last + 1):
            overlap = min(bar.high, base + (index + 1) * width) - max(bar.low, base + index * width)
            if overlap > 0:
                volumes[index] += overlap * inv_span
                if index > max_written:
                    max_written = index
    return VolumeProfileBuckets(
        base=base,
        width=width,
        volumes=volumes[: max_written + 1] if max_written >= 0 else [],
    )


def buckets_by_count(
    bars: Sequence[VolumeProfileBar],
    *,
    bucket_count: int,
    min_buckets: int = MIN_FIXED_BUCKETS,
    max_buckets: int = MAX_FIXED_BUCKETS,
    include_quote_volume: bool = False,
) -> VolumeProfileBuckets | None:
    """研究事实口径：固定桶数（夹在 12–48），平盘 K 线归入收盘价所在桶。"""
    if not bars:
        return None
    min_price = min(bar.low for bar in bars)
    max_price = max(bar.high for bar in bars)
    if max_price <= min_price:
        return None
    n_buckets = max(min_buckets, min(bucket_count, max_buckets))
    step = (max_price - min_price) / n_buckets
    base_vols = [0.0] * n_buckets
    quote_vols = [0.0] * n_buckets if include_quote_volume else None
    for bar in bars:
        if bar.volume <= 0:
            continue
        if bar.high == bar.low:
            close = bar.close if bar.close is not None else bar.low
            idx = min(n_buckets - 1, max(0, int((close - min_price) / step)))
            base_vols[idx] += bar.volume
            if quote_vols is not None:
                quote_vols[idx] += bar.quote_volume if bar.quote_volume is not None else 0.0
            continue
        start_idx = min(n_buckets - 1, max(0, int((bar.low - min_price) / step)))
        end_idx = min(n_buckets - 1, max(0, int((bar.high - min_price) / step)))
        span = bar.high - bar.low
        for idx in range(start_idx, end_idx + 1):
            bucket_low = min_price + idx * step
            bucket_high = bucket_low + step
            overlap = max(0.0, min(bar.high, bucket_high) - max(bar.low, bucket_low))
            weight = overlap / span if span > 0 else 1.0
            base_vols[idx] += bar.volume * weight
            if quote_vols is not None:
                quote_vols[idx] += (
                    bar.quote_volume if bar.quote_volume is not None else 0.0
                ) * weight
    return VolumeProfileBuckets(
        base=min_price,
        width=step,
        volumes=base_vols,
        quote_volumes=quote_vols,
    )


def poc_index(volumes: Sequence[float]) -> int:
    """最大量桶；并列取下方（低索引）。"""
    return max(range(len(volumes)), key=lambda index: (volumes[index], -index))


def expand_value_area(
    volumes: Sequence[float],
    index: int,
    *,
    share: float = VALUE_AREA_SHARE,
    tie: Literal["lower", "upper"] = "lower",
) -> tuple[int, int, float]:
    """从 POC 起把相邻高量桶并入，直到累计达到价值区占比；并列方向由调用口径决定。"""
    low_index = high_index = index
    total = volumes[index]
    target = share * sum(volumes)
    while total < target and (low_index > 0 or high_index < len(volumes) - 1):
        below = volumes[low_index - 1] if low_index > 0 else None
        above = volumes[high_index + 1] if high_index < len(volumes) - 1 else None
        if tie == "upper":
            take_above = above is not None and (below is None or above >= below)
        else:
            take_above = above is not None and (below is None or above > below)
        if take_above:
            high_index += 1
            total += volumes[high_index]
        else:
            low_index -= 1
            total += volumes[low_index]
    return low_index, high_index, total


def scan_runs(
    values: Sequence[float],
    predicate: Callable[[float], bool],
    *,
    start: int = 0,
    end: int | None = None,
) -> list[tuple[int, int]]:
    """扫描满足条件的连续区段，返回闭区间索引。"""
    stop = len(values) - 1 if end is None else min(end, len(values) - 1)
    runs: list[tuple[int, int]] = []
    index = start
    while index <= stop:
        if predicate(values[index]):
            run_start = index
            while index <= stop and predicate(values[index]):
                index += 1
            runs.append((run_start, index - 1))
        else:
            index += 1
    return runs
