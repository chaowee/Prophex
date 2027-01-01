"""Binance REST 传输层：请求预算、限流冷却、重试与非成功状态的统一出口。"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlencode

import httpx

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.http_client_pool import HttpClientPool
from prophex_gateway.services.infra.proxy import ProxyRuntime
from prophex_gateway.services.infra.upstream_errors import classify_httpx_transport_error
from prophex_gateway.services.market.binance_payloads import retry_after_seconds
from prophex_gateway.services.market.refresh_backoff import MarketRefreshBackoff
from prophex_gateway.services.market.request_budget import (
    BinanceRequestBudget,
    FuturesDataWindowBudget,
    current_pacing_policy,
    parse_http_server_ceiling_ms,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_BACKOFF_BASE = 1.0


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


class BinanceHttpTransport:
    """Binance REST 传输层：请求预算、限流冷却、重试与非成功状态的统一出口。"""

    def __init__(
        self,
        *,
        base_url: str,
        pool: HttpClientPool,
        proxy_runtime: ProxyRuntime,
        refresh_backoff: MarketRefreshBackoff,
        request_budget: BinanceRequestBudget,
        futures_data_budget: FuturesDataWindowBudget,
        spot_request_budget: BinanceRequestBudget | None = None,
        force_pool: bool = False,
        default_timeout: httpx.Timeout | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._base_url = base_url
        self._pool = pool
        self._proxy_runtime = proxy_runtime
        self._refresh_backoff = refresh_backoff
        self._request_budget = request_budget
        self._futures_data_budget = futures_data_budget
        self._spot_request_budget = spot_request_budget or BinanceRequestBudget(
            per_minute=request_budget.per_minute,
            clock=clock.monotonic,
            sleeper=clock.sleep,
        )
        self._force_pool = force_pool
        self._default_timeout = default_timeout
        self._clock = clock
        self._thread_meta = _ThreadResponseMeta()

    @property
    def server_ceiling_ms(self) -> int | None:
        return self._thread_meta.server_ceiling_ms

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

    def _check_cooldown_and_budget(
        self,
        *,
        url: str,
        budget: BinanceRequestBudget,
        weight: int,
        budget_label: str,
        is_futures_data: bool = False,
    ) -> str:
        egress = self._proxy_runtime.current_for(url).egress_fingerprint
        active_cooldown = self._refresh_backoff.retry_after_seconds(egress)
        if active_cooldown is not None:
            raise BinanceClientError(
                "http_429",
                retry_after_seconds=active_cooldown,
                egress_fingerprint=egress,
            )
        pacing = current_pacing_policy()
        if not budget.acquire(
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
            raise BinanceClientError(code, budget_label, egress_fingerprint=egress)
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
        return egress

    def _attempt_get(
        self, url: str, weight: int, *, is_futures_data: bool = False
    ) -> tuple[httpx.Response | None, BinanceClientError | None]:
        """一次上游 GET：出口限流冷却与预算前置把关；超时/网络/代理/非成功状态折成 `BinanceClientError`。"""
        egress = self._check_cooldown_and_budget(
            url=url,
            budget=self._request_budget,
            weight=weight,
            budget_label=f"weight={weight}",
            is_futures_data=is_futures_data,
        )
        try:
            with self._pool.lease_for_url(
                self._proxy_runtime,
                url,
                force_pool=self._force_pool,
                timeout=self._default_timeout,
            ) as (client, _is_direct):
                response = client.get(url)
        except httpx.HTTPError as exc:
            code, detail = classify_httpx_transport_error(exc)
            omit_detail = code != "proxy_error" and isinstance(
                exc, (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)
            )
            return None, BinanceClientError(
                code,
                None if omit_detail else detail,
                egress_fingerprint=egress,
            )
        self._reconcile_headers(response, egress_fingerprint=egress)
        if response.is_success:
            return response, None
        banned_detail: str | None = None
        if response.status_code in {418, 429}:
            ban_match = re.search(r"banned until\s+(\d+)", response.text[:512], flags=re.IGNORECASE)
            if ban_match is not None:
                banned_detail = f"banned until {ban_match.group(1)}"
        error = BinanceClientError(
            f"http_{response.status_code}",
            detail=banned_detail,
            retry_after_seconds=retry_after_seconds(response),
            egress_fingerprint=egress,
        )
        if response.status_code in {418, 429}:
            self._refresh_backoff.record(error)
        if 400 <= response.status_code < 500:
            raise error
        return None, error

    def _get_with_retry(
        self,
        url: str,
        weight: int,
        *,
        attempts: int = DEFAULT_MAX_RETRIES,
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
                wait = DEFAULT_RETRY_BACKOFF_BASE * (2**attempt)
                logger.debug(
                    "Binance API call failed (attempt %d/%d), retrying in %.1fs: %s",
                    attempt + 1,
                    attempts,
                    wait,
                    last_exc,
                )
                self._clock.sleep(wait)
        raise last_exc or BinanceClientError("request_failed")

    def request(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        allow_empty_list: bool = False,
        attempts: int = DEFAULT_MAX_RETRIES,
    ) -> dict[str, Any] | list[Any]:
        """取一次上游并返回解析后的 JSON；失败一律以 `BinanceClientError` 的原话抛出。"""
        self._thread_meta.server_ceiling_ms = None
        weight = self.request_weight(path, params)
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
        if result == [] and not allow_empty_list:
            raise BinanceClientError("empty_payload")
        if not isinstance(result, (dict, list)):
            raise BinanceClientError("invalid_payload_shape")
        return result

    def request_spot(
        self,
        urls: Sequence[str],
        *,
        weight: int = 2,
        timeout: httpx.Timeout | None = None,
    ) -> httpx.Response | None:
        """现货公开 REST 请求：共用限流冷却与错误分类、独立现货权重预算、按 URL 解析代理。

        返回 `None` 仅表示上游明确回应 HTTP 400（无对应现货交易对）。
        """
        spot_timeout = timeout or httpx.Timeout(5.0, read=8.0)
        last_error: BinanceClientError | None = None
        for url in urls:
            egress = self._check_cooldown_and_budget(
                url=url,
                budget=self._spot_request_budget,
                weight=weight,
                budget_label="spot_klines",
            )
            try:
                with self._pool.lease_for_url(
                    self._proxy_runtime,
                    url,
                    force_pool=self._force_pool,
                    timeout=spot_timeout,
                ) as (client, _is_direct):
                    response = client.get(url, timeout=spot_timeout)
            except httpx.HTTPError as exc:
                code, detail = classify_httpx_transport_error(exc)
                last_error = BinanceClientError(code, detail, egress_fingerprint=egress)
                if code == "proxy_error":
                    raise last_error from exc
                continue
            if response.status_code == 400:
                return None
            if response.is_success:
                return response
            error = BinanceClientError(
                f"http_{response.status_code}",
                retry_after_seconds=retry_after_seconds(response),
                egress_fingerprint=egress,
            )
            if response.status_code in {418, 429}:
                self._refresh_backoff.record(error)
            if response.status_code == 404:
                raise error
            last_error = error
        raise last_error or BinanceClientError("network_error")

    @staticmethod
    def request_weight(path: str, params: dict[str, Any] | None) -> int:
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
