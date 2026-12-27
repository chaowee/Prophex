"""Pure OHLCV fact extraction for deterministic analysis."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import timezone
from typing import Any, Final

from prophex_gateway.contracts.generated import (
    TIMEFRAME_MS,
    IndicatorDirection,
)
from prophex_gateway.localization import localize
from prophex_gateway.models.technical import (
    MarketAnalysisSnapshot,
    MarketSnapshotCandle,
    NumericIndicator,
)
from prophex_gateway.services.deterministic.constants import (
    TAKER_FLOW_BARS,
    TAKER_FLOW_MIN_COVERAGE_BARS,
)
from prophex_gateway.services.infra.number_format import round_adaptive_price
from prophex_gateway.services.infra.pivots import (
    SWING_POINT_LIMIT,
    local_extremes,
    swing_direction,
)
from prophex_gateway.services.infra.price_metrics import (
    finite_price,
    reference_range,
)
from prophex_gateway.services.market.market_formatting import price_is_usable
from prophex_gateway.services.market.market_levels import volume_profile_zones

_SESSION_ELIGIBLE_TIMEFRAMES: Final[frozenset[str]] = frozenset({"15m", "30m", "1h", "2h", "4h"})


def find_swing_points(
    values: list[float | None], valid_indices: list[int], window: int, mode: str
) -> list[dict[str, Any]]:
    """`market_facts` 要的那份形状：极值判断在 `pivots.local_extremes`，这里只做呈现。

    剩下的两件事都是这一层的账，不是算法的：**最近 `SWING_POINT_LIMIT` 个**的上限，与**一位
    小数**的价格。`mode: str` 的宽签名与"未知 mode 返回空"的守卫照留——它被既有测试钉着，
    而这一层没有权利因为调用方写错一个字就让整段 `price_action` 失败。
    """
    direction = swing_direction(mode)
    if direction is None:
        return []
    numeric = numeric_values_by_index(values)
    positions = {index: position for position, index in enumerate(valid_indices)}
    return [
        {
            "price": round_adaptive_price(numeric[index]),
            "index_offset": len(valid_indices) - 1 - positions[index],
        }
        for index in local_extremes(values, valid_indices, window=window, direction=direction)
    ][-SWING_POINT_LIMIT:]


def try_float(value: str | None) -> float | None:
    try:
        return float(value) if value is not None else None
    except (ValueError, TypeError):
        return None


def numeric_values_by_index(values: Sequence[float | None]) -> dict[int, float]:
    return {index: value for index, value in enumerate(values) if value is not None}


def _valid_price_action_indices(
    count: int,
    opens: Mapping[int, float],
    highs: Mapping[int, float],
    lows: Mapping[int, float],
    closes: Mapping[int, float],
    volumes: Mapping[int, float],
) -> list[int]:
    """价格还要"能用"：缺 OHLC 的行存的是字符串 `"0"`，那是可读性占位、不是价格——留在序列里
    `period_low` 就成了 0，下面 `(high - low) / period_low` 当场 `ZeroDivisionError`，
    一次行情读取变 500。成交量可以为 0（清淡时段真没成交），所以只要求解析得出来。"""
    return [
        i
        for i in range(count)
        if i in opens
        and i in highs
        and i in lows
        and i in closes
        and i in volumes
        and price_is_usable(opens[i])
        and price_is_usable(highs[i])
        and price_is_usable(lows[i])
        and price_is_usable(closes[i])
    ]


def _recent_price_changes(closes: Mapping[int, float], valid: Sequence[int]) -> list[float]:
    changes: list[float] = []
    for i in range(len(valid) - 1, max(len(valid) - 11, -1), -1):
        if i == 0:
            break
        current_close = closes[valid[i]]
        previous_close = closes[valid[i - 1]]
        changes.append(round((current_close - previous_close) / abs(previous_close) * 100, 2))
    return changes


def _recent_price_streak(changes: Sequence[float]) -> tuple[str | None, int | None]:
    """streak：末根涨跌四舍五入到 0.00 时**不给方向**——`else "down"` 把
    一根平盘 K 线念成"收阴"，连续根数也是编的。"""
    if not changes or changes[0] == 0:
        return None, None
    direction = "up" if changes[0] > 0 else "down"
    streak = 1
    for change in changes[1:]:
        if (direction == "up" and change > 0) or (direction == "down" and change < 0):
            streak += 1
        else:
            break
    return direction, streak


def _price_action_narrative(
    *,
    language: str,
    candle_count: int,
    period_open: float,
    period_high: float,
    period_low: float,
    period_close: float,
    position_pct: float | None,
    net_change: float,
    up_count: int,
    down_count: int,
    recent_change_count: int,
    streak: int | None,
    streak_dir: str | None,
) -> str:
    """缺格的句子**整句省略**：不把 `None` 或编出来的方向念成一句话。"""
    direction_key = "rose" if net_change > 0 else "fell" if net_change < 0 else "flat"
    direction = localize(f"deterministic.price_action.direction.{direction_key}", language)
    position_clause = (
        localize("deterministic.price_action.position", language, position_pct=position_pct)
        if position_pct is not None
        else ""
    )
    streak_clause = ""
    if streak_dir is not None and streak is not None:
        unit_key = "singular" if streak == 1 else "plural"
        direction_word = "bullish" if streak_dir == "up" else "bearish"
        mark = localize(f"deterministic.price_action.mark.{direction_word}_{unit_key}", language)
        streak_clause = localize(
            "deterministic.price_action.streak", language, streak=streak, mark=mark
        )
    return localize(
        "deterministic.price_action.narrative",
        language,
        candle_count=candle_count,
        period_open=period_open,
        direction=direction,
        period_close=period_close,
        sign="+" if net_change > 0 else "",
        change=net_change,
        period_high=period_high,
        period_low=period_low,
        position_clause=position_clause,
        recent_count=min(10, recent_change_count),
        up_count=up_count,
        down_count=down_count,
        streak_clause=streak_clause,
    )


def build_price_action(
    snapshot: MarketAnalysisSnapshot,
    *,
    output_language: str = "zh-CN",
) -> dict[str, Any]:
    """Build price_action dict: OHLCV snapshots + relative position + swing points + narrative.

    Layer 0 (pure values) + Layer 1 (relative position) + Layer 2 (structure) + Layer 3 (narrative).
    No direction judgment – LLM interprets.
    """
    candles = snapshot.candles
    if not candles:
        return {"available": False}

    # helpers
    _f = try_float

    opens = [_f(c.open) for c in candles]
    highs = [_f(c.high) for c in candles]
    lows = [_f(c.low) for c in candles]
    closes = [_f(c.close) for c in candles]
    volumes = [_f(c.volume) for c in candles]
    numeric_opens = numeric_values_by_index(opens)
    numeric_highs = numeric_values_by_index(highs)
    numeric_lows = numeric_values_by_index(lows)
    numeric_closes = numeric_values_by_index(closes)
    numeric_volumes = numeric_values_by_index(volumes)

    valid = _valid_price_action_indices(
        len(candles), numeric_opens, numeric_highs, numeric_lows, numeric_closes, numeric_volumes
    )
    if len(valid) < 2:
        return {"available": False}

    period_open = numeric_opens[valid[0]]
    period_high = max(numeric_highs[i] for i in valid)
    period_low = min(numeric_lows[i] for i in valid)
    period_close = numeric_closes[valid[-1]]

    # ── Layer 0: recent candles ──
    recent_n = min(5, len(valid))
    recent_candles = [
        {
            "open": round_adaptive_price(numeric_opens[idx]),
            "high": round_adaptive_price(numeric_highs[idx]),
            "low": round_adaptive_price(numeric_lows[idx]),
            "close": round_adaptive_price(numeric_closes[idx]),
            "volume": round(numeric_volumes[idx], 1),
        }
        for idx in valid[-recent_n:]
    ]

    # ── Layer 1: relative position ──
    # 算不出来的格子**给 None**：整窗横平时"区间位置"没有意义，用
    # `max(振幅, 0.01)` 兜出一个 `0.0%`——一个不存在的位置被写成读数。
    range_span = period_high - period_low
    position_pct = (
        round((period_close - period_low) / range_span * 100, 1) if range_span > 0 else None
    )
    range_pct = round(range_span / period_low * 100, 2) if period_low else None
    net_change = round((period_close - period_open) / abs(period_open) * 100, 2)
    if net_change == 0:
        # 四舍五入到 0.00 的涨跌不念方向：`-0.0 >= 0` 会印出"上涨（+-0.0%）"。
        net_change = 0.0

    # recent per-candle changes
    recent_changes = _recent_price_changes(numeric_closes, valid)
    up_count = sum(1 for c in recent_changes if c > 0)
    down_count = sum(1 for c in recent_changes if c < 0)
    streak_dir, streak = _recent_price_streak(recent_changes)

    # ── Layer 2: swing high / low ──
    _window = max(3, min(len(valid) // 4, 8))
    swing_highs = find_swing_points(highs, valid, _window, mode="high")
    swing_lows = find_swing_points(lows, valid, _window, mode="low")

    # ── Layer 3: narrative ──
    narrative = _price_action_narrative(
        language=output_language,
        candle_count=len(valid),
        period_open=period_open,
        period_high=period_high,
        period_low=period_low,
        period_close=period_close,
        position_pct=position_pct,
        net_change=net_change,
        up_count=up_count,
        down_count=down_count,
        recent_change_count=len(recent_changes),
        streak=streak,
        streak_dir=streak_dir,
    )

    return {
        "available": True,
        "candle_count": len(valid),
        "period_high": round_adaptive_price(period_high),
        "period_low": round_adaptive_price(period_low),
        "period_close": round_adaptive_price(period_close),
        "position_in_range_pct": position_pct,
        "range_amplitude_pct": range_pct,
        "net_change_pct": net_change,
        "recent_candles": recent_candles,
        "recent_changes": recent_changes,
        "recent_up_count": up_count,
        "recent_down_count": down_count,
        "current_streak": {"direction": streak_dir, "count": streak},
        "swing_highs": swing_highs,
        "swing_lows": swing_lows,
        "narrative": narrative,
    }


def build_volume_profile(snapshot: MarketAnalysisSnapshot) -> dict[str, Any]:
    """Build volume_profile dict: avg, ratio, trend, price-volume stats, zone concentration.

    Layer 0 + Layer 1. No judgment labels – LLM interprets.
    """
    candles = snapshot.candles
    if not candles:
        return {"available": False}

    _f = try_float
    closes = [_f(c.close) for c in candles]
    volumes = [_f(c.volume) for c in candles]
    numeric_closes = numeric_values_by_index(closes)
    numeric_volumes = numeric_values_by_index(volumes)

    valid = [
        index
        for index in range(len(candles))
        if index in numeric_volumes and index in numeric_closes
    ]
    if len(valid) < 3:
        return {"available": False}

    valid_volumes = [numeric_volumes[index] for index in valid]

    avg_vol = round(sum(valid_volumes) / len(valid_volumes), 1)
    latest_vol = numeric_volumes[valid[-1]]
    vol_range = (round(min(valid_volumes), 1), round(max(valid_volumes), 1))
    # 均量为 0（清淡窗口，本层允许成交量 0）时"当前量比"没有意义：
    # 置 `None`——写 `1.0` 读起来会像一个测量结果。
    ratio = round(latest_vol / avg_vol, 2) if avg_vol > 0 else None

    # volume trend (simple: compare first half vs second half means)
    # 两段均值凑不齐时不给方向：`flat`（"走平"）是一个结论，而事实是"没算"。
    half = len(valid_volumes) // 2
    vol_trend: str | None = None
    if half >= 2:
        early_avg = sum(valid_volumes[:half]) / half
        late_avg = sum(valid_volumes[-half:]) / half
        if late_avg > early_avg * 1.1:
            vol_trend = "rising"
        elif late_avg < early_avg * 0.9:
            vol_trend = "falling"
        else:
            vol_trend = "flat"

    above_avg_ratio = round(sum(1 for v in valid_volumes if v > avg_vol) / len(valid_volumes), 2)

    # price-volume stats
    pv_stats = {"up_high_vol": 0, "up_low_vol": 0, "down_high_vol": 0, "down_low_vol": 0}
    for i in range(1, len(valid)):
        idx_cur = valid[i]
        idx_prev = valid[i - 1]
        price_up = numeric_closes[idx_cur] > numeric_closes[idx_prev]
        vol_high = numeric_volumes[idx_cur] > avg_vol
        if price_up and vol_high:
            pv_stats["up_high_vol"] += 1
        elif price_up and not vol_high:
            pv_stats["up_low_vol"] += 1
        elif not price_up and vol_high:
            pv_stats["down_high_vol"] += 1
        else:
            pv_stats["down_low_vol"] += 1

    # high-volume clusters & low-volume vacuum zones：与 POC/VAH/VAL 共用 `market_levels` 桶定义。
    profile_zones = volume_profile_zones(candles, reference_range(candles))
    sessions = session_taker_flow_reading(candles, snapshot.timeframe)

    result: dict[str, Any] = {
        "available": True,
        "latest_volume": round(latest_vol, 1),
        "latest_quote_volume_24h": snapshot.quote_volume_24h,
        "latest_trade_count": candles[-1].trade_count if candles else None,
        "avg_volume_window": avg_vol,
        "current_vs_avg_ratio": ratio,
        "volume_range_window": f"{vol_range[0]}-{vol_range[1]}",
        "volume_trend": vol_trend,
        "volume_above_avg_ratio": above_avg_ratio,
        "price_volume_stats": pv_stats,
        "high_volume_price_zones": profile_zones.high_volume_clusters,
        "low_volume_price_zones": profile_zones.low_volume_zones,
        "taker_flow": taker_flow_reading(candles),
        "avg_trade_size": avg_trade_size_reading(candles),
    }
    if sessions is not None:
        result["session_taker_flow"] = sessions
    return result


def _numeric_reading(
    value: float | None, previous: float | None, *, digits: int = 4
) -> dict[str, Any]:
    """一档"当前值 / 前一段同长窗口"的读数，形状与 `NumericIndicator` 一致。

    `direction` 由两个数直接比出来；任一侧缺数就整格不可用——不拿 0 或 0.5 冒充读数。
    """
    if value is None or previous is None:
        return {"value": None, "previous": None, "direction": "flat", "available": False}
    direction: IndicatorDirection = (
        "rising" if value > previous else "falling" if value < previous else "flat"
    )
    indicator = NumericIndicator(
        value=f"{value:.{digits}f}",
        previous=f"{previous:.{digits}f}",
        direction=direction,
        available=True,
    )
    return indicator.model_dump(mode="json")


def _taker_window(window: Sequence[MarketSnapshotCandle]) -> tuple[float | None, int]:
    """窗口主动买占比与覆盖根数。

    只统计三样都有且都能解析的根：`taker_buy_base_volume`、`volume`；量合计为 0 时不给比例。
    覆盖根数一起返回，调用方决定够不够格。
    """
    bought = 0.0
    total = 0.0
    covered = 0
    for candle in window:
        taker = finite_price(candle.taker_buy_base_volume)
        volume = finite_price(candle.volume)
        if taker is None or volume is None:
            continue
        covered += 1
        bought += taker
        total += volume
    return (bought / total if total > 0 else None, covered)


def _avg_trade_size_window(window: Sequence[MarketSnapshotCandle]) -> tuple[float | None, int]:
    """窗口平均单笔名义额（quote 计价）与覆盖根数。

    用 `Σquote_volume ÷ Σtrade_count`，不是"逐根比值的平均"——后者会让成交笔数极少的那几根
    把小单笔的均值拉飞。`trade_count` 为 0 或缺失的根直接跳过，不当 0 参与分母。
    """
    quote = 0.0
    trades = 0
    covered = 0
    for candle in window:
        quote_volume = finite_price(candle.quote_volume)
        trade_count = candle.trade_count
        if quote_volume is None or trade_count is None or trade_count <= 0:
            continue
        covered += 1
        quote += quote_volume
        trades += trade_count
    return (quote / trades if trades > 0 else None, covered)


def _flow_reading(
    candles: Sequence[MarketSnapshotCandle],
    window_reader: Callable[[Sequence[MarketSnapshotCandle]], tuple[float | None, int]],
) -> dict[str, Any]:
    """当前窗口 / 前一段等长窗口的读数 + 覆盖度；覆盖不足时整格不可用。"""
    current_window = candles[-TAKER_FLOW_BARS:]
    previous_window = candles[-2 * TAKER_FLOW_BARS : -TAKER_FLOW_BARS]
    current, current_covered = window_reader(current_window)
    previous, previous_covered = window_reader(previous_window)
    reading = _numeric_reading(current, previous)
    reading["coverage"] = f"{current_covered}/{len(current_window)}"
    reading["previous_coverage"] = f"{previous_covered}/{len(previous_window)}"
    if (
        current_covered < TAKER_FLOW_MIN_COVERAGE_BARS
        or previous_covered < TAKER_FLOW_MIN_COVERAGE_BARS
    ):
        reading.update({"value": None, "previous": None, "direction": "flat", "available": False})
    return reading


def taker_flow_reading(candles: Sequence[MarketSnapshotCandle]) -> dict[str, Any]:
    """窗口主动买占比：0.50 为买卖均衡，不是 `taker_buy_sell_ratio`（那个 1.0 才均衡）。"""
    return _flow_reading(candles, _taker_window)


def avg_trade_size_reading(candles: Sequence[MarketSnapshotCandle]) -> dict[str, Any]:
    """窗口平均单笔名义额；与前一段同长窗口对照，方向即"单笔在变大还是变小"。"""
    return _flow_reading(candles, _avg_trade_size_window)


def session_taker_flow_reading(
    candles: Sequence[MarketSnapshotCandle], timeframe: str
) -> dict[str, Any] | None:
    """日内周期（1m..4h）按 K 线中点 UTC 小时拆解亚/欧/美三时段主动买占比与净涨跌贡献；日线及以上返回 None。"""
    if timeframe not in _SESSION_ELIGIBLE_TIMEFRAMES:
        return None
    period_ms = TIMEFRAME_MS.get(timeframe)
    if period_ms is None or period_ms <= 0:
        return None
    lookback_bars = min(len(candles), min(288, max(24, round(72 * 3_600_000 / period_ms))))
    window = candles[-lookback_bars:]
    if len(window) < 6:
        return None

    buckets: dict[str, list[MarketSnapshotCandle]] = {
        "asia_00_08": [],
        "europe_08_13": [],
        "us_13_21": [],
        "late_us_21_24": [],
    }
    for candle in window:
        ts = candle.ts if candle.ts.tzinfo else candle.ts.replace(tzinfo=timezone.utc)
        mid_ms = int(ts.timestamp() * 1000) + period_ms // 2
        utc_hour = (mid_ms // 3_600_000) % 24
        if utc_hour < 8:
            buckets["asia_00_08"].append(candle)
        elif utc_hour < 13:
            buckets["europe_08_13"].append(candle)
        elif utc_hour < 21:
            buckets["us_13_21"].append(candle)
        else:
            buckets["late_us_21_24"].append(candle)

    summary: dict[str, Any] = {"window_bars": len(window)}
    populated = 0
    for session_key, bars in buckets.items():
        if not bars:
            continue
        buy_share, covered = _taker_window(bars)
        ret_sum = 0.0
        ret_count = 0
        for bar in bars:
            open_p = finite_price(bar.open)
            close_p = finite_price(bar.close)
            if open_p is not None and close_p is not None and open_p > 0:
                ret_sum += (close_p - open_p) / open_p * 100.0
                ret_count += 1
        if covered == 0 and ret_count == 0:
            continue
        populated += 1
        summary[session_key] = {
            "bars": len(bars),
            "taker_buy_ratio": round(buy_share, 4)
            if buy_share is not None and covered >= 2
            else None,
            "net_return_pct": round(ret_sum, 2) if ret_count > 0 else None,
        }
    return summary if populated >= 2 else None


# ── end price_action + volume_profile ──
