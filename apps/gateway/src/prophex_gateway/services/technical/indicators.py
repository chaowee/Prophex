from __future__ import annotations

import math
from collections import deque
from typing import Any, Final, Sequence, overload

from prophex_gateway.models.technical import (
    AdxStrength,
    BollingerBandwidthState,
    IndicatorBias,
    IndicatorDirection,
    MacdCrossSignal,
    MacdHistogramState,
    MacdZeroAxis,
    NumericIndicator,
    RsiRegime,
    RsiZone,
)
from prophex_gateway.services.infra.number_format import format_adaptive_number
from prophex_gateway.services.infra.price_metrics import (
    true_ranges,
    wilder_atr_series,
    wilder_seeded,
)
from prophex_gateway.services.technical.indicator_summary_copy import (
    adx_strength_copy,
    bollinger_bandwidth_copy,
    bollinger_position_copy,
    rsi_zone_copy,
)


@overload
def _format_number(value: float, digits: int = 4) -> str: ...


@overload
def _format_number(value: float | None, digits: int = 4) -> str | None: ...


def _format_number(value: float | None, digits: int = 4) -> str | None:
    """传入 `float` 就是 `str`，传入可能为 None 才是 `str | None`——不需要调用方摆兜底值。"""
    return format_adaptive_number(value, min_digits=digits)


def _direction(
    current: float | None, previous: float | None, tolerance: float = 1e-9
) -> IndicatorDirection:
    if (
        current is None
        or previous is None
        or not math.isfinite(current)
        or not math.isfinite(previous)
    ):
        return "flat"
    if current > previous + tolerance:
        return "rising"
    if current < previous - tolerance:
        return "falling"
    return "flat"


def _numeric_indicator(values: Sequence[float | None], digits: int = 4) -> NumericIndicator:
    current = values[-1] if values else None
    previous = values[-2] if len(values) > 1 else None
    formatted_current = _format_number(current, digits)
    return NumericIndicator(
        value=formatted_current,
        previous=_format_number(previous, digits),
        direction=_direction(current, previous),
        available=formatted_current is not None,
    )


def _rolling_extrema(
    highs: Sequence[float], lows: Sequence[float], period: int
) -> tuple[list[float | None], list[float | None]]:
    """单调双端队列 O(N) 计算滚动窗口最高与最低值。"""
    n = max(1, period)
    length = len(highs)
    max_out: list[float | None] = [None] * length
    min_out: list[float | None] = [None] * length
    max_q: deque[int] = deque()
    min_q: deque[int] = deque()
    for idx in range(length):
        h = highs[idx]
        l_ = lows[idx]
        while max_q and highs[max_q[-1]] <= h:
            max_q.pop()
        max_q.append(idx)
        while min_q and lows[min_q[-1]] >= l_:
            min_q.pop()
        min_q.append(idx)
        expired = idx - n
        if max_q[0] <= expired:
            max_q.popleft()
        if min_q[0] <= expired:
            min_q.popleft()
        if idx + 1 >= n:
            max_out[idx] = highs[max_q[0]]
            min_out[idx] = lows[min_q[0]]
    return max_out, min_out


def _sma(values: Sequence[float], period: int) -> list[float | None]:
    n = max(1, period)
    length = len(values)
    if length < n:
        return [None] * length
    result: list[float | None] = [None] * (n - 1)
    running = sum(values[:n])
    result.append(running / n)
    for idx in range(n, length):
        leaving = values[idx - n]
        running += values[idx] - leaving
        if (idx & 255) == 0 or abs(leaving) > abs(running):
            running = sum(values[idx + 1 - n : idx + 1])
        result.append(running / n)
    return result


def _ema(values: list[float], period: int) -> list[float | None]:
    """EMA，**与 pandas-ta / TA-Lib 同一个种子约定**。

    前 `period-1` 根是 `None`（那一段没有"这一根上的 EMA"可谈），第 `period-1` 根的种子＝前
    `period` 根均值，其后逐根递推 α = 2/(period+1)。不足 `period` 根时整条为空——短序列上
    **如实没有这个读数**，而不是把种子往前推出一串像模像样的数。

    为什么种子摆在 `period-1`：从第 0 根就带着 SMA 种子往前推，于是尾部随
    period 增大偏离教科书值（实测 EMA200 末值高 51.59，约 0.058%），而核对面板里那一片
    "预热段越界"也全是它。改完 EMA 四条与 MACD 三条逐根与参照相等。
    """
    if len(values) < period:
        return [None for _ in values]
    alpha = 2 / (period + 1)
    result: list[float | None] = [None] * (period - 1)
    value = sum(values[:period]) / period
    result.append(value)
    for raw in values[period:]:
        value = value * (1 - alpha) + alpha * raw
        result.append(value)
    return result


def _ewm_from_first_valid(values: Sequence[float | None], alpha: float) -> list[float | None]:
    """对一条**已经带前导空值**的序列做指数平滑：`ewm(alpha=alpha, adjust=False)` 那一支。

    参照侧反复用它（`rma`：α=1/period；`ema(macd_line, signal)`：α=2/(signal+1)）。它的口径是
    "第一根有值的**直接取它本身**（不是前 n 根均值），其后逐根递推"；中段的空值原样保留，
    递推跨过它继续（`ewm` 遇 NaN 的行为）。这是**另一支**口径，不要与 `_ema` 的"SMA 种子"混用。
    """
    result: list[float | None] = list(values)
    start = next((index for index, value in enumerate(values) if value is not None), None)
    if start is None:
        return result
    seed = values[start]
    # `start` 的定义就是首个非 None 的下标；这次判空只为把类型收窄，运行路径不会进来。
    if seed is None:
        return result
    value = float(seed)
    result[start] = value
    for index in range(start + 1, len(values)):
        raw = values[index]
        if raw is None:
            result[index] = None
            continue
        value = value * (1 - alpha) + alpha * raw
        result[index] = value
    return result


def _atr(
    highs: list[float], lows: list[float], closes: list[float], period: int = 14
) -> list[float | None]:
    """ATR：委托 `price_metrics.wilder_atr_series`，与确定性波动分位共用同一把 Wilder 尺。"""
    return wilder_atr_series(highs, lows, closes, period)


def _ewm_adjusted(
    values: Sequence[float | None], alpha: float, min_periods: int
) -> list[float | None]:
    """`ewm(alpha=alpha, adjust=True, min_periods=min_periods).mean` 那一支（只有 KDJ 用它）。

    与 Wilder 那支的区别是**归一化**：每一根算的是"以 (1-α) 为权重的加权平均，再除以权重和"，
    而不是 `y = (1-α)·y_prev + α·x`；前几根两者差得出来，其后按 (1-α)^n 收敛到一致。参照侧在
    KDJ 里走的正是这一支——`pd_rma`（`ewm(alpha=1/n, min_periods=n)`）没关 `adjust`，而
    `rma`（ATR/±DM/DX 用的那支）是 `adjust=False`。只有凑够 `min_periods` 个有值的根
    才开始出数，不足的那几根如实为空。
    """
    result: list[float | None] = [None] * len(values)
    numerator = 0.0
    denominator = 0.0
    count = 0
    for index, raw in enumerate(values):
        if raw is None:
            continue
        numerator = numerator * (1 - alpha) + raw
        denominator = denominator * (1 - alpha) + 1.0
        count += 1
        if count >= min_periods:
            result[index] = numerator / denominator
    return result


def _stddev(values: list[float], ddof: int = 0) -> float:
    if not values:
        return 0.0
    divisor = len(values) - ddof
    if divisor <= 0:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / divisor
    return math.sqrt(variance)


def _rolling_std(values: Sequence[float], period: int, ddof: int = 0) -> list[float | None]:
    n = max(1, period)
    length = len(values)
    divisor = n - ddof
    if length < n:
        return [None] * length
    if divisor <= 0:
        return [None] * (n - 1) + [0.0] * (length - n + 1)
    result: list[float | None] = [None] * (n - 1)
    # 平移均值基准以消除大价格下的浮点抵消误差，并每 256 根重锚保持 O(N) 精度。
    anchor = values[0]
    sum_u = 0.0
    sum_u2 = 0.0
    for idx in range(n):
        u = values[idx] - anchor
        sum_u += u
        sum_u2 += u * u
    var = (sum_u2 - (sum_u * sum_u) / n) / divisor
    result.append(math.sqrt(var) if var > 0.0 else 0.0)
    for idx in range(n, length):
        u_old = values[idx - n] - anchor
        need_reanchor = (idx & 255) == 0
        if not need_reanchor:
            u_new = values[idx] - anchor
            sum_u += u_new - u_old
            sum_u2 += u_new * u_new - u_old * u_old
            if sum_u2 < 0.0 or u_old * u_old > sum_u2:
                need_reanchor = True
        if need_reanchor:
            anchor = values[idx]
            sum_u = 0.0
            sum_u2 = 0.0
            for j in range(idx + 1 - n, idx + 1):
                u = values[j] - anchor
                sum_u += u
                sum_u2 += u * u
        var = (sum_u2 - (sum_u * sum_u) / n) / divisor
        result.append(math.sqrt(var) if var > 0.0 else 0.0)
    return result


RSI_PERIOD: Final = 14
"""RSI 的口径，同时是 `_rsi_zone` 那句 "RSI(14)" 的唯一来源——句子与算法不许各自记一个数。

刻意**不**与 `_atr` / `_adx` 的默认 14 并成一份常量：那是三个各自独立的口径，合并的后果是
"改了 ATR 的周期，RSI 的文案跟着一起说谎"。
"""


def _rsi(values: list[float], period: int = RSI_PERIOD) -> list[float | None]:
    if len(values) < 2:
        return [None for _ in values]
    gains = [0.0]
    losses = [0.0]
    for index in range(1, len(values)):
        change = values[index] - values[index - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))
    result: list[float | None] = [None] * len(values)
    avg_gain = sum(gains[1 : period + 1]) / period
    avg_loss = sum(losses[1 : period + 1]) / period
    if len(values) > period:
        rs = math.inf if avg_loss == 0 else avg_gain / avg_loss
        result[period] = 100 - (100 / (1 + rs))
    for index in range(period + 1, len(values)):
        avg_gain = ((avg_gain * (period - 1)) + gains[index]) / period
        avg_loss = ((avg_loss * (period - 1)) + losses[index]) / period
        rs = math.inf if avg_loss == 0 else avg_gain / avg_loss
        result[index] = 100 - (100 / (1 + rs))
    return result


def _macd(
    values: list[float],
    fast_period: int = 12,
    slow_period: int = 26,
    signal_period: int = 9,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """MACD 三条：EMA(fast) − EMA(slow)，signal 是它的 EMA(signal)。

    参照侧对 signal 的做法是**先把 macd 线的前导空值切掉、再对切完的那条求 EMA**（pandas-ta 的
    `macd_fvi`），所以那条走的是 `_ema` 的"SMA 种子"口径（种子＝切完后前 signal 根的均值，落在
    macd 线第 signal 根有值的位上），而不是带前导空值那支的 `ewm` 口径。
    """
    ema_fast = _ema(values, fast_period)
    ema_slow = _ema(values, slow_period)
    macd_line = [
        None if fast is None or slow is None else fast - slow
        for fast, slow in zip(ema_fast, ema_slow, strict=True)
    ]
    start = next((index for index, value in enumerate(macd_line) if value is not None), None)
    signal_line: list[float | None] = [None] * len(macd_line)
    if start is not None:
        signal_line[start:] = _ema(
            [value for value in macd_line[start:] if value is not None], signal_period
        )
    histogram = [
        None if macd is None or signal is None else macd - signal
        for macd, signal in zip(macd_line, signal_line, strict=True)
    ]
    return macd_line, signal_line, histogram


def _adx(
    highs: list[float], lows: list[float], closes: list[float], period: int = 14
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """ADX 与 ±DI，按**参照侧那条构造**。

    参照侧（pandas-ta 的 `adx`，默认 `tvmode=False`）不是"TR 与 ±DM 先求和再衰减"那一支，而是：
    内部 ATR 把**第一根 TR 当空值**（`prenan=True`）走 SMA 种子，±DM 与 DX 各走一遍
    `rma`（α = 1/period，从第一根有值的起算），±DI = 100/ATR × 平滑后的 DM。

    两支的**尾值等价**（同一个 1/period 递推），差的只有种子——那正是核对面板里那几十根
    "预热越界"的来源。改完三条与参照逐根相等，且 DX/ADX 从第 `period-1` 根起就有值
    （从第 `2×period-1` 根才有，前一段如实为空）。
    """
    if len(highs) < 2:
        empty: list[float | None] = [None for _ in highs]
        return empty, empty, empty
    tr_values = true_ranges(highs, lows, closes)
    # 参照侧在 ADX 内部取 ATR 时用 `prenan=True`：第一根 TR 视为空值（那一根没有前收盘可谈）。
    atr_series = wilder_seeded([None, *tr_values[1:]], period)
    k_values = [None if atr is None or atr == 0 else 100 / atr for atr in atr_series]
    plus_dm: list[float | None] = [None]
    minus_dm: list[float | None] = [None]
    for index in range(1, len(highs)):
        up_move = highs[index] - highs[index - 1]
        down_move = lows[index - 1] - lows[index]
        plus_dm.append(up_move if up_move > down_move and up_move > 0 else 0.0)
        minus_dm.append(down_move if down_move > up_move and down_move > 0 else 0.0)
    plus_smoothed = _ewm_from_first_valid(plus_dm, 1 / period)
    minus_smoothed = _ewm_from_first_valid(minus_dm, 1 / period)
    plus_di_values: list[float | None] = []
    minus_di_values: list[float | None] = []
    dx_values: list[float | None] = []
    for index in range(len(highs)):
        scale = k_values[index]
        plus_raw = plus_smoothed[index]
        minus_raw = minus_smoothed[index]
        if scale is None or plus_raw is None or minus_raw is None:
            plus_di_values.append(None)
            minus_di_values.append(None)
            dx_values.append(None)
            continue
        plus_di = scale * plus_raw
        minus_di = scale * minus_raw
        plus_di_values.append(plus_di)
        minus_di_values.append(minus_di)
        denominator = plus_di + minus_di
        # 两侧都为 0 时那一根没有方向可言：如实留空（参照侧在这里是 NaN，`ewm` 会跳过它），
        # 而不是补一个 0 去参与平滑。
        dx_values.append(None if denominator == 0 else abs(plus_di - minus_di) / denominator * 100)
    adx_values = _ewm_from_first_valid(dx_values, 1 / period)
    return adx_values, plus_di_values, minus_di_values


def _dmi(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    period: int = 14,
    adxr_period: int = 6,
) -> tuple[list[float | None], list[float | None], list[float | None], list[float | None]]:
    """DMI 四线：`(pdi, mdi, adx, adxr)`，前三条复用 `_adx`，`adxr` 为相距 `adxr_period` 根的均值。"""
    adx_values, plus_di_values, minus_di_values = _adx(highs, lows, closes, period)
    adxr_values: list[float | None] = []
    for index, cur in enumerate(adx_values):
        if index < adxr_period or cur is None:
            adxr_values.append(None)
            continue
        prior = adx_values[index - adxr_period]
        adxr_values.append(None if prior is None else (cur + prior) / 2.0)
    return plus_di_values, minus_di_values, adx_values, adxr_values


def _cci(
    highs: list[float], lows: list[float], closes: list[float], period: int = 20
) -> list[float | None]:
    typical_prices = [
        (high + low + close) / 3 for high, low, close in zip(highs, lows, closes, strict=True)
    ]
    sma_values = _sma(typical_prices, period)
    result: list[float | None] = []
    for index, typical_price in enumerate(typical_prices):
        sma_value = sma_values[index]
        if sma_value is None:
            result.append(None)
            continue
        window = typical_prices[index + 1 - period : index + 1]
        mean_deviation = sum(abs(value - sma_value) for value in window) / period
        if mean_deviation == 0:
            result.append(0.0)
            continue
        result.append((typical_price - sma_value) / (0.015 * mean_deviation))
    return result


def _kdj(
    highs: list[float],
    lows: list[float],
    closes: list[float],
    period: int = 9,
    signal: int = 3,
    d_signal: int | None = None,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    """KDJ，前后端共用同一条归一化指数加权平滑。

    RSV 只在满窗口的根上算得出（前 `period-1` 根为空）；K 与 D 分别按 `signal`（m1）与
    `d_signal`（m2，缺省等于 m1）做 `ewm_adjusted` 平滑，J = 3K − 2D。
    """
    m1 = max(1, signal)
    m2 = max(1, signal if d_signal is None else d_signal)
    highs_n, lows_n = _rolling_extrema(highs, lows, period)
    rsv_values: list[float | None] = []
    for index, close in enumerate(closes):
        high_n = highs_n[index]
        low_n = lows_n[index]
        if high_n is None or low_n is None:
            rsv_values.append(None)
        elif high_n == low_n:
            rsv_values.append(0.0)
        else:
            rsv_values.append((close - low_n) / (high_n - low_n) * 100)
    k_values = _ewm_adjusted(rsv_values, 1 / m1, m1)
    d_values = _ewm_adjusted(k_values, 1 / m2, m2)
    j_values = [
        None if k is None or d is None else 3 * k - 2 * d
        for k, d in zip(k_values, d_values, strict=True)
    ]
    return k_values, d_values, j_values


def _obv(closes: list[float], volumes: list[float]) -> list[float]:
    if not closes:
        return []
    result: list[float] = [0.0]
    for index in range(1, len(closes)):
        if closes[index] > closes[index - 1]:
            result.append(result[-1] + volumes[index])
        elif closes[index] < closes[index - 1]:
            result.append(result[-1] - volumes[index])
        else:
            result.append(result[-1])
    return result


def _macd_zero_axis(value: float | None, tolerance: float = 1e-9) -> MacdZeroAxis:
    if value is None or not math.isfinite(value):
        return "unknown"
    if abs(value) <= tolerance:
        return "at_zero"
    if value > 0:
        return "above_zero"
    return "below_zero"


def _macd_cross_signal(
    current_line: float | None,
    previous_line: float | None,
    current_signal: float | None,
    previous_signal: float | None,
    tolerance: float = 1e-9,
) -> MacdCrossSignal:
    if (
        current_line is None
        or previous_line is None
        or current_signal is None
        or previous_signal is None
    ):
        return "unknown"
    previous_diff = previous_line - previous_signal
    current_diff = current_line - current_signal
    if previous_diff <= tolerance and current_diff > tolerance:
        return "bullish_cross"
    if previous_diff >= -tolerance and current_diff < -tolerance:
        return "bearish_cross"
    return "none"


def _macd_histogram_state(
    current: float | None,
    previous: float | None,
    tolerance: float = 1e-9,
) -> MacdHistogramState:
    if current is None or previous is None:
        return "unknown"
    if abs(current - previous) <= tolerance:
        return "flat"
    if abs(current) > abs(previous):
        return "expanding"
    return "contracting"


def _rsi_zone(
    value: float | None,
    period: int = RSI_PERIOD,
    *,
    output_language: str = "zh-CN",
) -> tuple[RsiZone, str]:
    """RSI 是动量指标，高=多头动能强劲，低=空头动能强劲，但表征动量非方向（极高/极低可维持不必然反转）。

    返回 `(口径, 文案)`。文案比口径细：`overbought` 含 ≥70 与 ≥80 两句、`oversold` 含 ≤30 与 ≤20 两句——
    **分档只影响给模型看的那句话，不影响任何判定**，所以合并进同一档是有意的。

    句子里带上周期（`RSI(14)`）是因为**图上那条 RSI 是用户配置的 6/12/24**：不带周期时，
    "RSI 72" 在两端各说一件事，而报告会引用报告里那个数。
    """
    if value is None or not math.isfinite(value):
        return "unknown", "unknown"
    zone: RsiZone = (
        "overbought"
        if value >= 70
        else "oversold"
        if value <= 30
        else "upper_neutral"
        if value >= 60
        else "lower_neutral"
        if value <= 40
        else "mid_neutral"
    )
    return zone, rsi_zone_copy(value, period, output_language)


def _rsi_regime(value: float | None) -> RsiRegime:
    if value is None or not math.isfinite(value):
        return "unknown"
    if value >= 60:
        return "bull_range"
    if value <= 40:
        return "bear_range"
    return "neutral_range"


def _adx_strength(
    value: float | None, *, output_language: str = "zh-CN"
) -> tuple[AdxStrength, str]:
    """ADX 衡量趋势强度(非方向)：极低=盘整，高=强趋势。ADX拐头仅表示趋势减速，不等于反转。

    返回 `(口径, 文案)`；40-60 与 ≥60 两句都算 `very_strong`（分档只影响文案，判定口径是四档）。
    """
    if value is None or not math.isfinite(value):
        return "unknown", "unknown"
    strength: AdxStrength = (
        "range_like"
        if value < 20
        else "building"
        if value < 25
        else "strong"
        if value < 40
        else "very_strong"
    )
    return strength, adx_strength_copy(value, output_language)


def _adx_trend_bias(
    plus_di: float | None,
    minus_di: float | None,
    tolerance: float = 1e-9,
) -> IndicatorBias:
    if (
        plus_di is None
        or minus_di is None
        or not math.isfinite(plus_di)
        or not math.isfinite(minus_di)
    ):
        return "unknown"
    if plus_di > minus_di + tolerance:
        return "bullish"
    if minus_di > plus_di + tolerance:
        return "bearish"
    return "neutral"


def _bollinger_bandwidth_state(
    current_upper: float | None,
    current_lower: float | None,
    current_mid: float | None,
    previous_upper: float | None,
    previous_lower: float | None,
    previous_mid: float | None,
    *,
    output_language: str = "zh-CN",
) -> tuple[BollingerBandwidthState, str, float | None]:
    """布林带带宽反映波动率：收缩=积蓄能量(突破前兆)，扩张=趋势加速。"""
    if (
        current_upper is None
        or current_lower is None
        or current_mid is None
        or previous_upper is None
        or previous_lower is None
        or previous_mid is None
    ):
        return "unknown", "unknown", None
    current_width = (current_upper - current_lower) / max(abs(current_mid), 1e-9)
    previous_width = (previous_upper - previous_lower) / max(abs(previous_mid), 1e-9)
    state: BollingerBandwidthState = (
        "squeeze"
        if current_width < 0.04
        else "contracting"
        if current_width < previous_width * 0.9
        else "expanding"
        if current_width > previous_width * 1.1
        else "normal"
    )
    return state, bollinger_bandwidth_copy(state, output_language), current_width


def _bollinger_price_position(
    price: Any,
    upper: Any,
    lower: Any,
    mid: Any,
    *,
    output_language: str = "zh-CN",
) -> str:
    """布林带价格位置：突破轨≠反转(强趋势中可沿轨行走)，中轨为支撑/阻力分界。"""
    if None in {price, upper, lower, mid}:
        return "unknown"
    pos = (
        "above_upper"
        if price > upper
        else "below_lower"
        if price < lower
        else "upper_half"
        if price > mid
        else "lower_half"
        if price < mid
        else "at_mid"
    )
    return bollinger_position_copy(pos, output_language)
