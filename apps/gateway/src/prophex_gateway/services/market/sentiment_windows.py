"""衍生品多窗口变化聚合与 OI × K 线时间戳对齐工具。"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime, timezone

from prophex_gateway._utils import safe_float
from prophex_gateway.json_types import JSONObject, JSONValue, is_json_object
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.market.market_formatting import (
    format_bps_change,
    format_pct_change,
)

_PERIOD_MS: dict[str, int] = {
    "5m": 5 * 60 * 1000,
    "1h": 60 * 60 * 1000,
    "4h": 4 * 60 * 60 * 1000,
}


def _json_rows(value: JSONValue | None) -> list[JSONObject]:
    if not isinstance(value, list):
        return []
    return [item for item in value if is_json_object(item)]


def _extract_positive_ts(item: JSONObject, *keys: str) -> int | None:
    for key in keys:
        raw = item.get(key)
        if isinstance(raw, bool):
            continue
        if isinstance(raw, (int, float)):
            val = int(raw)
            if val > 0:
                return val
        elif isinstance(raw, str) and raw.strip():
            stripped = raw.strip()
            try:
                val = int(float(stripped))
                if val > 0:
                    return val
            except ValueError:
                try:
                    dt = datetime.fromisoformat(stripped.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    ms = int(dt.timestamp() * 1000)
                    if ms > 0:
                        return ms
                except ValueError:
                    continue
    return None


def _aligned_price_change(
    *,
    oi_rows: Sequence[JSONObject],
    price_rows: list[JSONObject],
    period_ms: int,
    effective_now_ms: int,
) -> str | None:
    """优先按 OI 末两点的真实时间戳匹配同周期已收盘 K 线；缺时间戳时回退闭盘末两根。"""
    closed_rows = list(price_rows)
    if len(closed_rows) >= 3:
        tail_ms = _extract_positive_ts(closed_rows[-1], "ts_ms", "ts", "openTime")
        if tail_ms is not None:
            current_open_ms = effective_now_ms - (effective_now_ms % period_ms)
            if tail_ms >= current_open_ms:
                closed_rows = closed_rows[:-1]

    indexed: list[tuple[int, float]] = []
    for row in closed_rows:
        close_v = safe_float(row.get("close"))
        ts_ms = _extract_positive_ts(row, "ts_ms", "ts", "openTime")
        if close_v is not None and ts_ms is not None:
            indexed.append((ts_ms, close_v))

    if len(oi_rows) >= 2 and indexed:
        prev_oi_ts = _extract_positive_ts(oi_rows[-2], "timestamp", "ts_ms", "ts")
        cur_oi_ts = _extract_positive_ts(oi_rows[-1], "timestamp", "ts_ms", "ts")
        if prev_oi_ts is not None and cur_oi_ts is not None and cur_oi_ts > prev_oi_ts:
            indexed.sort(key=lambda pair: pair[0])

            def _lookup_close(target_ts: int) -> float | None:
                # OI 时间戳通常是该统计桶的结束时刻，对应 K 线的 open_time 约为 target_ts - period_ms 或 target_ts
                best_close: float | None = None
                best_dist = period_ms + 1
                for bar_open, bar_close in indexed:
                    bar_close_ts = bar_open + period_ms
                    dist = min(abs(bar_open - target_ts), abs(bar_close_ts - target_ts))
                    if bar_open <= target_ts and dist <= period_ms and dist < best_dist:
                        best_dist = dist
                        best_close = bar_close
                return best_close

            prev_close = _lookup_close(prev_oi_ts)
            cur_close = _lookup_close(cur_oi_ts)
            if prev_close is not None and cur_close is not None:
                return format_pct_change(cur_close, prev_close)

    paired_closes = [
        val for val in (safe_float(row.get("close")) for row in closed_rows) if val is not None
    ]
    if len(paired_closes) >= 2:
        return format_pct_change(paired_closes[-1], paired_closes[-2])
    return None


def append_derivative_windows(
    result: dict[str, str],
    results: JSONObject,
    *,
    now_ms: int | None = None,
    clock: Clock = SYSTEM_CLOCK,
) -> None:
    """将 24h 费率/溢价、多周期 OI 与时间戳对齐价格变化写入扁平衍生品字典。"""
    funding = _json_rows(results.get("funding"))
    timed_funding: list[tuple[int | None, float]] = []
    for item in funding:
        rate = safe_float(item.get("fundingRate"))
        if rate is not None:
            timed_funding.append((_extract_positive_ts(item, "fundingTime"), rate))
    known_ts = [ts for ts, _ in timed_funding if ts is not None]
    if known_ts:
        cutoff_ts = max(known_ts) - 86_400_000
        # 均值用严格大于（8h 结算 24h 内恰好 3 期）；24h 变化基点保留含边界起点（ts >= cutoff_ts）。
        mean_values = [rate for ts, rate in timed_funding if ts is None or ts > cutoff_ts]
        change_values = [rate for ts, rate in timed_funding if ts is None or ts >= cutoff_ts]
        if not mean_values:
            mean_values = change_values
    else:
        mean_values = [rate for _, rate in timed_funding]
        change_values = mean_values
    if mean_values:
        result["funding_rate_24h_mean"] = f"{sum(mean_values) / len(mean_values):.6f}"
    if len(change_values) >= 2:
        result["funding_rate_24h_change_bps"] = (
            format_bps_change(change_values[-1], change_values[0]) or ""
        )

    oi_rows_by_period: dict[str, list[JSONObject]] = {}
    for period, key in (("5m", "oi_stats"), ("1h", "oi_stats_1h"), ("4h", "oi_stats_4h")):
        values = _json_rows(results.get(key))
        oi_rows_by_period[period] = values
        if len(values) >= 2:
            current = safe_float(values[-1].get("sumOpenInterestValue"))
            previous = safe_float(values[-2].get("sumOpenInterestValue"))
            result[f"oi_change_{period}"] = format_pct_change(current, previous) or ""
            coin_cur = safe_float(values[-1].get("sumOpenInterest"))
            coin_prev = safe_float(values[-2].get("sumOpenInterest"))
            if coin_cur is not None and coin_cur > 0 and coin_prev is not None and coin_prev > 0:
                result[f"coin_oi_change_{period}"] = format_pct_change(coin_cur, coin_prev) or ""

    effective_now_ms = clock.now_ms() if now_ms is None else now_ms
    for period, key in (
        ("5m", "price_klines_5m"),
        ("1h", "price_klines_1h"),
        ("4h", "price_klines_4h"),
    ):
        price_rows = _json_rows(results.get(key))
        try:
            change = _aligned_price_change(
                oi_rows=oi_rows_by_period.get(period, ()),
                price_rows=price_rows,
                period_ms=_PERIOD_MS[period],
                effective_now_ms=effective_now_ms,
            )
        except ValueError as exc:
            logging.getLogger(__name__).debug(
                "failed aligning sentiment klines (%s): %s", period, exc
            )
            change = None
        if change:
            result[f"price_change_{period}"] = change

    premium = _json_rows(results.get("premium_klines"))
    raw_closes = [safe_float(item.get("close")) for item in premium]
    closes: list[float] = [value for value in raw_closes if value is not None]
    if closes:
        result["premium_index_24h_mean"] = f"{sum(closes) / len(closes):.8f}"
    if len(closes) >= 2:
        result["premium_index_24h_change_bps"] = format_bps_change(closes[-1], closes[0]) or ""
        result["premium_index_trend"] = (
            "rising" if closes[-1] > closes[0] else "falling" if closes[-1] < closes[0] else "flat"
        )
