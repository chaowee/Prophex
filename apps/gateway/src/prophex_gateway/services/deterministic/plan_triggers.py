"""条件单的触发状态：从最近 K 线读，不从文案猜。

`breakout_retest` 与 `failure_reversal` 的触发条件只写在 `rationale` 字符串里，
`RETEST_MAX_BARS` / `FAILURE_MAX_BARS` 没有任何消费者——报告永远说"等待"，读者
也无法知道突破有没有发生、回抽有没有守住。这里把两套条件读成四态：

- `waiting`：条件还没发生（或只发生了一半，还在等确认）；
- `triggered`：确认那一步已经发生，同时给出真实的回抽/失败极值（作止损）；
- `failed`：前提已被推翻（突破跌回区间 / 跌破没有收回）；
- `missed`：突破发生了，但观察窗内没有回抽。

全是纯函数，只吃 `MarketSnapshotCandle` 的 high/low/close；没有快照就不调用
（那一格是 `None`，表示"没评估"，不是"在等待"）。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from prophex_gateway.contracts.generated import (
    PlanTriggerState,
    TradeDirection,
)
from prophex_gateway.models.technical import MarketSnapshotCandle
from prophex_gateway.services.deterministic.constants import (
    BREAKOUT_CONFIRMATION_ATR,
    FAILURE_MAX_BARS,
    RETEST_MAX_BARS,
)
from prophex_gateway.services.deterministic.values import to_float

_Extreme = Literal["low", "high"]


@dataclass(frozen=True)
class TriggerEvaluation:
    """一次触发判定的结论：状态 + 触发价 + 确认那一步的极值（止损用）。"""

    state: PlanTriggerState
    trigger_price: float
    extreme: float | None = None
    bars_since: int | None = None


def evaluate_breakout_retest(
    candles: Sequence[MarketSnapshotCandle],
    *,
    direction: TradeDirection,
    edge: float,
    atr: float,
    max_bars: int = RETEST_MAX_BARS,
) -> TriggerEvaluation:
    """收盘越过边界后，影线回抽到边界而收盘守住 → `triggered`；回抽窗内收回区间 → `failed`。"""
    trigger = edge + BREAKOUT_CONFIRMATION_ATR * atr * (1 if direction == "long" else -1)
    if not candles:
        return TriggerEvaluation(state="waiting", trigger_price=trigger)
    # 观察窗 = 突破根 + 它之后的 `max_bars` 根；更早的突破属于上一个设置，不在这里判。
    start = max(len(candles) - max_bars - 1, 0)
    breakout_index: int | None = None
    in_breakout = False
    # 找**从内到外的那一次穿越**，不是"最近一根还在边界外的收盘"：只要收盘仍守在边界外侧（含落在
    # `[edge, trigger]` 确认带内的回抽 K 线），后续再次收高于 `trigger` 仍属同一次突破，不覆盖起点。
    for index in range(start, len(candles)):
        close = to_float(candles[index].close)
        if close is None:
            continue
        if (direction == "long" and close < edge) or (direction == "short" and close > edge):
            in_breakout = False
            continue
        beyond = close > trigger if direction == "long" else close < trigger
        if not beyond or in_breakout:
            continue
        previous = to_float(candles[index - 1].close) if index > 0 else None
        crossed = (
            index == start
            or previous is None
            or (previous <= trigger if direction == "long" else previous >= trigger)
        )
        if crossed:
            breakout_index = index
            in_breakout = True
    if breakout_index is None:
        return TriggerEvaluation(state="waiting", trigger_price=trigger)

    first_retest_index: int | None = None
    for index in range(breakout_index + 1, len(candles)):
        close = to_float(candles[index].close)
        low = to_float(candles[index].low)
        high = to_float(candles[index].high)
        if close is None or low is None or high is None:
            continue
        # 收盘回到边界内侧，说明这次突破在整个观察窗内没有守住（即使先前某根影线曾回抽守住）。
        if (direction == "long" and close < edge) or (direction == "short" and close > edge):
            return TriggerEvaluation(
                state="failed",
                trigger_price=trigger,
                bars_since=index - breakout_index,
            )
        touched = low <= edge if direction == "long" else high >= edge
        if touched and first_retest_index is None:
            first_retest_index = index

    if first_retest_index is not None:
        extreme = _extreme(
            candles,
            breakout_index,
            len(candles) - 1,
            direction="low" if direction == "long" else "high",
        )
        return TriggerEvaluation(
            state="triggered",
            trigger_price=trigger,
            extreme=extreme,
            bars_since=first_retest_index - breakout_index,
        )

    bars_since = len(candles) - 1 - breakout_index
    return TriggerEvaluation(
        state="missed" if bars_since >= max_bars else "awaiting_retest",
        trigger_price=trigger,
        bars_since=bars_since,
    )


def evaluate_failure_reversal(
    candles: Sequence[MarketSnapshotCandle],
    *,
    direction: TradeDirection,
    edge: float,
    atr: float,
    max_bars: int = FAILURE_MAX_BARS,
) -> TriggerEvaluation:
    """越过边界后在同一观察窗内收回 → `triggered`；窗口走完仍没收 → `failed`。"""
    trigger = edge - BREAKOUT_CONFIRMATION_ATR * atr * (1 if direction == "long" else -1)
    if not candles:
        return TriggerEvaluation(state="waiting", trigger_price=trigger)
    start = max(len(candles) - max_bars, 0)

    def breached(index: int) -> bool:
        low = to_float(candles[index].low)
        high = to_float(candles[index].high)
        return (
            low is not None and low < trigger
            if direction == "long"
            else high is not None and high > trigger
        )

    breach_index: int | None = None
    for index in range(len(candles) - 1, start - 1, -1):
        if breached(index):
            breach_index = index
            break
    if breach_index is None:
        return TriggerEvaluation(state="waiting", trigger_price=trigger)

    def still_outside(index: int) -> bool:
        close = to_float(candles[index].close)
        if close is None:
            return False
        return close < edge if direction == "long" else close > edge

    # 一次"离开"是连续的一段：回退越过所有连续仍收在边界外侧的 K 线（中间某根虽未再次刺穿触发价、但仍收在
    # 边界外侧时同样属于同一次离开），再定位这段内最早刺穿触发价的那一根；遇到上一根已收回的 K 线即停，
    # 不把上一次已结束的离开合并进来。
    first_outside = breach_index
    while first_outside > 0 and still_outside(first_outside - 1):
        first_outside -= 1
    for candidate_index in range(first_outside, breach_index + 1):
        if breached(candidate_index):
            breach_index = candidate_index
            break

    for index in range(breach_index, len(candles)):
        close = to_float(candles[index].close)
        if close is None:
            continue
        reclaimed = close > edge if direction == "long" else close < edge
        if reclaimed:
            extreme = _extreme(
                candles,
                breach_index,
                index,
                direction="low" if direction == "long" else "high",
            )
            for post_index in range(index + 1, len(candles)):
                post_close = to_float(candles[post_index].close)
                post_low = to_float(candles[post_index].low)
                post_high = to_float(candles[post_index].high)
                closed_outside = post_close is not None and (
                    post_close < edge if direction == "long" else post_close > edge
                )
                pierced_extreme = extreme is not None and (
                    (post_low is not None and post_low < extreme)
                    if direction == "long"
                    else (post_high is not None and post_high > extreme)
                )
                if closed_outside or pierced_extreme:
                    return TriggerEvaluation(
                        state="failed",
                        trigger_price=trigger,
                        bars_since=post_index - breach_index,
                    )
            return TriggerEvaluation(
                state="triggered",
                trigger_price=trigger,
                extreme=extreme,
                bars_since=index - breach_index,
            )
        if index - breach_index >= max_bars:
            return TriggerEvaluation(
                state="failed",
                trigger_price=trigger,
                bars_since=index - breach_index,
            )
    return TriggerEvaluation(
        state="waiting",
        trigger_price=trigger,
        bars_since=len(candles) - 1 - breach_index,
    )


def _extreme(
    candles: Sequence[MarketSnapshotCandle],
    start: int,
    end: int,
    *,
    direction: _Extreme,
) -> float | None:
    """一段 K 线里的最低 low / 最高 high；取不到数就 `None`（不编一个）。"""
    values: list[float] = []
    for index in range(start, end + 1):
        candle = candles[index]
        value = to_float(candle.low if direction == "low" else candle.high)
        if value is not None:
            values.append(value)
    if not values:
        return None
    return min(values) if direction == "low" else max(values)
