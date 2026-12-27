"""末根 K 线形态组合的判定函数（`SIGNAL_NAMES` 九条）。

这九条是 `TechnicalFacts.candle_signals` 的客观布尔读数，按周期进入 `market_facts.backgrounds`
供分析使用。判据只用当前根与前一根（"两根比出来"的那几条才读前一根），不引入滚动均值基准：
长影线以「影线 ≥ 实体 × 1.5」为门槛（实体为 0 时改用整根范围的一半），
收近高低按整根范围的 15%，吞没要求实体真盖住且方向相反，十字用严格的开收相等。
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from prophex_gateway.contracts.generated import (
    CandleSignalName,
)
from prophex_gateway.models.technical import MarketSnapshotCandle
from prophex_gateway.services.infra.price_metrics import finite_price

#: 九条末根形态的名字，**顺序即产出顺序**（`TechnicalAnalysisService._candle_signals` 照它发）。
SIGNAL_NAMES: Final[tuple[CandleSignalName, ...]] = (
    "inside_bar",
    "outside_bar",
    "long_upper_wick",
    "long_lower_wick",
    "close_near_high",
    "close_near_low",
    "bullish_engulfing",
    "bearish_engulfing",
    "doji",
)


def candle_signals_at(
    candles: Sequence[MarketSnapshotCandle], index: int
) -> dict[CandleSignalName, bool]:
    """九条末根形态在任意下标上的判定。

    只有一根可用时 `previous` 回落到它自己，"两根比出来"的判断因此全部沉默而不是自指
    （`doji` / 长影线 / 收近高低那几条只问一根，照旧会亮）。下标越界或价格解析不出一律沉默：
    那是"判不出来"，不是"判出来是假"。
    """
    blank = dict.fromkeys(SIGNAL_NAMES, False)
    if not 0 <= index < len(candles):
        return blank
    latest = _ohlc(candles[index])
    if latest is None:
        return blank
    previous = _ohlc(candles[index - 1]) if index >= 1 else latest
    if previous is None:
        return blank
    latest_open, latest_high, latest_low, latest_close = latest
    previous_open, previous_high, previous_low, previous_close = previous
    body = abs(latest_close - latest_open)
    raw_range = latest_high - latest_low
    total_range = max(raw_range, 1e-9)
    upper_wick = latest_high - max(latest_open, latest_close)
    lower_wick = min(latest_open, latest_close) - latest_low
    # 吞没问的是实体对实体（影线不参与）：当前这根的实体整块盖住前一根的实体。
    body_low, body_high = min(latest_open, latest_close), max(latest_open, latest_close)
    previous_body_low = min(previous_open, previous_close)
    previous_body_high = max(previous_open, previous_close)
    engulfs_previous_body = (
        body_low <= previous_body_low
        and body_high >= previous_body_high
        # 两根实体分毫不差那是"复制了一根"，不是谁吞了谁。
        and (body_low < previous_body_low or body_high > previous_body_high)
    )
    return {
        "inside_bar": latest_high < previous_high and latest_low > previous_low,
        "outside_bar": latest_high > previous_high and latest_low < previous_low,
        # 影线的"长"要和整根的范围比，不能只和实体比：实体为 0（十字，乃至开=高=低=收那种
        # 完全没范围的一根）时 `upper_wick >= body * 1.5` 恒真，于是每根十字都同时报
        # "长上影"和"长下影"，影线长度为 0 的那根也算；实体非 0 时只按 `wick >= body * 1.5` 判定。
        "long_upper_wick": upper_wick >= body * 1.5
        and (body > 0 or upper_wick >= total_range * 0.5),
        "long_lower_wick": lower_wick >= body * 1.5
        and (body > 0 or lower_wick >= total_range * 0.5),
        "close_near_high": (latest_high - latest_close) / total_range <= 0.15,
        "close_near_low": (latest_close - latest_low) / total_range <= 0.15,
        "bullish_engulfing": previous_close < previous_open
        and latest_close > latest_open
        and engulfs_previous_body,
        "bearish_engulfing": previous_close > previous_open
        and latest_close < latest_open
        and engulfs_previous_body,
        # 十字星：有真实高低振幅且实体不超过整根振幅的 3%，兼容高价合约微小数开收价差。
        "doji": raw_range > 0 and body <= raw_range * 0.03,
    }


def _ohlc(candle: MarketSnapshotCandle) -> tuple[float, float, float, float] | None:
    """一根 K 线的四个有限数；任何一个是 `inf` / `NaN` / 解析不出就是"没有这根的形状"。"""
    open_ = finite_price(candle.open)
    high = finite_price(candle.high)
    low = finite_price(candle.low)
    close = finite_price(candle.close)
    if open_ is None or high is None or low is None or close is None:
        return None
    return (open_, high, low, close)
