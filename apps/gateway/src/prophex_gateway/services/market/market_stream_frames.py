"""上游行情 WebSocket 数据帧的无状态解析器。"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import cast

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.market.market_formatting import format_change_pct
from prophex_gateway.services.market.stream_client_queue import StreamEvent

_KLINE_FIELD_KEYS = {"open": "o", "high": "h", "low": "l", "close": "c", "volume": "v"}
_KLINE_OPTIONAL_TEXT_KEYS = {
    "quote_volume": "q",
    "taker_buy_base_volume": "V",
    "taker_buy_quote_volume": "Q",
}


def normalize_stream_symbol(value: object) -> str:
    normalized = str(value or "").upper()
    return normalized if normalized.isalnum() and 3 <= len(normalized) <= 24 else ""


def as_stream_text(value: object) -> str | None:
    return str(value) if isinstance(value, (str, int, float)) else None


def connection_event(status: str, *, clock: Clock = SYSTEM_CLOCK) -> StreamEvent:
    return {"type": "connection", "status": status, "event_at": clock.now_iso()}


def parse_ticker_frame(
    data: Mapping[str, object],
    *,
    clock: Clock = SYSTEM_CLOCK,
) -> tuple[str, str, str, StreamEvent] | None:
    """解析 `24hrTicker` 帧，返回 `(symbol, price, raw_change, event)`。"""
    symbol = normalize_stream_symbol(data.get("s"))
    price = as_stream_text(data.get("c"))
    raw_change = as_stream_text(data.get("P"))
    if not symbol or price is None or raw_change is None:
        return None
    event: StreamEvent = {
        "type": "ticker",
        "symbol": symbol,
        "price": price,
        "change_24h": format_change_pct(raw_change),
        "event_at": clock.now_iso(),
    }
    return symbol, price, raw_change, event


def parse_kline_frame(
    data: Mapping[str, object],
    *,
    log_service: LogService | None = None,
    clock: Clock = SYSTEM_CLOCK,
) -> tuple[str, str, dict[str, object], bool, StreamEvent] | None:
    """解析 `kline` 帧；缺 OHLCV 核心字段时整帧丢弃并记日志，返回 `(symbol, tf, point, closed, event)`。"""
    kline = data.get("k")
    if not isinstance(kline, Mapping):
        return None
    symbol = normalize_stream_symbol(data.get("s"))
    timeframe = as_stream_text(kline.get("i"))
    timestamp = kline.get("t")
    if not symbol or timeframe is None or not isinstance(timestamp, int):
        return None
    raw_fields = {name: as_stream_text(kline.get(key)) for name, key in _KLINE_FIELD_KEYS.items()}
    if any(value is None for value in raw_fields.values()):
        if log_service is not None:
            log_service.warning(
                "gateway.market_stream",
                f"Upstream kline frame dropped: missing OHLCV symbol={symbol} timeframe={timeframe}",
            )
        return None
    optional_fields: dict[str, object] = {}
    for field_name, upstream_key in _KLINE_OPTIONAL_TEXT_KEYS.items():
        text_val = as_stream_text(kline.get(upstream_key))
        if text_val is not None:
            optional_fields[field_name] = text_val
    raw_trades = kline.get("n")
    if isinstance(raw_trades, int) and not isinstance(raw_trades, bool):
        optional_fields["trade_count"] = raw_trades
    point: dict[str, object] = {
        "ts": datetime.fromtimestamp(timestamp / 1000, tz=timezone.utc).isoformat(),
        **cast("dict[str, str]", raw_fields),
        **optional_fields,
    }
    closed = bool(kline.get("x"))
    event: StreamEvent = {
        "type": "kline",
        "symbol": symbol,
        "timeframe": timeframe,
        "point": point,
        "closed": closed,
        "event_at": clock.now_iso(),
    }
    return symbol, timeframe, point, closed, event
