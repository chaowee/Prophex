"""DeepSeek Search/Fetch API 客户端（共用 `http_security` 与 `HttpClientPool`）。"""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Callable

import httpx

from prophex_gateway.json_types import JSONObject, is_json_object
from prophex_gateway.services.infra.http_client_pool import (
    HttpClientPool,
    build_pooled_client,
)
from prophex_gateway.services.infra.http_security import (
    HttpSecurityError,
    is_local_or_private_host,
    read_bounded_bytes,
    verify_connected_endpoint,
    verify_custom_endpoint_dns,
)
from prophex_gateway.services.infra.proxy import ProxyRuntime
from prophex_gateway.services.infra.upstream_errors import classify_httpx_transport_error

_ORI_QUESTION_MAX_CHARS = 128
_DEFAULT_COUNT = 10
_MAX_COUNT = 10
_MAX_URL_CHARS = 2_048
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_ERROR_BODY_BYTES = 16 * 1024
_USER_AGENT = "prophex-gateway-chat"


class WebSearchError(RuntimeError):
    """Search/Fetch 端点失败；`code` 供工具层映射成模型可读的错误结果。"""

    def __init__(self, code: str, detail: str | None = None) -> None:
        self.code, self.detail = code, detail
        super().__init__(f"{code}:{detail}" if detail else code)


def validate_fetch_url(url: str) -> str:
    """Fetch 输入的三道本地校验：http/https、无内嵌凭据、非本地/内网地址。"""
    candidate = (url or "").strip()
    if len(candidate) > _MAX_URL_CHARS:
        raise WebSearchError("invalid_url", "URL 超过 2048 字符")
    try:
        parsed = urllib.parse.urlparse(candidate)
    except ValueError as exc:
        raise WebSearchError("invalid_url", "URL 无法解析") from exc
    if parsed.scheme not in ("http", "https"):
        raise WebSearchError("invalid_url", "只接受 http/https")
    if not parsed.hostname:
        raise WebSearchError("invalid_url", "缺少主机名")
    if parsed.username is not None or parsed.password is not None:
        raise WebSearchError("invalid_url", "不接受带凭据的 URL")
    if is_local_or_private_host(parsed.hostname):
        raise WebSearchError("invalid_url", "不抓取本地或内网地址")
    return candidate


def bound_ori_question(question: str | None) -> str | None:
    """`ori_question` 的本地口径：折叠空白、截 128 字；空白问题不发。"""
    collapsed = " ".join((question or "").split())
    if not collapsed:
        return None
    return collapsed[:_ORI_QUESTION_MAX_CHARS]


class DeepSeekWebClient:
    """Search/Fetch 的直接 HTTP 客户端。与 chat 模型同 key、同 base_url，可共享底层连接池。"""

    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        proxy_runtime: ProxyRuntime | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
        pool: HttpClientPool | None = None,
    ) -> None:
        self._transport = transport
        self._proxy_runtime = proxy_runtime or ProxyRuntime()
        self._client_factory = client_factory
        self._owns_pool = pool is None
        self._pool = pool or HttpClientPool(
            lambda: build_pooled_client(
                client_factory=self._client_factory,
                proxy_runtime=self._proxy_runtime,
                transport=self._transport,
            ),
            generation=lambda: self._proxy_runtime.generation,
        )

    def search(
        self,
        *,
        base_url: str,
        api_key: str,
        query: str,
        count: int | None,
        ori_question: str | None,
    ) -> JSONObject:
        payload: dict[str, object] = {
            "query": query,
            "count": _clamp_count(count),
            "need_content": False,
        }
        question = bound_ori_question(ori_question)
        if question is not None:
            payload["ori_question"] = question
        return self._dispatch(base_url=base_url, api_key=api_key, path="/search", payload=payload)

    def fetch(self, *, base_url: str, api_key: str, url: str) -> JSONObject:
        return self._dispatch(
            base_url=base_url, api_key=api_key, path="/fetch", payload={"url": url}
        )

    def close(self) -> None:
        if self._owns_pool:
            self._pool.close()

    def _dispatch(
        self, *, base_url: str, api_key: str, path: str, payload: dict[str, object]
    ) -> JSONObject:
        if "\r" in api_key or "\n" in api_key:
            raise WebSearchError("invalid_credentials", "API key 含非法控制字符")
        cleaned_key = api_key.strip()
        if not cleaned_key:
            raise WebSearchError("web_not_configured", "没有配置 DeepSeek API key，联网不可用")
        if self._transport is None and self._client_factory is None:
            try:
                verify_custom_endpoint_dns(base_url)
            except HttpSecurityError as exc:
                raise WebSearchError(exc.code, exc.detail) from exc
        endpoint = f"{base_url.rstrip('/')}/v1/tools{path}"
        try:
            with self._pool.lease_for_url(
                self._proxy_runtime,
                endpoint,
                force_pool=self._client_factory is not None or self._transport is not None,
            ) as (client, is_direct):
                with client.stream(
                    "POST",
                    endpoint,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {cleaned_key}",
                        "Content-Type": "application/json",
                        "Accept": "application/json",
                        "User-Agent": _USER_AGENT,
                    },
                    timeout=httpx.Timeout(connect=10.0, read=60.0, write=30.0, pool=30.0),
                    follow_redirects=False,
                ) as response:
                    if self._transport is None and self._client_factory is None:
                        verify_connected_endpoint(base_url, response, is_direct=is_direct)
                    elif response.extensions.get("network_stream") is not None:
                        verify_connected_endpoint(base_url, response, is_direct=True)
                    status_code = response.status_code
                    if 300 <= status_code < 400:
                        raise WebSearchError("redirect_rejected", f"HTTP {status_code}")
                    if status_code != 200:
                        error_bytes = read_bounded_bytes(
                            response, max_bytes=_MAX_ERROR_BODY_BYTES, fail_on_overflow=False
                        )
                        error_text = error_bytes.decode("utf-8", errors="replace")
                        raise WebSearchError(f"http_{status_code}", error_text[:300] or None)
                    body_bytes = read_bounded_bytes(
                        response,
                        max_bytes=_MAX_RESPONSE_BYTES,
                        fail_on_overflow=True,
                        overflow_detail="上游响应超过 2MB 上限",
                    )
        except HttpSecurityError as exc:
            raise WebSearchError(exc.code, exc.detail) from exc
        except httpx.HTTPError as exc:
            code, detail = classify_httpx_transport_error(exc)
            raise WebSearchError(code, detail) from exc
        try:
            parsed = json.loads(body_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WebSearchError("invalid_response_json", str(exc)) from exc
        if not is_json_object(parsed):
            raise WebSearchError("invalid_response_shape")
        return parsed


def _clamp_count(count: int | None) -> int:
    if count is None:
        return _DEFAULT_COUNT
    return max(1, min(int(count), _MAX_COUNT))
