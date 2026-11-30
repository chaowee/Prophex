"""DeepSeek Search/Fetch API 客户端（端点与请求形状对齐 dsh 参考实现）。

- 端点：`{base_url}/v1/tools/search` 与 `.../fetch`，同分析模型的 DeepSeek key。
- Search：`query` + `count`（≤10）+ `need_content=false` + `ori_question`（用户原问题
  折叠空白后截 128 字——Search API 的硬上限）。
- Fetch：`{url}`，返回 Markdown 正文。API 不报最终重定向 URL 与目标状态码，
  成功即"请求的 URL 以 HTTP 200 取到"——这一点照实透传，不编造。
- 本机不直接抓网页：抓取发生在 DeepSeek 服务端（它自己拒绝内网/回环），但**输入仍在
  本地校验**——scheme、凭据、本地/内网地址在发出去之前就挡下。
- HTTP 重定向按错误处理（对齐 dsh 的 redirect 语义；httpx 默认不跟随，显式关掉自证）。
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import socket
import urllib.parse
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import httpx

from prophex_gateway.json_types import JSONObject, is_json_object
from prophex_gateway.services.infra.http_client_pool import HttpClientPool
from prophex_gateway.services.infra.proxy import ProxyRuntime, redact_proxy_credentials

_ORI_QUESTION_MAX_CHARS = 128
_DEFAULT_COUNT = 10
_MAX_COUNT = 10
_MAX_URL_CHARS = 2_048
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_ERROR_BODY_BYTES = 16 * 1024
_USER_AGENT = "prophex-gateway-chat"
_PRIVATE_HOSTNAMES = {"localhost", "local", "internal", "home", "lan", "host.docker.internal"}
_REBINDING_DOMAINS = (
    "localhost",
    "local",
    "internal",
    "home",
    "lan",
    "nip.io",
    "sslip.io",
    "xip.io",
    "traefik.me",
    "localtest.me",
    "lvh.me",
    "vcap.me",
)
_TRUSTED_UPSTREAM_HOSTS = {"api.deepseek.com"}
_EXPLICIT_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class WebSearchError(RuntimeError):
    """Search/Fetch 端点失败；`code` 供工具层映射成模型可读的错误结果。"""

    def __init__(self, code: str, detail: str | None = None) -> None:
        self.code, self.detail = code, detail
        super().__init__(f"{code}:{detail}" if detail else code)


def validate_fetch_url(url: str) -> str:
    """Fetch 输入的三道本地校验：http/https、无内嵌凭据、非本地/内网地址。

    返回规范化（strip）后的 URL；不合法抛 `WebSearchError("invalid_url")`。"""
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
    if _is_local_or_private_host(parsed.hostname):
        raise WebSearchError("invalid_url", "不抓取本地或内网地址")
    return candidate


def bound_ori_question(question: str | None) -> str | None:
    """`ori_question` 的本地口径：折叠空白、截 128 字；空白问题不发（dsh 同形）。"""
    collapsed = " ".join((question or "").split())
    if not collapsed:
        return None
    return collapsed[:_ORI_QUESTION_MAX_CHARS]


def _nonstandard_ipv4(host: str) -> ipaddress.IPv4Address | None:
    """`127.1`、`2130706433`、`0x7f000001` 这类会解析到回环的短写。"""
    with contextlib.suppress(OSError, ValueError):
        return ipaddress.IPv4Address(socket.inet_aton(host))
    try:
        return ipaddress.IPv4Address(int(host, 0))
    except ValueError:
        return None


def _is_non_global_ip(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return (
        not address.is_global
        or address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    )


def _is_local_or_private_host(hostname: str) -> bool:
    host = hostname.strip("[]").lower().rstrip(".")
    if not host or host in _PRIVATE_HOSTNAMES:
        return True
    if any(host == domain or host.endswith(f".{domain}") for domain in _REBINDING_DOMAINS):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        nonstandard = _nonstandard_ipv4(host)
        if nonstandard is None:
            return False
        address = nonstandard
    return _is_non_global_ip(address)


def _verify_custom_endpoint_dns(base_url: str) -> None:
    """对非官方自定义 HTTPS 端点校验 DNS 解析结果不含内网/保留 IP，防御 DNS Rebinding SSRF。"""
    parsed = urllib.parse.urlparse(base_url)
    host = (parsed.hostname or "").strip("[]").lower().rstrip(".")
    if not host or host in _TRUSTED_UPSTREAM_HOSTS or host in _EXPLICIT_LOOPBACK_HOSTS:
        return
    if _is_local_or_private_host(host):
        raise WebSearchError("invalid_url", "目标端点不接受内网或保留地址")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise WebSearchError("network_error", f"DNS 解析失败: {host}") from exc
    for _family, _socktype, _proto, _canonname, sockaddr in infos:
        resolved_ip = ipaddress.ip_address(sockaddr[0])
        if _is_non_global_ip(resolved_ip):
            raise WebSearchError("invalid_url", "目标端点解析为内网或保留地址")


def _extract_peer_ip(network_stream: object) -> str | None:
    get_extra = getattr(network_stream, "get_extra_info", None)
    if callable(get_extra):
        server_addr = get_extra("server_addr")
        if isinstance(server_addr, tuple) and server_addr and isinstance(server_addr[0], str):
            return server_addr[0]
        raw_sock = get_extra("socket")
        if raw_sock is not None:
            getpeername = getattr(raw_sock, "getpeername", None)
            if callable(getpeername):
                with contextlib.suppress(OSError):
                    peer = getpeername()
                    if isinstance(peer, tuple) and peer and isinstance(peer[0], str):
                        return peer[0]
    return None


def _verify_connected_endpoint(base_url: str, response: httpx.Response, *, is_direct: bool) -> None:
    """响应头就绪后复核自定义端点的真实连接对端 IP（直连读底层套接字，走代理时复验 DNS）。"""
    parsed = urllib.parse.urlparse(base_url)
    host = (parsed.hostname or "").strip("[]").lower().rstrip(".")
    if not host or host in _TRUSTED_UPSTREAM_HOSTS or host in _EXPLICIT_LOOPBACK_HOSTS:
        return
    if _is_local_or_private_host(host):
        raise WebSearchError("invalid_url", "目标端点不接受内网或保留地址")
    network_stream = response.extensions.get("network_stream")
    if is_direct and network_stream is not None:
        peer_ip_raw = _extract_peer_ip(network_stream)
        if peer_ip_raw is not None:
            try:
                peer_ip = ipaddress.ip_address(peer_ip_raw.split("%")[0])
            except ValueError as exc:
                raise WebSearchError("invalid_url", "目标端点对端地址无法识别") from exc
            if _is_non_global_ip(peer_ip):
                raise WebSearchError("invalid_url", "目标端点连接到了内网或保留地址")
            return
    _verify_custom_endpoint_dns(base_url)


def _read_bounded_stream(
    response: httpx.Response, *, max_bytes: int, fail_on_overflow: bool
) -> bytes:
    if fail_on_overflow:
        declared = response.headers.get("Content-Length")
        if declared is not None and declared.strip().isdigit() and int(declared) > max_bytes:
            raise WebSearchError("response_too_large", "上游响应超过 2MB 上限")
    chunks: list[bytes] = []
    total = 0
    for chunk in response.iter_bytes():
        if not chunk:
            continue
        if total + len(chunk) > max_bytes:
            if fail_on_overflow:
                raise WebSearchError("response_too_large", "上游响应超过 2MB 上限")
            chunks.append(chunk[: max_bytes - total])
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


class DeepSeekWebClient:
    """Search/Fetch 的直接 HTTP 客户端。与 chat 模型同 key、同 base_url。"""

    def __init__(
        self,
        *,
        transport: httpx.BaseTransport | None = None,
        proxy_runtime: ProxyRuntime | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._transport = transport
        self._proxy_runtime = proxy_runtime or ProxyRuntime()
        self._client_factory = client_factory
        self._pool = HttpClientPool(
            self._build_client, generation=lambda: self._proxy_runtime.generation
        )

    def _build_client(self) -> httpx.Client:
        if self._client_factory is not None:
            return self._client_factory()
        if self._transport is not None:
            return httpx.Client(transport=self._transport)
        return self._proxy_runtime.build_client()

    @contextmanager
    def _lease_for_url(self, target_url: str) -> Iterator[tuple[httpx.Client, bool]]:
        if self._client_factory is not None or self._transport is not None:
            with self._pool.lease() as pooled:
                yield pooled, True
            return
        default_plan = self._proxy_runtime.current()
        target_plan = self._proxy_runtime.current_for(target_url)
        if target_plan.egress_fingerprint != default_plan.egress_fingerprint:
            direct_client = self._proxy_runtime.build_client(target_url=target_url)
            try:
                yield direct_client, target_plan.is_direct
            finally:
                direct_client.close()
            return
        with self._pool.lease() as pooled:
            yield pooled, target_plan.is_direct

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
        return self._dispatch(
            base_url=base_url,
            api_key=api_key,
            path="/search",
            payload=payload,
        )

    def fetch(self, *, base_url: str, api_key: str, url: str) -> JSONObject:
        return self._dispatch(
            base_url=base_url,
            api_key=api_key,
            path="/fetch",
            payload={"url": url},
        )

    def close(self) -> None:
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
            _verify_custom_endpoint_dns(base_url)
        endpoint = f"{base_url.rstrip('/')}/v1/tools{path}"
        try:
            with self._lease_for_url(endpoint) as (client, is_direct):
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
                        _verify_connected_endpoint(base_url, response, is_direct=is_direct)
                    elif response.extensions.get("network_stream") is not None:
                        _verify_connected_endpoint(base_url, response, is_direct=True)
                    status_code = response.status_code
                    if 300 <= status_code < 400:
                        raise WebSearchError("redirect_rejected", f"HTTP {status_code}")
                    if status_code != 200:
                        error_bytes = _read_bounded_stream(
                            response, max_bytes=_MAX_ERROR_BODY_BYTES, fail_on_overflow=False
                        )
                        error_text = error_bytes.decode("utf-8", errors="replace")
                        raise WebSearchError(f"http_{status_code}", error_text[:300] or None)
                    body_bytes = _read_bounded_stream(
                        response, max_bytes=_MAX_RESPONSE_BYTES, fail_on_overflow=True
                    )
        except httpx.ProxyError as exc:
            raise WebSearchError("proxy_error", redact_proxy_credentials(str(exc))) from exc
        except httpx.TimeoutException as exc:
            raise WebSearchError("request_timeout", str(exc)) from exc
        except httpx.HTTPError as exc:
            raise WebSearchError("network_error", redact_proxy_credentials(str(exc))) from exc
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
    return max(1, min(count, _MAX_COUNT))
