"""Chat 交易工作台只读工具：`list_alerts`、`get_watchlist`、`estimate_position`。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal, cast

from prophex_gateway.contracts.generated import (
    TRADE_DIRECTION_VALUES,
    PriceAlertStatus,
)
from prophex_gateway.models.chart_objects import normalize_chart_symbol
from prophex_gateway.models.chat import ChatToolOutcome
from prophex_gateway.services.chat.contracts import (
    ChatAlertReader,
    ChatMarketReader,
    ChatPositionEstimator,
    ChatWatchlistReader,
)
from prophex_gateway.services.chat.tool_kline import require_str
from prophex_gateway.services.chat.tool_outcome import error_outcome, ok_outcome
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.price_decimal import finite_decimal

_VALID_ALERT_STATUSES: frozenset[str] = frozenset(
    {"armed", "paused", "triggered", "triggered_offline"}
)
_VALID_DIRECTIONS: frozenset[str] = frozenset(TRADE_DIRECTION_VALUES)


def _numeric_str(args: dict[str, Any], key: str, *, required: bool) -> str | None:
    raw = args.get(key)
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if required:
            raise ValueError(f"{key} 不能为空")
        return None
    if isinstance(raw, bool):
        raise ValueError(f"{key} 必须是数字")
    if isinstance(raw, (int, float)):
        dec = finite_decimal(raw)
        if dec is None:
            raise ValueError(f"{key} 必须是有限数值")
        return format(dec.normalize(), "f")
    if isinstance(raw, str):
        dec = finite_decimal(raw.strip())
        if dec is None:
            raise ValueError(f"{key} 必须是有限数值")
        return format(dec.normalize(), "f")
    raise ValueError(f"{key} 必须是数字或数值文本")


def _distance_pct(live: Decimal | None, low: Decimal | None, high: Decimal | None) -> float | None:
    if live is None or live <= 0 or low is None or high is None:
        return None
    if low <= live <= high:
        return 0.0
    nearest = low if live < low else high
    return round(float((nearest - live) / live * Decimal("100")), 4)


def list_alerts_tool(
    args: dict[str, Any],
    *,
    alert_service: ChatAlertReader | None,
    market_service: ChatMarketReader,
    clock: Clock = SYSTEM_CLOCK,
) -> ChatToolOutcome:
    if alert_service is None:
        return error_outcome("alerts_unavailable", params={})
    raw_symbol = args.get("symbol")
    symbol: str | None = None
    if raw_symbol is not None and str(raw_symbol).strip():
        symbol = normalize_chart_symbol(str(raw_symbol))
    raw_status = args.get("status")
    status: PriceAlertStatus | None = None
    if raw_status is not None and str(raw_status).strip():
        status_text = str(raw_status).strip()
        if status_text not in _VALID_ALERT_STATUSES:
            raise ValueError(f"不支持的提醒状态：{status_text}")
        status = cast(PriceAlertStatus, status_text)

    alerts = alert_service.list_alerts(symbol=symbol, status=status)
    cached_prices: dict[str, Decimal | None] = {}
    items: list[dict[str, Any]] = []
    for alert in alerts:
        if alert.symbol not in cached_prices:
            cached_prices[alert.symbol] = finite_decimal(
                market_service.live_symbol_ticker(alert.symbol).get("price")
            )
        live_dec = cached_prices[alert.symbol]
        row = alert.model_dump(mode="json")
        row["cached_price"] = (
            format(live_dec.normalize(), "f") if live_dec is not None and live_dec > 0 else None
        )
        row["distance_pct"] = _distance_pct(
            live_dec, finite_decimal(alert.price_low), finite_decimal(alert.price_high)
        )
        items.append(row)
    return ok_outcome(
        {"total": len(items), "alerts": items, "as_of": clock.now_iso()},
        {"source": "local_alerts", "count": len(items)},
    )


def get_watchlist_tool(
    _args: dict[str, Any],
    *,
    watchlist_service: ChatWatchlistReader | None,
    market_service: ChatMarketReader,
    clock: Clock = SYSTEM_CLOCK,
) -> ChatToolOutcome:
    if watchlist_service is None:
        return error_outcome("watchlist_unavailable", params={})
    symbols = watchlist_service.list_symbols()
    items: list[dict[str, Any]] = []
    for symbol in symbols:
        ticker = market_service.live_symbol_ticker(symbol)
        price_at, snapshot_at = market_service.live_symbol_ticker_times(symbol)
        items.append(
            {
                "symbol": symbol,
                "price": ticker.get("price"),
                "change_24h_percent": ticker.get("change_24h_percent"),
                "volume_24h": ticker.get("volume_24h"),
                "quote_volume_24h": ticker.get("quote_volume_24h"),
                "data_at": price_at.isoformat() if price_at is not None else None,
                "snapshot_at": snapshot_at.isoformat() if snapshot_at is not None else None,
            }
        )
    return ok_outcome(
        {"total": len(items), "symbols": items, "as_of": clock.now_iso()},
        {"source": "local_watchlist", "count": len(items)},
    )


def estimate_position_tool(
    args: dict[str, Any],
    *,
    position_service: ChatPositionEstimator | None,
    market_service: ChatMarketReader,
    output_language: str = "zh-CN",
) -> ChatToolOutcome:
    if position_service is None:
        return error_outcome("position_unavailable", params={})
    symbol = normalize_chart_symbol(require_str(args, "symbol"))
    direction = require_str(args, "direction").lower()
    if direction not in _VALID_DIRECTIONS:
        raise ValueError("direction 必须是 long 或 short")
    account_capital = _numeric_str(args, "account_capital", required=True)
    risk_per_trade = _numeric_str(args, "risk_per_trade", required=True)
    stop_loss_price = _numeric_str(args, "stop_loss_price", required=True)
    entry_price = _numeric_str(args, "entry_price", required=False)
    target_price = _numeric_str(args, "target_price", required=False)
    min_rr = _numeric_str(args, "min_rr", required=False)

    basis_source: Literal["explicit", "cached_live_price"] = "explicit"
    basis_price = entry_price
    if basis_price is None:
        cached = finite_decimal(market_service.live_symbol_ticker(symbol).get("price"))
        if cached is None or cached <= 0:
            return error_outcome("entry_price_unavailable", params={"symbol": symbol})
        basis_price = format(cached.normalize(), "f")
        basis_source = "cached_live_price"

    estimate_kwargs: dict[str, Any] = {
        "symbol": symbol,
        "price": basis_price,
        "direction": direction,
        "account_capital": account_capital,
        "risk_per_trade": risk_per_trade,
        "entry_price_hint": basis_price,
        "stop_loss_hint": stop_loss_price,
        "target_price_hint": target_price,
        "output_language": output_language,
    }
    if min_rr is not None:
        estimate_kwargs["min_rr"] = min_rr

    result = position_service.estimate(**estimate_kwargs)
    if result is None:
        return error_outcome("invalid_position_params", params={})

    payload = result.model_dump(mode="json")
    payload["symbol"] = symbol
    payload["basis_price"] = basis_price
    payload["basis_price_source"] = basis_source
    return ok_outcome(
        payload,
        {
            "source": "position_calculator",
            "watch_only": result.watch_only_reason is not None,
        },
    )
