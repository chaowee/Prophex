"""价格串到可计算量的共享度量。

这三个函数是分析侧与客观事实侧共用的同一把尺：`finite_price` 决定"这个价格能不能参与算术"，
`price_decimals` / `format_price` 决定"写回去的精度是哪一档"。它们不拥有任何判据，也不读库或时钟。
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from statistics import median

from prophex_gateway.models.technical import MarketSnapshotCandle


def reference_range(candles: Sequence[MarketSnapshotCandle]) -> float:
    """中位 K 线振幅：把绝对价差变成可比量的唯一分母。

    `median` 而非 `mean`：三根大阳线会把均值抬走，而容差要的是"这个市场平常一根 K 线走多少"。
    空序列给 `0.0`，调用方在 0 上各有回落；解析不出价格的根跳过，不把异常抛出去。
    """
    if not candles:
        return 0.0
    amplitudes: list[float] = []
    for candle in candles:
        high = finite_price(candle.high)
        low = finite_price(candle.low)
        if high is None or low is None:
            continue
        amplitudes.append(high - low)
    return float(median(amplitudes)) if amplitudes else 0.0


def finite_price(raw: str | None) -> float | None:
    """K 线价格串 → 有限浮点数；解析不出或不是有限数就是"没有价格"。

    这里的价要进比值与容差乘法，`inf` / `NaN` 会让比例静默变成非有限值；所以解析后必须过
    `isfinite`，而不是只信 `float`。
    """
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def atr_to_price_ratio(atr: float | None, price: float | None) -> float | None:
    """ATR ÷ 价格：跨标的可比的波动读数。

    `atr_pct`（技术事实）与 `volatility_regime`（确定性评估）共用这一处算式。
    价格缺失或为 0 时给 `None`——"算不出比例"不是"波动为 0"。
    """
    if atr is None or price is None or price == 0.0:
        return None
    if not math.isfinite(atr) or not math.isfinite(price):
        return None
    return atr / max(abs(price), 1e-9)


def price_decimals(candles: Sequence[MarketSnapshotCandle]) -> int:
    """K 线价格字符串自己的小数位数——把浮点格式化回同一精度，而不是另发明一位数。"""
    digits = 0
    for candle in candles:
        for value in (candle.open, candle.high, candle.low, candle.close):
            stripped = value.strip()
            if not stripped:
                continue
            try:
                exponent = Decimal(stripped).as_tuple().exponent
            except InvalidOperation:
                continue
            if isinstance(exponent, int) and exponent < 0:
                digits = max(digits, -exponent)
    return digits


def format_price(value: float, decimals: int) -> str:
    """把算出来的浮点写回这根 K 线的精度。"""
    return f"{float(value):.{decimals}f}"


def true_ranges(
    highs: Sequence[float], lows: Sequence[float], closes: Sequence[float]
) -> list[float]:
    """真实波幅：首根取 `high-low`（没有前收盘），其后取三者的最大。"""
    if not highs:
        return []
    result = [highs[0] - lows[0]]
    for index in range(1, len(highs)):
        result.append(
            max(
                highs[index] - lows[index],
                abs(highs[index] - closes[index - 1]),
                abs(lows[index] - closes[index - 1]),
            )
        )
    return result


def wilder_seeded(values: Sequence[float | None], period: int) -> list[float | None]:
    """SMA 种子 + Wilder 递推（α = 1/period）：供技术指标与确定性波动分位共用同一把尺。"""
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    window = [value for value in values[:period] if value is not None]
    if not window:
        return result
    value = sum(window) / len(window)
    result[period - 1] = value
    alpha = 1 / period
    for index in range(period, len(values)):
        raw = values[index]
        if raw is None:
            continue
        value = value * (1 - alpha) + alpha * raw
        result[index] = value
    return result


def wilder_rsi(closes: Sequence[float], period: int) -> list[float | None]:
    """RSI：前 `period` 个涨跌幅均值作种子，其后 Wilder 递推（α = 1/period）。

    技术指标与历史条件基率共用这一处算式；`avg_loss == 0` 按 RSI 上限 100 记。
    """
    n = len(closes)
    result: list[float | None] = [None] * n
    if n <= period:
        return result
    gains: list[float] = []
    losses: list[float] = []
    for index in range(1, period + 1):
        diff = closes[index] - closes[index - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    result[period] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    for index in range(period + 1, n):
        diff = closes[index] - closes[index - 1]
        gain = max(diff, 0.0)
        loss = max(-diff, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        result[index] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    return result


def wilder_atr_series(
    highs: Sequence[float], lows: Sequence[float], closes: Sequence[float], period: int = 14
) -> list[float | None]:
    """ATR：前 `period` 根真实波幅均值作种子，其后 Wilder 递推。"""
    return wilder_seeded(true_ranges(highs, lows, closes), period)
