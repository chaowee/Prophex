"""共享 OpenAI 兼容 provider HTTP 客户端。

连接代理由 `HttpClientPool` 按 `ProxyRuntime` 代际管理；请求构造、超时、错误分类与
响应解析统一走 `provider_protocol`。普通 JSON 调用与流式补全共用同一个客户端实例。
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager

import httpx

from prophex_gateway.json_types import JSONObject
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.http_client_pool import HttpClientPool
from prophex_gateway.services.infra.http_security import (
    HttpSecurityError,
    read_bounded_bytes,
    verify_connected_endpoint,
    verify_custom_endpoint_dns,
)
from prophex_gateway.services.infra.provider_protocol import (
    MAX_ERROR_BODY_BYTES,
    SSE_DONE,
    ParsedCompletion,
    ProviderClientError,
    ProviderStreamCancelled,
    classify_http_status,
    classify_transport_error,
    normalize_request_timeout,
    parse_completion_json,
    parse_json_object_response,
    parse_sse_stream,
)
from prophex_gateway.services.infra.proxy import ProxyRuntime

_DEFAULT_CONNECT_RETRY_DELAY_SECONDS = 0.5
_MAX_NON_SSE_BODY_BYTES = 8 * 1024 * 1024


class ProviderClient:
    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        proxy_runtime: ProxyRuntime | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
        default_timeout: httpx.Timeout | None = None,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._transport = transport
        self._proxy_runtime = proxy_runtime or ProxyRuntime()
        self._client_factory = client_factory
        self._default_timeout = default_timeout
        self._clock = clock
        self._lock = threading.Lock()
        self._pool = HttpClientPool(
            self._build_client, generation=lambda: self._proxy_runtime.generation
        )

    @property
    def http_pool(self) -> HttpClientPool:
        return self._pool

    def _build_client(self) -> httpx.Client:
        if self._client_factory is not None:
            return self._client_factory()
        if self._transport is not None:
            return httpx.Client(transport=self._transport)
        with self._lock:
            timeout = self._default_timeout
        return self._proxy_runtime.build_client(timeout=timeout)

    def update_default_timeout(self, timeout: httpx.Timeout) -> None:
        with self._lock:
            self._default_timeout = timeout
        self._pool.reconfigure(self._build_client)

    def close(self) -> None:
        self._pool.close()

    @property
    def _enforce_endpoint_security(self) -> bool:
        return self._client_factory is None and self._transport is None

    @contextmanager
    def _lease_for_url(self, target_url: str) -> Iterator[tuple[httpx.Client, bool]]:
        with self._lock:
            timeout = self._default_timeout
        with self._pool.lease_for_url(
            self._proxy_runtime,
            target_url,
            force_pool=not self._enforce_endpoint_security,
            timeout=timeout,
        ) as leased:
            yield leased

    def request_json(
        self,
        *,
        method: str,
        base_url: str,
        api_key: str | None,
        path: str,
        content: bytes | str | None = None,
        timeout: float | httpx.Timeout | None = None,
    ) -> JSONObject:
        """普通（非流式）JSON 请求；带自定义端点 SSRF 校验、体积上限与统一错误分类。"""
        key = _clean_api_key(api_key)
        if not key:
            raise ProviderClientError("api_key_missing")
        if self._enforce_endpoint_security:
            try:
                verify_custom_endpoint_dns(base_url)
            except HttpSecurityError as exc:
                raise ProviderClientError(exc.code, exc.detail) from exc
        url = f"{base_url.rstrip('/')}{path}"
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        request_timeout = normalize_request_timeout(timeout)
        try:
            with self._lease_for_url(url) as (client, is_direct):
                with client.stream(
                    method,
                    url,
                    content=content,
                    headers=headers,
                    timeout=request_timeout,
                    follow_redirects=False,
                ) as response:
                    if self._enforce_endpoint_security:
                        verify_connected_endpoint(base_url, response, is_direct=is_direct)
                    if response.is_success:
                        raw = read_bounded_bytes(
                            response, max_bytes=_MAX_NON_SSE_BODY_BYTES, fail_on_overflow=True
                        ).decode("utf-8", errors="replace")
                        return parse_json_object_response(raw)
                    err_body = _read_bounded_error_body(response)
                    failure = classify_http_status(response.status_code, err_body)
                    raise ProviderClientError(
                        failure.code, failure.detail, status_code=failure.status_code
                    )
        except HttpSecurityError as exc:
            raise ProviderClientError(exc.code, exc.detail) from exc
        except httpx.HTTPError as exc:
            raise classify_transport_error(exc) from exc

    def stream_completion(
        self,
        *,
        base_url: str,
        api_key: str | None,
        payload: Mapping[str, object],
        timeout: httpx.Timeout,
        path: str = "/chat/completions",
        cancel_check: Callable[[], bool] | None = None,
        on_text_delta: Callable[[str], None] | None = None,
        on_thinking_delta: Callable[[str], None] | None = None,
        connect_retries: int = 0,
        connect_retry_delay_seconds: float = _DEFAULT_CONNECT_RETRY_DELAY_SECONDS,
    ) -> ParsedCompletion:
        """流式补全：SSE 逐行读取，非 SSE 响应（JSON 或整包 SSE）走同一共享解析器。"""
        key = _clean_api_key(api_key)
        if not key:
            raise ProviderClientError("api_key_missing")
        if cancel_check is not None and cancel_check():
            raise ProviderStreamCancelled()
        if self._enforce_endpoint_security:
            try:
                verify_custom_endpoint_dns(base_url)
            except HttpSecurityError as exc:
                raise ProviderClientError(exc.code, exc.detail) from exc
        url = f"{base_url.rstrip('/')}{path}"
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        attempts_left = connect_retries + 1
        while True:
            try:
                with self._lease_for_url(url) as (client, is_direct):
                    return self._stream_once(
                        client,
                        base_url=base_url,
                        url=url,
                        is_direct=is_direct,
                        payload=payload,
                        headers=headers,
                        timeout=timeout,
                        cancel_check=cancel_check,
                        on_text_delta=on_text_delta,
                        on_thinking_delta=on_thinking_delta,
                    )
            except HttpSecurityError as exc:
                raise ProviderClientError(exc.code, exc.detail) from exc
            except httpx.ConnectError as exc:
                # 连接阶段失败 = 请求没有出去，重试不会重复工具调用。
                attempts_left -= 1
                if attempts_left <= 0:
                    raise classify_transport_error(exc) from exc
                self._clock.sleep(connect_retry_delay_seconds)
            except httpx.HTTPError as exc:
                raise classify_transport_error(exc) from exc

    def _stream_once(
        self,
        client: httpx.Client,
        *,
        base_url: str,
        url: str,
        is_direct: bool,
        payload: Mapping[str, object],
        headers: dict[str, str],
        timeout: httpx.Timeout,
        cancel_check: Callable[[], bool] | None,
        on_text_delta: Callable[[str], None] | None,
        on_thinking_delta: Callable[[str], None] | None,
    ) -> ParsedCompletion:
        # 流式读必须走真流：`client.post()` 会把整份 SSE body 下载完才返回第一行，
        # 停止旗标与增量回调都退化为“下载完才生效”——已流出的正文也就无从保留。
        with client.stream(
            "POST", url, json=payload, headers=headers, timeout=timeout, follow_redirects=False
        ) as response:
            if self._enforce_endpoint_security:
                verify_connected_endpoint(base_url, response, is_direct=is_direct)
            if response.status_code != 200:
                body = _read_bounded_error_body(response)
                failure = classify_http_status(response.status_code, body)
                raise ProviderClientError(
                    failure.code, failure.detail, status_code=failure.status_code
                )
            content_type = (response.headers.get("Content-Type") or "").lower()
            if "text/event-stream" not in content_type:
                raw_body = read_bounded_bytes(
                    response, max_bytes=_MAX_NON_SSE_BODY_BYTES, fail_on_overflow=True
                ).decode("utf-8", errors="replace")
                if _looks_like_sse(raw_body):
                    return parse_sse_stream(
                        iter(raw_body.splitlines()),
                        on_text_delta=on_text_delta,
                        on_thinking_delta=on_thinking_delta,
                        cancel_check=cancel_check,
                    )
                return parse_completion_json(raw_body)
            return parse_sse_stream(
                response.iter_lines(),
                on_text_delta=on_text_delta,
                on_thinking_delta=on_thinking_delta,
                cancel_check=cancel_check,
            )


def _clean_api_key(api_key: str | None) -> str:
    return (api_key or "").replace("\r", "").replace("\n", "").strip()


def _looks_like_sse(raw_body: str) -> bool:
    return raw_body.lstrip().startswith("data:") or ("data:" in raw_body and SSE_DONE in raw_body)


def _read_bounded_error_body(response: httpx.Response, limit: int = MAX_ERROR_BODY_BYTES) -> str:
    chunks: list[bytes] = []
    total = 0
    try:
        for chunk in response.iter_bytes():
            if not chunk:
                continue
            remaining = limit - total
            if len(chunk) >= remaining:
                chunks.append(chunk[:remaining])
                break
            chunks.append(chunk)
            total += len(chunk)
    except (httpx.HTTPError, OSError):
        return ""
    return b"".join(chunks).decode("utf-8", errors="replace")
