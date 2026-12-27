"""箱体结构：箱体、位置、离开箱体与参考周期位置。

分析层只有"趋势状态"与散落的支撑/阻力带，没有一段机器可读的话说清：
当前箱体是哪一段、价格在箱内还是箱外、离开箱体的那次突破走了多少、以及回抽有没有守住。
模型要从 `structure_context`、`multi_window_structure` 和关键位里自己拼——拼不出来时，
"脱离箱体的交易"在事实层就没有入口。

这一册只读**已有的** 20/50 根结构窗口与快照（按用户裁定，不接检测层 `sr_zone`）：

- 箱体 = `primary_window` 的支撑/阻力带；宽度按 ATR 计，触碰按影线数；
- 位置 = 收盘相对带边（贴边 0.2 ATR）；
- 离开箱体 = 最近 `SEGMENT_DEPARTURE_MAX_BARS` 根内最后一根"收盘越过带边"的 K 线，
  给出方向、根数、极值距离与回抽结果（守住 / 失败 / 未回抽）；
- 参考周期 = 各参考快照最近 `SEGMENT_REFERENCE_BARS` 根的高低箱体，只回答"在哪一侧"。

全是纯函数，没有标的/日期写死的价位；没有结构窗口或价格时返回 `None`/`unknown`，
不把"没读到"说成"在箱内"。
"""

from __future__ import annotations

from collections.abc import Sequence

from prophex_gateway.contracts.generated import (
    DepartureRetest,
    SegmentLocation,
    TradeDirection,
)
from prophex_gateway.models.reports import (
    ReferenceTimeframePosition,
    SegmentBox,
    SegmentContext,
    SegmentDeparture,
    VolumeZoneItem,
)
from prophex_gateway.models.technical import (
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    TechnicalFacts,
)
from prophex_gateway.services.deterministic.constants import (
    SEGMENT_DEPARTURE_MAX_BARS,
    SEGMENT_EDGE_ATR,
    SEGMENT_MIN_BOX_ATR,
    SEGMENT_REFERENCE_BARS,
    SEGMENT_TOUCH_ATR,
)
from prophex_gateway.services.deterministic.plans import plan_atr, primary_window
from prophex_gateway.services.deterministic.prior_box import prior_reference_box
from prophex_gateway.services.deterministic.values import fmt_price, fmt_rr, to_float
from prophex_gateway.services.infra.price_metrics import reference_range
from prophex_gateway.services.market.market_levels import (
    volume_buckets,
    volume_profile_levels,
    volume_profile_zones,
)


def build_segment_context(
    *,
    technical_facts: TechnicalFacts,
    snapshot: MarketAnalysisSnapshot,
    reference_snapshots: Sequence[MarketAnalysisSnapshot] = (),
) -> SegmentContext:
    """从主周期结构窗口与快照构造箱体结构；没有可用窗口时只留一条 `insufficient_structure`。"""
    atr = plan_atr(technical_facts)
    primary = primary_window(technical_facts.multi_window_structure)
    if primary is None or atr is None or atr <= 0:
        return SegmentContext(timeframe=technical_facts.timeframe, notes=["insufficient_structure"])
    lower, upper = prior_reference_box(
        snapshot.candles,
        primary_lower=to_float(primary.support_zone.lower),
        primary_upper=to_float(primary.resistance_zone.upper),
        window=primary.window,
        lookback_bars=SEGMENT_DEPARTURE_MAX_BARS + 1,
    )
    if lower is None or upper is None or upper <= lower:
        return SegmentContext(timeframe=technical_facts.timeframe, notes=["invalid_box"])

    notes: list[str] = []
    width_atr = (upper - lower) / atr
    if width_atr < SEGMENT_MIN_BOX_ATR:
        notes.append("box_narrower_than_one_atr")
    candles = snapshot.candles
    last_close = _last_close(candles)
    location = (
        _location(last_close, lower, upper, SEGMENT_EDGE_ATR * atr)
        if last_close is not None
        else "unknown"
    )
    departure = _departure(candles, lower=lower, upper=upper, atr=atr)
    if departure is None:
        notes.append("no_departure")
    poc_wall_price, vah_price, val_price, high_volume_zones, low_volume_zones = _volume_zones(
        candles, last_close=last_close
    )
    return SegmentContext(
        timeframe=technical_facts.timeframe,
        box=SegmentBox(
            window=primary.window,
            lower=fmt_price(lower),
            upper=fmt_price(upper),
            width_atr=fmt_rr(width_atr),
            touches=_touches(candles[-primary.window :], lower, upper, atr),
        ),
        location=location,
        departure=departure,
        reference_positions=_reference_positions(reference_snapshots),
        poc_wall_price=poc_wall_price,
        vah_price=vah_price,
        val_price=val_price,
        high_volume_zones=high_volume_zones,
        low_volume_zones=low_volume_zones,
        notes=notes,
    )


def _zone_midpoint(raw_range: str) -> float | None:
    parts = raw_range.split("-")
    if len(parts) != 2:
        return None
    low = to_float(parts[0])
    high = to_float(parts[1])
    if low is None or high is None:
        return None
    return (low + high) / 2.0


def _volume_zones(
    candles: Sequence[MarketSnapshotCandle],
    *,
    last_close: float | None = None,
) -> tuple[str | None, str | None, str | None, list[VolumeZoneItem], list[VolumeZoneItem]]:
    if not candles:
        return None, None, None, [], []
    ref_range = reference_range(candles)
    buckets = volume_buckets(candles, ref_range)
    zones = volume_profile_zones(candles, ref_range, precomputed_buckets=buckets)
    levels = volume_profile_levels(candles, ref_range, precomputed_buckets=buckets)
    vah_price = next((item.price for item in levels if item.kind == "vah"), None)
    val_price = next((item.price for item in levels if item.kind == "val"), None)
    high_zones = [
        VolumeZoneItem(
            range=str(item["range"]),
            share_pct=(
                float(item["share_pct"])
                if isinstance(item.get("share_pct"), (int, float))
                and not isinstance(item.get("share_pct"), bool)
                else None
            ),
        )
        for item in zones.high_volume_clusters
        if isinstance(item.get("range"), str) and item["range"]
    ]
    low_zones: list[VolumeZoneItem] = []
    for item in zones.low_volume_zones:
        raw_range = item.get("range")
        if not isinstance(raw_range, str) or not raw_range:
            continue
        if last_close is not None and last_close > 0:
            mid = _zone_midpoint(raw_range)
            if mid is not None and abs(mid - last_close) / last_close > 0.35:
                continue
        low_zones.append(
            VolumeZoneItem(
                range=raw_range,
                density_ratio=(
                    float(item["density_ratio"])
                    if isinstance(item.get("density_ratio"), (int, float))
                    and not isinstance(item.get("density_ratio"), bool)
                    else None
                ),
            )
        )
    return zones.poc_wall_price, vah_price, val_price, high_zones, low_zones


def _last_close(candles: Sequence[MarketSnapshotCandle]) -> float | None:
    return to_float(candles[-1].close) if candles else None


def _location(
    close: float,
    lower: float,
    upper: float,
    edge_tolerance: float,
) -> SegmentLocation:
    if close > upper:
        return "above"
    if close < lower:
        return "below"
    if abs(close - upper) <= edge_tolerance:
        return "at_upper_edge"
    if abs(close - lower) <= edge_tolerance:
        return "at_lower_edge"
    return "inside"


def _touches(
    candles: Sequence[MarketSnapshotCandle],
    lower: float,
    upper: float,
    atr: float,
) -> int:
    """窗口内有多少根 K 线的高低区间与上下带边容差带真实相交（同一根碰两边只算一根）。"""
    tolerance = SEGMENT_TOUCH_ATR * atr
    count = 0
    for candle in candles:
        high = to_float(candle.high)
        low = to_float(candle.low)
        if high is None or low is None or high < low:
            continue
        touched_upper = low <= upper + tolerance and high >= upper - tolerance
        touched_lower = low <= lower + tolerance and high >= lower - tolerance
        if touched_upper or touched_lower:
            count += 1
    return count


def _departure(
    candles: Sequence[MarketSnapshotCandle],
    *,
    lower: float,
    upper: float,
    atr: float,
) -> SegmentDeparture | None:
    start = max(len(candles) - SEGMENT_DEPARTURE_MAX_BARS, 0)
    index: int | None = None
    direction: TradeDirection | None = None
    # 找**从内到外的那一次穿越**，不是"最近一根还在外面"：回抽那根通常仍收在边外，
    # 按后者会把回抽当成新的离开，于是 `bars` 永远从回抽那根起算。
    for cursor in range(start, len(candles)):
        close = to_float(candles[cursor].close)
        if close is None:
            continue
        beyond_up = close > upper
        beyond_down = close < lower
        if not (beyond_up or beyond_down):
            continue
        previous = to_float(candles[cursor - 1].close) if cursor > 0 else None
        crossed = (
            cursor == start
            or previous is None
            or (beyond_up and previous <= upper)
            or (beyond_down and previous >= lower)
        )
        if crossed:
            index = cursor
            direction = "long" if beyond_up else "short"
    if index is None or direction is None:
        return None
    extreme = _extreme(candles, index, direction)
    edge = upper if direction == "long" else lower
    multiple = None
    if extreme is not None:
        distance = extreme - edge if direction == "long" else edge - extreme
        multiple = distance / atr
    last_close = _last_close(candles)
    close_beyond = last_close is not None and (
        last_close > upper if direction == "long" else last_close < lower
    )
    retest, retest_bars = _retest(
        candles, index=index, direction=direction, lower=lower, upper=upper
    )
    return SegmentDeparture(
        direction=direction,
        bars=len(candles) - 1 - index,
        atr_multiple=fmt_rr(multiple) if multiple is not None else None,
        extreme=fmt_price(extreme) if extreme is not None else None,
        close_beyond=close_beyond,
        retest=retest,
        retest_bars=retest_bars,
    )


def _extreme(
    candles: Sequence[MarketSnapshotCandle],
    start: int,
    direction: TradeDirection,
) -> float | None:
    values: list[float] = []
    for candle in candles[start:]:
        value = to_float(candle.high if direction == "long" else candle.low)
        if value is not None:
            values.append(value)
    if not values:
        return None
    return max(values) if direction == "long" else min(values)


def _retest(
    candles: Sequence[MarketSnapshotCandle],
    *,
    index: int,
    direction: TradeDirection,
    lower: float,
    upper: float,
) -> tuple[DepartureRetest, int | None]:
    """离开之后回抽到带边：收盘守住 → `held`，收盘收回箱内 → `failed`，没回抽 → `none`。

    收回箱内的收盘优先于"曾经守住"：最后一次发生的事才是当前状态。
    """
    state: DepartureRetest = "none"
    bars: int | None = None
    for cursor in range(index + 1, len(candles)):
        close = to_float(candles[cursor].close)
        low = to_float(candles[cursor].low)
        high = to_float(candles[cursor].high)
        if close is None:
            continue
        if direction == "long" and close < upper:
            return "failed", len(candles) - 1 - cursor
        if direction == "short" and close > lower:
            return "failed", len(candles) - 1 - cursor
        touched = (
            low is not None and low <= upper
            if direction == "long"
            else high is not None and high >= lower
        )
        if touched:
            state = "held"
            bars = len(candles) - 1 - cursor
    return state, bars


def _reference_positions(
    reference_snapshots: Sequence[MarketAnalysisSnapshot],
) -> list[ReferenceTimeframePosition]:
    """参考周期各自在自己的箱体哪一侧——含更低档；它只回答位置，不投票。"""
    items: list[ReferenceTimeframePosition] = []
    for snapshot in reference_snapshots:
        # 箱体取**最后一根之前**的 `SEGMENT_REFERENCE_BARS` 根：收盘必然落在它自己那一根
        # 的 high/low 之间，把当前根算进箱体，"在箱外"就永远不成立。
        history = snapshot.candles[:-1][-SEGMENT_REFERENCE_BARS:]
        bounds = _box_bounds(history)
        close = _last_close(snapshot.candles)
        if bounds is None or close is None:
            items.append(
                ReferenceTimeframePosition(timeframe=snapshot.timeframe, location="unknown")
            )
            continue
        lower, upper = bounds
        # 参考周期没有自己的 ATR：用它自己的箱体宽度当尺度，只回答"在哪一侧"。
        items.append(
            ReferenceTimeframePosition(
                timeframe=snapshot.timeframe,
                location=_location(close, lower, upper, (upper - lower) * 0.1),
            )
        )
    return items


def _box_bounds(
    candles: Sequence[MarketSnapshotCandle],
) -> tuple[float, float] | None:
    highs: list[float] = []
    lows: list[float] = []
    for candle in candles:
        high = to_float(candle.high)
        low = to_float(candle.low)
        if high is not None:
            highs.append(high)
        if low is not None:
            lows.append(low)
    if len(highs) < 2 or len(lows) < 2:
        return None
    lower, upper = min(lows), max(highs)
    if upper <= lower:
        return None
    return lower, upper
