from __future__ import annotations

import json
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

import httpx

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.http_client_pool import HttpClientPool, build_pooled_client
from prophex_gateway.services.infra.proxy import ProxyRuntime
from prophex_gateway.services.market.binance_payloads import (
    kline_point_from_row,
    long_short_ratio_items,
    sorted_by_timestamp,
    taker_ratio_items,
)
from prophex_gateway.services.market.binance_transport import (
    DEFAULT_MAX_RETRIES,
    DEFAULT_RETRY_BACKOFF_BASE,
    BinanceClientError,
    BinanceHttpTransport,
)
from prophex_gateway.services.market.refresh_backoff import MarketRefreshBackoff
from prophex_gateway.services.market.request_budget import (
    BinanceRequestBudget,
    FuturesDataWindowBudget,
)

__all__ = ["BinanceClient", "BinanceClientError", "BinanceMarketProbe"]


@dataclass
class BinanceMarketProbe:
    symbol: str
    timeframe: str
    symbols_count: int
    ticker_price: str
    kline_points: int
    funding_rate: str
    open_interest: str


def _ratio_rows(data: dict[str, Any] | list[Any], error_code: str) -> list[dict[str, Any]]:
    """四条多空比/买卖比端点的共同前置：空列表或非列表都是"上游没给东西"。

    行里的非对象元素**跳过**（不是整批失败）：这几个端点回的是统计表，一行脏数据不该让
    整段背景数据不可用；调用方只消费映射得出来的行。
    """
    if not isinstance(data, list) or not data:
        raise BinanceClientError(error_code)
    return [row for row in data if isinstance(row, dict)]


class BinanceClient:
    MAX_RETRIES = DEFAULT_MAX_RETRIES
    RETRY_BACKOFF_BASE = DEFAULT_RETRY_BACKOFF_BASE
    CONNECT_TIMEOUT = 10.0
    READ_TIMEOUT = 30.0
    REQUEST_WEIGHT_BUDGET_PER_MINUTE = 600

    def __init__(
        self,
        base_url: str = "https://fapi.binance.com",
        *,
        spot_base_url: str = "https://data-api.binance.vision",
        spot_fallback_base_url: str | None = "https://api.binance.com",
        request_weight_budget_per_minute: int = REQUEST_WEIGHT_BUDGET_PER_MINUTE,
        proxy_runtime: ProxyRuntime | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
        refresh_backoff: MarketRefreshBackoff | None = None,
        request_budget: BinanceRequestBudget | None = None,
        futures_data_budget: FuturesDataWindowBudget | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._spot_base_url = spot_base_url.rstrip("/")
        fallback = spot_fallback_base_url.rstrip("/") if spot_fallback_base_url else None
        self._spot_fallback_base_url = (
            fallback if fallback and fallback != self._spot_base_url else None
        )
        self._clock = clock
        self._unsupported_spot_symbols: set[str] = set()
        self._spot_symbols_lock = threading.Lock()
        self._request_budget = request_budget or BinanceRequestBudget(
            per_minute=request_weight_budget_per_minute,
            clock=clock.monotonic,
            sleeper=clock.sleep,
        )
        self._refresh_backoff = refresh_backoff or MarketRefreshBackoff(clock=clock)
        self._proxy_runtime = proxy_runtime or ProxyRuntime()
        self._client_factory = client_factory
        self._pool = HttpClientPool(
            lambda: build_pooled_client(
                client_factory=self._client_factory,
                proxy_runtime=self._proxy_runtime,
                timeout=httpx.Timeout(self.CONNECT_TIMEOUT, read=self.READ_TIMEOUT),
                target_url=self._base_url,
            ),
            generation=lambda: self._proxy_runtime.generation,
        )
        self._transport = BinanceHttpTransport(
            base_url=self._base_url,
            pool=self._pool,
            proxy_runtime=self._proxy_runtime,
            refresh_backoff=self._refresh_backoff,
            request_budget=self._request_budget,
            futures_data_budget=futures_data_budget
            or FuturesDataWindowBudget(clock=clock.monotonic, sleeper=clock.sleep),
            force_pool=self._client_factory is not None,
            default_timeout=httpx.Timeout(self.CONNECT_TIMEOUT, read=self.READ_TIMEOUT),
            clock=clock,
        )

    @property
    def refresh_backoff(self) -> MarketRefreshBackoff:
        return self._refresh_backoff

    @property
    def egress_fingerprint(self) -> str:
        """当前代理计划的出口指纹；退避判据读它，不读环境变量。"""
        return self._proxy_runtime.current().egress_fingerprint

    def shutdown(self) -> None:
        self._pool.close()

    @staticmethod
    def _request_weight(path: str, params: dict[str, Any] | None) -> int:
        return BinanceHttpTransport.request_weight(path, params)

    def _request_with_retry(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        allow_empty_list: bool = False,
        attempts: int = DEFAULT_MAX_RETRIES,
    ) -> dict[str, Any] | list[Any]:
        return self._transport.request(
            path, params, allow_empty_list=allow_empty_list, attempts=attempts
        )

    def get_usdtm_symbols(self) -> list[dict[str, Any]]:
        # 取证端点单次尝试（规则见 `_request_with_retry`）。
        data = self._request_with_retry("/fapi/v1/exchangeInfo", attempts=1)
        if not isinstance(data, dict):
            raise BinanceClientError("invalid_exchange_info_payload")
        symbols = data.get("symbols")
        if not isinstance(symbols, list):
            raise BinanceClientError("invalid_exchange_info_payload")
        return [
            {
                "symbol": s["symbol"],
                "baseAsset": s["baseAsset"],
                "pricePrecision": s["pricePrecision"],
                "quantityPrecision": s["quantityPrecision"],
            }
            for s in symbols
            if isinstance(s, dict)
            and s.get("status") == "TRADING"
            and s.get("quoteAsset") == "USDT"
            and s.get("contractType") == "PERPETUAL"
            and s.get("symbol")
            and s.get("baseAsset")
        ]

    def get_ticker_24h(self) -> dict[str, dict[str, Any]]:
        # 取证端点单次尝试（规则见 `_request_with_retry`）。
        data = self._request_with_retry("/fapi/v1/ticker/24hr", attempts=1)
        if not isinstance(data, list):
            raise BinanceClientError("invalid_ticker_payload")
        return {
            item["symbol"]: {
                "price": item.get("lastPrice", "0"),
                "change_pct": item.get("priceChangePercent", "0"),
                "volume": item.get("volume", "0"),
                "quote_volume": item.get("quoteVolume", "0"),
                "trade_count": str(item.get("count", "0")),
            }
            for item in data
            if isinstance(item, dict) and str(item.get("symbol", "")).endswith("USDT")
        }

    def get_symbol_ticker(self, symbol: str) -> dict[str, str]:
        data = self._request_with_retry("/fapi/v1/ticker/24hr", {"symbol": symbol})
        if not isinstance(data, dict) or not data.get("symbol"):
            raise BinanceClientError("invalid_symbol_ticker_payload")
        return {
            "symbol": str(data["symbol"]),
            "price": str(data.get("lastPrice", "0")),
            "change_pct": str(data.get("priceChangePercent", "0")),
            "volume": str(data.get("volume", "0")),
            "quote_volume": str(data.get("quoteVolume", "0")),
            "trade_count": str(data.get("count", "0")),
        }

    def get_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 240,
        *,
        start_time: datetime | int | None = None,
        end_time: datetime | int | None = None,
    ) -> list[dict[str, Any]]:
        """取一页 K 线；**空列表 = 这个窗口里上游一根都没有**，不是故障。

        这是本客户端唯一放行空数组的端点（`allow_empty_list=True`）：往回取到合约最早那根之前
        时，上游诚实地回 `200 + []`——那是一个答案（"这一段没有数据"），不是"上游没给东西"。
        真故障在这个端点上另有形状：非 2xx（`http_{status}`）、超时、不可解析的 body
        （`invalid_json_response`）、或非数组载荷（`invalid_klines_payload`），所以放行 `[]`
        不会把 429 / 超时 / 5xx 一起吞掉。

        谁在读这个空：`market_store.fetch.fill_gaps` 的空页分支——"上游没有更多历史"，收尾。
        谁在读**这一页没有**之外的那个事实（上游最早从哪根开始）：`probe_earliest_known`。
        """
        params = {"symbol": symbol, "interval": interval, "limit": str(limit)}
        if start_time is not None:
            start_ms = (
                start_time
                if isinstance(start_time, int)
                else int(start_time.astimezone(timezone.utc).timestamp() * 1000)
            )
            params["startTime"] = str(start_ms)
        if end_time is not None:
            end_ms = (
                end_time
                if isinstance(end_time, int)
                else int(end_time.astimezone(timezone.utc).timestamp() * 1000)
            )
            params["endTime"] = str(end_ms)
        data = self._request_with_retry("/fapi/v1/klines", params, allow_empty_list=True)
        if not isinstance(data, list):
            raise BinanceClientError("invalid_klines_payload")
        server_ceiling_ms = self._transport.server_ceiling_ms if end_time is not None else None
        points: list[dict[str, Any]] = []
        for item in data:
            if not isinstance(item, list) or len(item) < 6:
                raise BinanceClientError("invalid_kline_row")
            if (
                server_ceiling_ms is not None
                and len(item) > 6
                and item[6] is not None
                and int(item[6]) > server_ceiling_ms
            ):
                continue
            points.append(kline_point_from_row(item))
        return points

    def get_spot_klines(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 14,
    ) -> list[dict[str, Any]]:
        """轻量读取 Binance 公开现货 K 线：优先免 451 行情镜像，失败单次回退主站；无现货对时缓存跳过。"""
        with self._spot_symbols_lock:
            if symbol in self._unsupported_spot_symbols:
                return []
        query = urlencode({"symbol": symbol, "interval": interval, "limit": str(limit)})
        candidates = [f"{self._spot_base_url}/api/v3/klines?{query}"]
        if self._spot_fallback_base_url is not None:
            candidates.append(f"{self._spot_fallback_base_url}/api/v3/klines?{query}")
        response = self._transport.request_spot(
            candidates, weight=2, timeout=httpx.Timeout(5.0, read=8.0)
        )
        if response is None:
            with self._spot_symbols_lock:
                if len(self._unsupported_spot_symbols) < 512:
                    self._unsupported_spot_symbols.add(symbol)
            return []
        try:
            data = response.json()
        except json.JSONDecodeError as exc:
            raise BinanceClientError("invalid_spot_klines_json") from exc
        if not isinstance(data, list):
            raise BinanceClientError("invalid_spot_klines_payload")
        return [
            kline_point_from_row(item) for item in data if isinstance(item, list) and len(item) >= 6
        ]

    def get_funding_rate(self, symbol: str) -> str:
        data = self._request_with_retry("/fapi/v1/fundingRate", {"symbol": symbol, "limit": "1"})
        if not isinstance(data, list) or not data:
            raise BinanceClientError("invalid_funding_rate_payload")
        latest = data[0]
        if not isinstance(latest, dict):
            raise BinanceClientError("invalid_funding_rate_payload")
        return str(latest.get("fundingRate", "0"))

    def get_funding_rate_history(self, symbol: str, limit: int = 2) -> list[dict[str, str]]:
        data = self._request_with_retry(
            "/fapi/v1/fundingRate", {"symbol": symbol, "limit": str(limit)}
        )
        if not isinstance(data, list) or not data:
            raise BinanceClientError("invalid_funding_rate_payload")
        items: list[dict[str, str]] = []
        for row in data:
            if not isinstance(row, dict):
                raise BinanceClientError("invalid_funding_rate_payload")
            items.append(
                {
                    "fundingRate": str(row.get("fundingRate", "0")),
                    "fundingTime": str(row.get("fundingTime", "")),
                }
            )
        return sorted(items, key=lambda item: int(item.get("fundingTime") or 0))

    def get_open_interest(self, symbol: str) -> str:
        data = self._request_with_retry("/fapi/v1/openInterest", {"symbol": symbol})
        if not isinstance(data, dict):
            raise BinanceClientError("invalid_open_interest_payload")
        return str(data.get("openInterest", "0"))

    def get_open_interest_stats(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        data = self._request_with_retry(
            "/futures/data/openInterestHist",
            {"symbol": symbol, "period": period, "limit": str(limit)},
        )
        if not isinstance(data, list) or not data:
            raise BinanceClientError("invalid_open_interest_statistics_payload")
        items: list[dict[str, str]] = []
        for row in data:
            if not isinstance(row, dict):
                raise BinanceClientError("invalid_open_interest_statistics_payload")
            items.append(
                {
                    "sumOpenInterest": str(row.get("sumOpenInterest", "0")),
                    "sumOpenInterestValue": str(row.get("sumOpenInterestValue", "0")),
                    "timestamp": str(row.get("timestamp", "")),
                }
            )
        return sorted(items, key=lambda item: int(item.get("timestamp") or 0))

    def get_global_long_short_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        data = self._request_with_retry(
            "/futures/data/globalLongShortAccountRatio",
            {"symbol": symbol, "period": period, "limit": str(limit)},
        )
        rows = _ratio_rows(data, "invalid_global_long_short_ratio_payload")
        return sorted_by_timestamp(long_short_ratio_items(rows))

    def get_top_trader_long_short_account_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        data = self._request_with_retry(
            "/futures/data/topLongShortAccountRatio",
            {"symbol": symbol, "period": period, "limit": str(limit)},
        )
        rows = _ratio_rows(data, "invalid_top_trader_account_ratio_payload")
        return sorted_by_timestamp(long_short_ratio_items(rows))

    def get_top_trader_long_short_position_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        data = self._request_with_retry(
            "/futures/data/topLongShortPositionRatio",
            {"symbol": symbol, "period": period, "limit": str(limit)},
        )
        rows = _ratio_rows(data, "invalid_top_trader_position_ratio_payload")
        return sorted_by_timestamp(long_short_ratio_items(rows))

    def get_taker_buy_sell_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        data = self._request_with_retry(
            "/futures/data/takerlongshortRatio",
            {"symbol": symbol, "period": period, "limit": str(limit)},
        )
        rows = _ratio_rows(data, "invalid_taker_buy_sell_ratio_payload")
        return sorted_by_timestamp(taker_ratio_items(rows))

    def get_all_premium_index(self) -> dict[str, dict[str, str]]:
        """全市场实时资金费率与标记/指数价（1 次请求，权重 10；供全市场选美一级粗筛）。"""
        data = self._request_with_retry("/fapi/v1/premiumIndex", attempts=1)
        if not isinstance(data, list):
            raise BinanceClientError("invalid_all_premium_index_payload")
        result: dict[str, dict[str, str]] = {}
        for row in data:
            if not isinstance(row, dict):
                continue
            sym = str(row.get("symbol") or "").upper()
            if not sym:
                continue
            result[sym] = {
                "markPrice": str(row.get("markPrice", "0")),
                "indexPrice": str(row.get("indexPrice", "0")),
                "lastFundingRate": str(row.get("lastFundingRate", "0")),
            }
        return result

    def get_premium_index(self, symbol: str) -> dict[str, str]:
        data = self._request_with_retry("/fapi/v1/premiumIndex", {"symbol": symbol})
        if not isinstance(data, dict):
            raise BinanceClientError("invalid_premium_index_payload")
        return {
            "markPrice": str(data.get("markPrice", "0")),
            "indexPrice": str(data.get("indexPrice", "0")),
            "lastFundingRate": str(data.get("lastFundingRate", "0")),
            "nextFundingTime": str(data.get("nextFundingTime", "")),
            "interestRate": str(data.get("interestRate", "0")),
        }

    def get_premium_index_klines(
        self, symbol: str, interval: str = "1h", limit: int = 24
    ) -> list[dict[str, str]]:
        data = self._request_with_retry(
            "/fapi/v1/premiumIndexKlines",
            {"symbol": symbol, "interval": interval, "limit": str(limit)},
        )
        if not isinstance(data, list) or not data:
            raise BinanceClientError("invalid_premium_index_klines_payload")
        items: list[dict[str, str]] = []
        for row in data:
            if not isinstance(row, list) or len(row) < 5:
                raise BinanceClientError("invalid_premium_index_kline_row")
            items.append(
                {
                    "open": str(row[1]),
                    "high": str(row[2]),
                    "low": str(row[3]),
                    "close": str(row[4]),
                    "timestamp": str(row[0]),
                }
            )
        return sorted(items, key=lambda item: int(item.get("timestamp") or 0))

    def full_market_probe(
        self, symbol: str = "BTCUSDT", interval: str = "1h"
    ) -> BinanceMarketProbe:
        symbols = self.get_usdtm_symbols()
        if not any(item.get("symbol") == symbol for item in symbols):
            raise BinanceClientError("probe_symbol_missing", symbol)
        ticker = self.get_symbol_ticker(symbol)
        klines = self.get_klines(symbol, interval=interval, limit=48)
        funding_rate = self.get_funding_rate(symbol)
        open_interest = self.get_open_interest(symbol)
        if not klines:
            raise BinanceClientError("probe_empty_klines", symbol)
        return BinanceMarketProbe(
            symbol=symbol,
            timeframe=interval,
            symbols_count=len(symbols),
            ticker_price=ticker["price"],
            kline_points=len(klines),
            funding_rate=funding_rate,
            open_interest=open_interest,
        )
