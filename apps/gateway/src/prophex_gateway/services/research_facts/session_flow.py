"""全球交易时段（亚盘 / 欧盘 / 美盘 / 过渡段）主动买卖流确定性拆解。"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Literal

from prophex_gateway.models.research import SessionFlowBucket, SessionFlowSummary

SessionKey = Literal["asia", "europe", "us", "transition"]

_SESSION_META: dict[SessionKey, tuple[str, str, str]] = {
    "asia": ("亚盘", "Asia", "00:00–08:00 UTC"),
    "europe": ("欧盘", "Europe", "08:00–13:30 UTC"),
    "us": ("美盘", "US", "13:30–21:00 UTC"),
    "transition": ("尾盘过渡", "Post-US", "21:00–24:00 UTC"),
}


def _as_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        num = float(str(value))
    except ValueError:
        return None
    return num if math.isfinite(num) else None


def _as_dt(value: object) -> datetime | None:
    if isinstance(value, int):
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    if isinstance(value, str) and value:
        try:
            dt = datetime.fromisoformat(value)
            return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


def classify_utc_session(dt: datetime) -> SessionKey:
    utc = dt.astimezone(UTC)
    minutes = utc.hour * 60 + utc.minute
    if minutes < 8 * 60:
        return "asia"
    if minutes < 13 * 60 + 30:
        return "europe"
    if minutes < 21 * 60:
        return "us"
    return "transition"


def compute_session_flow(
    candles: Sequence[Mapping[str, object]],
    *,
    symbol: str,
    timeframe: str,
    lookback_days: int,
    language: str = "zh-CN",
) -> SessionFlowSummary:
    """按 UTC 时段拆解本地 K 线的净主动买卖量（依赖 `taker_buy_base_volume`）。"""
    if not candles:
        return SessionFlowSummary(
            symbol=symbol.upper(),
            timeframe=timeframe,
            status="no_data",
            lookback_days=lookback_days,
            bars_scanned=0,
        )

    acc: dict[SessionKey, list[float]] = {
        "asia": [0.0, 0.0, 0.0, 0.0],  # [bars, buy_base, sell_base, net_quote]
        "europe": [0.0, 0.0, 0.0, 0.0],
        "us": [0.0, 0.0, 0.0, 0.0],
        "transition": [0.0, 0.0, 0.0, 0.0],
    }
    valid_bars = 0
    taker_bars = 0
    first_dt: datetime | None = None
    last_dt: datetime | None = None

    for row in candles:
        dt = _as_dt(row.get("ts"))
        vol = _as_float(row.get("volume"))
        if dt is None or vol is None or vol < 0:
            continue
        valid_bars += 1
        if first_dt is None or dt < first_dt:
            first_dt = dt
        if last_dt is None or dt > last_dt:
            last_dt = dt

        taker_base = _as_float(row.get("taker_buy_base_volume"))
        if taker_base is None or taker_base < 0:
            continue
        taker_bars += 1
        buy_base = min(taker_base, vol)
        sell_base = max(0.0, vol - buy_base)

        qvol = _as_float(row.get("quote_volume"))
        taker_quote = _as_float(row.get("taker_buy_quote_volume"))
        if qvol is not None and taker_quote is not None and qvol >= 0 and taker_quote >= 0:
            buy_q = min(taker_quote, qvol)
            net_q = buy_q - max(0.0, qvol - buy_q)
        else:
            cl = _as_float(row.get("close")) or 0.0
            net_q = (buy_base - sell_base) * cl

        key = classify_utc_session(dt)
        slot = acc[key]
        slot[0] += 1.0
        slot[1] += buy_base
        slot[2] += sell_base
        slot[3] += net_q

    if valid_bars == 0:
        return SessionFlowSummary(
            symbol=symbol.upper(),
            timeframe=timeframe,
            status="no_data",
            lookback_days=lookback_days,
            bars_scanned=0,
        )

    coverage_pct = round(taker_bars / valid_bars * 100.0, 1)
    if taker_bars == 0:
        return SessionFlowSummary(
            symbol=symbol.upper(),
            timeframe=timeframe,
            status="missing_taker_volume",
            lookback_days=lookback_days,
            bars_scanned=valid_bars,
            taker_coverage_pct=0.0,
            start_at=first_dt,
            end_at=last_dt,
        )

    english = language == "en-US"
    buckets: list[SessionFlowBucket] = []
    for key in ("asia", "europe", "us", "transition"):
        zh_label, en_label, hours = _SESSION_META[key]
        bars_n, buy_b, sell_b, net_q = acc[key]
        tot_b = buy_b + sell_b
        buckets.append(
            SessionFlowBucket(
                session=key,
                label=en_label if english else zh_label,
                utc_hours=hours,
                bars=int(bars_n),
                buy_base=round(buy_b, 4),
                sell_base=round(sell_b, 4),
                net_base=round(buy_b - sell_b, 4),
                net_quote=round(net_q, 2),
                buy_ratio=round(buy_b / tot_b, 4) if tot_b > 0 else None,
            )
        )

    dominant = max(buckets, key=lambda item: abs(item.net_quote))
    total_buy = sum(item.buy_base for item in buckets)
    total_sell = sum(item.sell_base for item in buckets)
    total_all = total_buy + total_sell
    overall_ratio = total_buy / total_all if total_all > 0 else 0.5
    dominant_side: Literal["buy", "sell", "balanced"] = (
        "buy" if overall_ratio >= 0.515 else "sell" if overall_ratio <= 0.485 else "balanced"
    )
    return SessionFlowSummary(
        symbol=symbol.upper(),
        timeframe=timeframe,
        status="ok",
        lookback_days=lookback_days,
        bars_scanned=valid_bars,
        taker_coverage_pct=coverage_pct,
        start_at=first_dt,
        end_at=last_dt,
        dominant_session=dominant.label if abs(dominant.net_quote) > 0 else None,
        dominant_side=dominant_side,
        sessions=buckets,
    )
