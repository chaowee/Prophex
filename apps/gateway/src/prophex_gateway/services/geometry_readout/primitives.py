"""几何读数的共享骨头：锚点与快照的读法、bar index 映射、各族共用的算术。

口径一致：

- **价格全程 `Decimal`**：锚点价格、斜率、线价都不走浮点；百分比只在 JSON 边界取两位。
- **时间用 bar index**：锚点时间是 K 线开盘时刻，映射到"不晚于它的最后一根"；缺根/跨周期时
  不拿墙钟时间插值。15 分钟上画的点映射到包含它的 1 天 bar，是这条口径的直接结果。
- **未来锚点按时间间隔投影**：只投最后一根已收盘 K 之后的锚点，且要求快照连续、
  不超过一个分析窗口；过去的窗口外锚点仍是越界。投影读数必须带 `projected` 标记。
- **同 bar 锚点用时间空间**：两锚点落在同一根分析 bar 但时间不同，斜率按
  `(price2-price1)/((time2-time1)/interval)` 算，标 `time_span_collapsed`；时间相同才是
  真正无定义。
- **读不出就说读不出**：整条读数不成立时由调用方保留 `values={}` + `unavailable_reason`；
  单个字段因零输入无定义时由该零值本身解释，不编一个看起来像结论的数。
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, Overflow
from typing import Any, Final, Literal

from prophex_gateway.models.chart_objects import REQUIRED_ASSET_ANCHOR_COUNTS
from prophex_gateway.models.technical import (
    REQUIRED_ANALYSIS_BARS as ANALYSIS_WINDOW_BARS,
)
from prophex_gateway.models.technical import (
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
)
from prophex_gateway.services.infra.price_decimal import decimal_quantum, finite_decimal, pct_value
from prophex_gateway.services.market_store.coverage import TIMEFRAME_MS

PriceScale = Literal["linear", "log"]
SLOPE_QUANTUM: Final = Decimal("0.00000001")
#: 未来锚点最多投影一个分析窗口；再远就不是"把线画到右边"，而是另一个市场阶段。
MAX_PROJECTION_BARS: Final = ANALYSIS_WINDOW_BARS


@dataclass(frozen=True)
class Anchor:
    time: datetime | None
    price: Decimal
    index: int | None
    #: 未来锚点保留分数 bar 坐标，避免整除截断导致外推斜率失真；窗口内锚点为 None（退回 `index`）。
    exact_index: Decimal | None = None
    #: 窗口外的未来锚点按时间间隔投影到 bar index；投影读数的 values 依赖它。
    projected: bool = False
    #: 投影失败的具体原因（`projection_limit_exceeded` / `non_contiguous_snapshot`）；
    #: 过去的窗口外锚点保持 None，由 `require_indexed` 归到 `anchor_outside_window`。
    index_reason: str | None = None


@dataclass(frozen=True)
class Bars:
    times: tuple[datetime, ...]
    timeframe: str
    interval_ms: int
    last_close: Decimal
    #: 现价观察的基准：按下分析那一刻冻结的实时价（快照 `live_price`）。None =
    #: 行情源没给实时价——距现价类字段（distance_pct/side/position）省略并带
    #: `NO_BASIS_PRICE`，不拿末根收盘价补位；线价投影等结构语义仍用末根 K。
    current_price: Decimal | None = None
    price_scale: PriceScale = "linear"
    _source_candles: tuple[MarketSnapshotCandle, ...] = field(default=(), repr=False, compare=False)
    _ohlcv_cache: list[
        tuple[
            tuple[Decimal, ...],
            tuple[Decimal, ...],
            tuple[Decimal, ...],
            tuple[Decimal, ...],
        ]
    ] = field(default_factory=list, repr=False, compare=False, hash=False)

    def _ohlcv(
        self,
    ) -> tuple[
        tuple[Decimal, ...],
        tuple[Decimal, ...],
        tuple[Decimal, ...],
        tuple[Decimal, ...],
    ]:
        if self._ohlcv_cache:
            return self._ohlcv_cache[0]
        highs: list[Decimal] = []
        lows: list[Decimal] = []
        closes: list[Decimal] = []
        volumes: list[Decimal] = []
        for candle in self._source_candles:
            high = finite_decimal(candle.high)
            low = finite_decimal(candle.low)
            close = finite_decimal(candle.close)
            vol = finite_decimal(candle.volume)
            if high is None or low is None or close is None:
                highs.clear()
                lows.clear()
                closes.clear()
                volumes.clear()
                break
            highs.append(high)
            lows.append(low)
            closes.append(close)
            volumes.append(vol if vol is not None and vol > 0 else Decimal(0))
        parsed = (tuple(highs), tuple(lows), tuple(closes), tuple(volumes))
        self._ohlcv_cache.append(parsed)
        return parsed

    @property
    def highs(self) -> tuple[Decimal, ...]:
        return self._ohlcv()[0]

    @property
    def lows(self) -> tuple[Decimal, ...]:
        return self._ohlcv()[1]

    @property
    def closes(self) -> tuple[Decimal, ...]:
        return self._ohlcv()[2]

    @property
    def volumes(self) -> tuple[Decimal, ...]:
        return self._ohlcv()[3]

    @property
    def as_of(self) -> str:
        return self.times[-1].isoformat().replace("+00:00", "Z")

    @property
    def as_of_close_time(self) -> datetime:
        """末根已收盘 K 线的收盘边界（左闭右开上界），供子周期锚点域判定与窗口上界共用。"""
        return self.times[-1] + timedelta(milliseconds=self.interval_ms)

    @property
    def last_index(self) -> int:
        return len(self.times) - 1

    @property
    def is_contiguous(self) -> bool:
        """相邻 bar 的间距必须正好一个周期；有洞时不能用时间间隔投影。"""
        interval = timedelta(milliseconds=self.interval_ms)
        return all(
            self.times[index + 1] - self.times[index] == interval
            for index in range(len(self.times) - 1)
        )

    def index_for(self, time: datetime) -> int | None:
        if time < self.times[0] or time >= self.as_of_close_time:
            return None
        index = bisect_right(self.times, time) - 1
        return index if index >= 0 else None

    def projected_index_for(self, time: datetime) -> tuple[int | None, Decimal | None, str | None]:
        """未来锚点的时间间隔 → `(int_index, exact_decimal_index, error_reason)`；只投未来。"""
        if time < self.as_of_close_time:
            return None, None, None
        if not self.is_contiguous:
            return None, None, "non_contiguous_snapshot"
        delta_ms = (time - self.times[-1]) // timedelta(milliseconds=1)
        projected_bars = Decimal(delta_ms) / Decimal(self.interval_ms)
        if projected_bars > Decimal(MAX_PROJECTION_BARS):
            return None, None, "projection_limit_exceeded"
        return (
            self.last_index + int(projected_bars),
            Decimal(self.last_index) + projected_bars,
            None,
        )


@dataclass(frozen=True)
class ReaderFlags:
    #: 两锚点同 bar、按时间空间算斜率；values 里的线价是时间投影。
    time_span_collapsed: bool = False


Reader = Callable[
    [tuple[Anchor, ...], Bars],
    tuple[dict[str, Any], str | None, ReaderFlags],
]


def bars_from_snapshot(
    snapshot: MarketAnalysisSnapshot | None,
    *,
    current_price: str | None = None,
    price_scale: PriceScale = "linear",
) -> Bars | None:
    if snapshot is None or not snapshot.candles:
        return None
    last_close = finite_decimal(snapshot.candles[-1].close)
    interval_ms = TIMEFRAME_MS.get(snapshot.timeframe)
    if last_close is None or interval_ms is None:
        return None
    return Bars(
        times=tuple(candle.ts.astimezone(timezone.utc) for candle in snapshot.candles),
        timeframe=snapshot.timeframe,
        interval_ms=interval_ms,
        last_close=last_close,
        current_price=finite_decimal(current_price),
        price_scale=price_scale,
        _source_candles=tuple(snapshot.candles),
    )


def parse_anchors(
    obj: Mapping[str, Any],
    kind: str,
    bars: Bars,
    *,
    allow_projection: bool = False,
) -> tuple[tuple[Anchor, ...] | None, str | None]:
    """按 kind 的锚点数读价格；时间可读就映射到 bar，读不到只置空，由各族决定是否致命。

    只有时间型读数传 `allow_projection=True`；价格型读数不关心锚点时间，未来/过去
    都不会让它们的 values 失效。
    """
    raw_anchors = obj.get("anchors")
    if (
        not isinstance(raw_anchors, Sequence)
        or isinstance(raw_anchors, (str, bytes))
        or len(raw_anchors) != REQUIRED_ASSET_ANCHOR_COUNTS[kind]
    ):
        return None, "not_enough_anchors"
    anchors: list[Anchor] = []
    for raw in raw_anchors:
        if not isinstance(raw, Mapping):
            return None, "unreadable_anchor"
        price = finite_decimal(raw.get("price"))
        if price is None:
            return None, "unreadable_anchor"
        parsed_time = _parse_time(raw.get("time"))
        index = bars.index_for(parsed_time) if parsed_time is not None else None
        exact_index: Decimal | None = None
        projected = False
        index_reason: str | None = None
        if index is None and parsed_time is not None and allow_projection:
            index, exact_index, index_reason = bars.projected_index_for(parsed_time)
            projected = index is not None
        anchors.append(
            Anchor(
                time=parsed_time,
                price=price,
                index=index,
                exact_index=exact_index,
                projected=projected,
                index_reason=index_reason,
            )
        )
    return tuple(anchors), None


def require_indexed(anchors: Sequence[Anchor]) -> str | None:
    """时间型读数的前置：缺时间是不可读，时间不在窗口里是越界——两者分开说。"""
    for anchor in anchors:
        if anchor.time is None:
            return "unreadable_anchor"
        if anchor.index is None:
            return anchor.index_reason or "anchor_outside_window"
    return None


def index_of(anchor: Anchor) -> int:
    """时间型读数的调用者已先过 `require_indexed`；这里不造一个默认 0。"""
    if anchor.index is None:
        raise ValueError("anchor has no bar index")
    return anchor.index


def coord_of(anchor: Anchor) -> Decimal:
    """锚点的 bar 坐标：未来投影保留分数 bar，窗口内锚点取整数 bar index。"""
    if anchor.exact_index is not None:
        return anchor.exact_index
    return Decimal(index_of(anchor))


def price_coord(price: Decimal, scale: PriceScale = "linear") -> Decimal | None:
    if scale == "log":
        return price.ln() if price > 0 else None
    return price


_MAX_LOG_COORD = Decimal("40")


def coord_to_price(coord: Decimal, scale: PriceScale = "linear") -> Decimal:
    if scale == "log":
        if not coord.is_finite() or abs(coord) > _MAX_LOG_COORD:
            raise InvalidOperation("log_coord_overflow")
        return coord.exp()
    if not coord.is_finite():
        raise InvalidOperation("coord_not_finite")
    return coord


def quantum_for(prices: Sequence[Decimal]) -> Decimal:
    return decimal_quantum(prices)


def slope_between(first: Anchor, second: Anchor, *, scale: PriceScale = "linear") -> Decimal | None:
    y1 = price_coord(first.price, scale)
    y2 = price_coord(second.price, scale)
    if y1 is None or y2 is None:
        return None
    dx = coord_of(second) - coord_of(first)
    if dx == 0:
        return None
    return (y2 - y1) / dx


def slope_per_bar_from_times(
    first: Anchor,
    second: Anchor,
    interval_ms: int,
    *,
    scale: PriceScale = "linear",
) -> Decimal | None:
    """同 bar 两锚点的斜率：bar index 差为 0，但时间差与价格差仍有定义。"""
    if first.time is None or second.time is None:
        return None
    y1 = price_coord(first.price, scale)
    y2 = price_coord(second.price, scale)
    if y1 is None or y2 is None:
        return None
    delta_ms = (second.time - first.time) // timedelta(milliseconds=1)
    if delta_ms == 0:
        return None
    return (y2 - y1) / (Decimal(delta_ms) / Decimal(interval_ms))


def line_at_time(
    anchor: Anchor,
    slope: Decimal,
    time: datetime,
    interval_ms: int,
    quantum: Decimal,
    *,
    scale: PriceScale = "linear",
) -> Decimal:
    """按时间空间外推线价；`slope` 在线性/对数刻度下分别是每根 bar 的价格/对数变化。"""
    if anchor.time is None:
        raise ValueError("anchor has no time")
    y0 = price_coord(anchor.price, scale)
    if y0 is None:
        raise ValueError("non_positive_log_anchor")
    delta_ms = (time - anchor.time) // timedelta(milliseconds=1)
    bars_elapsed = Decimal(delta_ms) / Decimal(interval_ms)
    return quantize(coord_to_price(y0 + slope * bars_elapsed, scale), quantum)


def line_at(
    anchor: Anchor,
    slope: Decimal,
    index: int | Decimal,
    quantum: Decimal,
    *,
    scale: PriceScale = "linear",
) -> Decimal:
    y0 = price_coord(anchor.price, scale)
    if y0 is None:
        raise ValueError("non_positive_log_anchor")
    dx = Decimal(index) - coord_of(anchor)
    return quantize(coord_to_price(y0 + slope * dx, scale), quantum)


def anchor_pair_slope(
    first: Anchor,
    second: Anchor,
    bars: Bars,
) -> tuple[Decimal | None, bool, str | None]:
    """两锚点统一斜率：同 bar 用时间空间（须快照连续），跨 bar 用 bar index。"""
    scale = bars.price_scale
    if scale == "log" and (first.price <= 0 or second.price <= 0):
        return None, False, "non_positive_log_anchor"
    if first.index == second.index and first.exact_index == second.exact_index:
        slope = slope_per_bar_from_times(first, second, bars.interval_ms, scale=scale)
        if slope is None:
            return None, False, "zero_time_span"
        if not bars.is_contiguous:
            return None, False, "non_contiguous_snapshot"
        return slope, True, None
    slope = slope_between(first, second, scale=scale)
    if slope is None:
        return None, False, "zero_time_span"
    return slope, False, None


def price_at_as_of(
    anchor: Anchor,
    slope: Decimal,
    bars: Bars,
    quantum: Decimal,
    collapsed: bool,
) -> Decimal:
    """将斜率线投影至快照末根 `as_of` 的量化价格。"""
    if collapsed:
        return line_at_time(
            anchor, slope, bars.times[-1], bars.interval_ms, quantum, scale=bars.price_scale
        )
    return line_at(anchor, slope, bars.last_index, quantum, scale=bars.price_scale)


def distance_and_side(
    basis: Decimal,
    line_price: Decimal,
    quantum: Decimal,
) -> tuple[float | None, str]:
    difference = basis - line_price
    side = "at" if abs(difference) < quantum / 2 else ("above" if difference > 0 else "below")
    if line_price == 0:
        return None, side
    return pct_value(abs(difference) / abs(line_price) * 100), side


def distance_and_side_from_basis(
    bars: Bars,
    line_price: Decimal,
    quantum: Decimal,
) -> tuple[float | None, str | None]:
    """距现价读数的统一入口：基准取 `Bars.current_price`。

    没有现价基准（快照 `live_price` 缺失）就没有距离与侧向——返回两个 None，
    由调用方决定是省略字段还是带 `NO_BASIS_PRICE`；不拿末根收盘价补位。
    """
    if bars.current_price is None:
        return None, None
    return distance_and_side(bars.current_price, line_price, quantum)


def price_position(basis: Decimal, first: Decimal, second: Decimal) -> str:
    low, high = sorted((first, second))
    if basis < low:
        return "below"
    if basis > high:
        return "above"
    return "inside"


def quantize(value: Decimal, quantum: Decimal) -> Decimal:
    try:
        return value.quantize(quantum, rounding=ROUND_HALF_UP)
    except (InvalidOperation, Overflow):
        raise InvalidOperation("quantize_overflow") from None


def slope_text(value: Decimal) -> str:
    # `str(Decimal("0E-8"))` 是 "0E-8"；斜率要按固定小数位说，零也写成 0.00000000。
    return format(value.quantize(SLOPE_QUANTUM, rounding=ROUND_HALF_UP), "f")


def _parse_time(value: object) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)
