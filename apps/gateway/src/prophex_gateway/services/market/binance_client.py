from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

import httpx

from prophex_gateway.services.infra.http_client_pool import HttpClientPool
from prophex_gateway.services.infra.proxy import ProxyRuntime, redact_proxy_credentials
from prophex_gateway.services.market.refresh_backoff import MarketRefreshBackoff
from prophex_gateway.services.market.request_budget import (
    BinanceRequestBudget,
    FuturesDataWindowBudget,
    current_pacing_policy,
    parse_http_server_ceiling_ms,
)

logger = logging.getLogger(__name__)


class _ThreadResponseMeta(threading.local):
    server_ceiling_ms: int | None = None


class BinanceClientError(RuntimeError):
    def __init__(
        self,
        code: str,
        detail: str | None = None,
        *,
        retry_after_seconds: float | None = None,
        egress_fingerprint: str | None = None,
    ) -> None:
        self.code = code
        self.detail = detail
        self.retry_after_seconds = retry_after_seconds
        # 发生这次错误的那次请求实际使用的出口。退避记账归因到它，而不是记账时刻的
        # 出口——出口在请求飞行中切换时，旧出口的失败不能记到新出口头上。payload
        # 校验类错误没有出口语义（上游已经应答），保持 None。
        self.egress_fingerprint = egress_fingerprint
        super().__init__(f"{code}:{detail}" if detail else code)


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


def _long_short_ratio_items(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """多空比三端点共用的行形状（全局、大户账户、大户仓位）。"""
    return [
        {
            "longShortRatio": str(row.get("longShortRatio", "0")),
            "longAccount": str(row.get("longAccount", "0")),
            "shortAccount": str(row.get("shortAccount", "0")),
            "timestamp": str(row.get("timestamp", "")),
        }
        for row in rows
    ]


def _taker_ratio_items(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [
        {
            "buySellRatio": str(row.get("buySellRatio", "0")),
            "buyVol": str(row.get("buyVol", "0")),
            "sellVol": str(row.get("sellVol", "0")),
            "timestamp": str(row.get("timestamp", "")),
        }
        for row in rows
    ]


def _sorted_by_timestamp(items: list[dict[str, str]]) -> list[dict[str, str]]:
    """上游统计表的行序不作契约：按 `timestamp` 排序，缺时间戳的行排在最前。"""
    return sorted(items, key=lambda item: int(item.get("timestamp") or 0))


def _retry_after_seconds(response: httpx.Response) -> float | None:
    """429/418 的 `Retry-After`（秒）；缺省或非数值时交给退避的既有口径。"""
    raw = response.headers.get("Retry-After")
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        return None


def _kline_point_from_row(item: list[Any]) -> dict[str, Any]:
    return {
        "ts": datetime.fromtimestamp(item[0] / 1000, tz=timezone.utc).isoformat(),
        "open": str(item[1]),
        "high": str(item[2]),
        "low": str(item[3]),
        "close": str(item[4]),
        "volume": str(item[5]),
        "quote_volume": str(item[7]) if len(item) > 7 else None,
        "trade_count": int(item[8]) if len(item) > 8 else None,
        "taker_buy_base_volume": str(item[9]) if len(item) > 9 else None,
        "taker_buy_quote_volume": str(item[10]) if len(item) > 10 else None,
    }


class BinanceClient:
    MAX_RETRIES = 3
    RETRY_BACKOFF_BASE = 1.0
    CONNECT_TIMEOUT = 10.0
    READ_TIMEOUT = 30.0
    REQUEST_WEIGHT_BUDGET_PER_MINUTE = 600
    # 418/429 must reach MarketService so it can back off instead of
    # multiplying requests during a temporary rate limit or ban.
    RETRYABLE_STATUS_CODES: frozenset[int] = frozenset()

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
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._spot_base_url = spot_base_url.rstrip("/")
        fallback = spot_fallback_base_url.rstrip("/") if spot_fallback_base_url else None
        self._spot_fallback_base_url = (
            fallback if fallback and fallback != self._spot_base_url else None
        )
        self._unsupported_spot_symbols: set[str] = set()
        self._spot_symbols_lock = threading.Lock()
        self._request_budget = request_budget or BinanceRequestBudget(
            per_minute=request_weight_budget_per_minute
        )
        self._futures_data_budget = futures_data_budget or FuturesDataWindowBudget()
        self._refresh_backoff = refresh_backoff or MarketRefreshBackoff()
        self._proxy_runtime = proxy_runtime or ProxyRuntime()
        self._client_factory = client_factory
        self._thread_meta = _ThreadResponseMeta()
        self._pool = HttpClientPool(
            self._build_client, generation=lambda: self._proxy_runtime.generation
        )

    def _build_client(self) -> httpx.Client:
        if self._client_factory is not None:
            return self._client_factory()
        return self._proxy_runtime.build_client(
            timeout=httpx.Timeout(self.CONNECT_TIMEOUT, read=self.READ_TIMEOUT),
            target_url=self._base_url,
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

    def _reconcile_headers(
        self, response: httpx.Response, *, egress_fingerprint: str | None = None
    ) -> None:
        self._thread_meta.server_ceiling_ms = parse_http_server_ceiling_ms(
            response.headers.get("Date")
        )
        raw_used = (response.headers.get("X-MBX-USED-WEIGHT-1M") or "").strip()
        if raw_used.isdigit():
            self._request_budget.reconcile_used_weight(
                int(raw_used), egress_fingerprint=egress_fingerprint
            )

    def _attempt_get(
        self, url: str, weight: int, *, is_futures_data: bool = False
    ) -> tuple[httpx.Response | None, BinanceClientError | None]:
        """一次上游 GET：出口限流冷却与预算前置把关；超时/网络/代理/非成功状态折成 `BinanceClientError`。

        每个错误都带上**这次尝试使用的出口**指纹（见 `BinanceClientError`）。
        非可重试的 4xx 仍然立即抛——那不是"再试就好"，而是调用方写错了。代理错误
        同样不重试：代理不在时重试只是白等，等用户把系统代理打开后由重连重建连接。
        """
        egress = self._proxy_runtime.current().egress_fingerprint
        active_cooldown = self._refresh_backoff.retry_after_seconds(egress)
        if active_cooldown is not None:
            raise BinanceClientError(
                "http_429",
                retry_after_seconds=active_cooldown,
                egress_fingerprint=egress,
            )
        pacing = current_pacing_policy()
        if not self._request_budget.acquire(
            weight,
            wait=pacing.wait,
            should_stop=pacing.should_stop,
            reserve=pacing.reserve,
            egress_fingerprint=egress,
        ):
            code = (
                "request_cancelled"
                if pacing.should_stop is not None and pacing.should_stop()
                else "local_rate_budget_exhausted"
            )
            raise BinanceClientError(code, f"weight={weight}", egress_fingerprint=egress)
        if is_futures_data and not self._futures_data_budget.acquire(
            wait=pacing.wait,
            should_stop=pacing.should_stop,
            reserve=pacing.futures_reserve,
            egress_fingerprint=egress,
        ):
            code = (
                "request_cancelled"
                if pacing.should_stop is not None and pacing.should_stop()
                else "local_rate_budget_exhausted"
            )
            raise BinanceClientError(code, "futures_data_5m", egress_fingerprint=egress)
        try:
            with self._pool.lease() as client:
                response = client.get(url)
        except httpx.ProxyError as exc:
            return None, BinanceClientError(
                "proxy_error", redact_proxy_credentials(str(exc)), egress_fingerprint=egress
            )
        except httpx.TimeoutException:
            return None, BinanceClientError("request_timeout", egress_fingerprint=egress)
        except (httpx.NetworkError, httpx.RemoteProtocolError):
            return None, BinanceClientError("network_error", egress_fingerprint=egress)
        except httpx.HTTPError as exc:
            # 其余 httpx 族（DecodingError / LocalProtocolError / TooManyRedirects…）
            # 同属"这轮取数失败"：折进 network_error，不裸抛成 500。
            return None, BinanceClientError(
                "network_error", redact_proxy_credentials(str(exc)), egress_fingerprint=egress
            )
        self._reconcile_headers(response, egress_fingerprint=egress)
        if response.is_success:
            return response, None
        # Upstream response bodies may contain arbitrary text. These errors are shown in local
        # diagnostics, so preserve the actionable status code without retaining the remote body.
        banned_detail: str | None = None
        if response.status_code in {418, 429}:
            ban_match = re.search(r"banned until\s+(\d+)", response.text[:512], flags=re.IGNORECASE)
            if ban_match is not None:
                banned_detail = f"banned until {ban_match.group(1)}"
        error = BinanceClientError(
            f"http_{response.status_code}",
            detail=banned_detail,
            retry_after_seconds=_retry_after_seconds(response),
            egress_fingerprint=egress,
        )
        if response.status_code in {418, 429}:
            self._refresh_backoff.record(error)
        if (
            400 <= response.status_code < 500
            and response.status_code not in self.RETRYABLE_STATUS_CODES
        ):
            raise error
        return None, error

    def _get_with_retry(
        self,
        url: str,
        weight: int,
        *,
        attempts: int = MAX_RETRIES,
        is_futures_data: bool = False,
    ) -> httpx.Response:
        last_exc: BinanceClientError | None = None
        for attempt in range(attempts):
            response, error = self._attempt_get(url, weight, is_futures_data=is_futures_data)
            if response is not None:
                return response
            last_exc = error
            if error is not None and error.code == "proxy_error":
                raise error
            if attempt < attempts - 1:
                wait = self.RETRY_BACKOFF_BASE * (2**attempt)
                # 中间重试不是结论：最终失败由调用方记一条 WARNING。每跳一次都刷
                # WARNING 会让诊断日志在断网时被同一条消息淹没（实测 1.9 万条/19 天）。
                logger.debug(
                    "Binance API call failed (attempt %d/%d), retrying in %.1fs: %s",
                    attempt + 1,
                    attempts,
                    wait,
                    last_exc,
                )
                time.sleep(wait)
        raise last_exc or BinanceClientError("request_failed")

    def _request_with_retry(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        allow_empty_list: bool = False,
        attempts: int = MAX_RETRIES,
    ) -> dict[str, Any] | list[Any]:
        """取一次上游并返回解析后的 JSON；失败一律以 `BinanceClientError` 的原话抛出。

        重试次数由调用方按语义挑：**数据端点**（K 线分页、情绪那些）保留瞬时重试，
        一次抖动在调用内自愈；**取证/快照端点**（exchangeInfo、全量 ticker）单次尝试
        ——它们只服务健康取证与快照维护，节拍本来就由刷新线与显式重连管着，用户点
        "重试连接"时用户自己就是重试。

        `allow_empty_list=True` **只给那些"空窗口"是合法答案的端点**（目前只有 K 线，见
        `get_klines`）：`[]` 在那里读作"这个窗口里上游一根都没有"，不是"上游没给东西"。
        其余端点保持严判（`None` / `""` / `[]` 都算 `empty_payload`）——把这条判据整体放宽会让
        ticker / exchangeInfo 那类端点拿着一个空结果继续往下走，各自编一个结论出来。
        """
        self._thread_meta.server_ceiling_ms = None
        weight = self._request_weight(path, params)
        query = urlencode(params) if params else ""
        url = f"{self._base_url}{path}" + (f"?{query}" if query else "")
        response = self._get_with_retry(
            url,
            weight,
            attempts=attempts,
            is_futures_data=path.startswith("/futures/data/"),
        )
        try:
            result = response.json()
        except json.JSONDecodeError as exc:
            raise BinanceClientError("invalid_json_response") from exc
        if result in (None, ""):
            raise BinanceClientError("empty_payload")
        # 空列表是**按端点**放行的，不是整体放宽：见 `_request_with_retry` 的参数说明。
        if result == [] and not allow_empty_list:
            raise BinanceClientError("empty_payload")
        if not isinstance(result, (dict, list)):
            raise BinanceClientError("invalid_payload_shape")
        return result

    @staticmethod
    def _request_weight(path: str, params: dict[str, Any] | None) -> int:
        if path == "/fapi/v1/ticker/24hr":
            return 1 if params and params.get("symbol") else 40
        if path == "/fapi/v1/premiumIndex":
            return 1 if params and params.get("symbol") else 10
        if path in {"/fapi/v1/klines", "/fapi/v1/premiumIndexKlines"}:
            limit = int(params.get("limit", 0)) if params else 0
            if limit < 100:
                return 1
            if limit < 500:
                return 2
            if limit <= 1000:
                return 5
            return 10
        return 1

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
        server_ceiling_ms = self._thread_meta.server_ceiling_ms if end_time is not None else None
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
            points.append(_kline_point_from_row(item))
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
        egress = self._proxy_runtime.current().egress_fingerprint
        pacing = current_pacing_policy()
        if not self._request_budget.acquire(
            2,
            wait=pacing.wait,
            should_stop=pacing.should_stop,
            reserve=pacing.reserve,
            egress_fingerprint=egress,
        ):
            raise BinanceClientError(
                "local_rate_budget_exhausted", "spot_klines", egress_fingerprint=egress
            )
        query = urlencode({"symbol": symbol, "interval": interval, "limit": str(limit)})
        candidates = [self._spot_base_url]
        if self._spot_fallback_base_url is not None:
            candidates.append(self._spot_fallback_base_url)
        response: httpx.Response | None = None
        last_error: BinanceClientError | None = None
        for host in candidates:
            url = f"{host}/api/v3/klines?{query}"
            try:
                with self._pool.lease() as client:
                    candidate_response = client.get(url, timeout=httpx.Timeout(5.0, read=8.0))
            except httpx.HTTPError as exc:
                last_error = BinanceClientError(
                    "spot_network_error",
                    redact_proxy_credentials(str(exc)),
                    egress_fingerprint=egress,
                )
                continue
            if candidate_response.status_code == 400:
                with self._spot_symbols_lock:
                    if len(self._unsupported_spot_symbols) < 512:
                        self._unsupported_spot_symbols.add(symbol)
                return []
            if candidate_response.is_success:
                response = candidate_response
                break
            last_error = BinanceClientError(
                f"spot_http_{candidate_response.status_code}", egress_fingerprint=egress
            )
        if response is None:
            raise last_error or BinanceClientError("spot_network_error", egress_fingerprint=egress)
        try:
            data = response.json()
        except json.JSONDecodeError as exc:
            raise BinanceClientError("invalid_spot_klines_json") from exc
        if not isinstance(data, list):
            raise BinanceClientError("invalid_spot_klines_payload")
        return [
            _kline_point_from_row(item)
            for item in data
            if isinstance(item, list) and len(item) >= 6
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
        return _sorted_by_timestamp(_long_short_ratio_items(rows))

    def get_top_trader_long_short_account_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        data = self._request_with_retry(
            "/futures/data/topLongShortAccountRatio",
            {"symbol": symbol, "period": period, "limit": str(limit)},
        )
        rows = _ratio_rows(data, "invalid_top_trader_account_ratio_payload")
        return _sorted_by_timestamp(_long_short_ratio_items(rows))

    def get_top_trader_long_short_position_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        data = self._request_with_retry(
            "/futures/data/topLongShortPositionRatio",
            {"symbol": symbol, "period": period, "limit": str(limit)},
        )
        rows = _ratio_rows(data, "invalid_top_trader_position_ratio_payload")
        return _sorted_by_timestamp(_long_short_ratio_items(rows))

    def get_taker_buy_sell_ratio(
        self, symbol: str, period: str = "5m", limit: int = 2
    ) -> list[dict[str, str]]:
        data = self._request_with_retry(
            "/futures/data/takerlongshortRatio",
            {"symbol": symbol, "period": period, "limit": str(limit)},
        )
        rows = _ratio_rows(data, "invalid_taker_buy_sell_ratio_payload")
        return _sorted_by_timestamp(_taker_ratio_items(rows))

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
