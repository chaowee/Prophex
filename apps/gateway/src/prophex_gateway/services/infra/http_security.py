"""共享自定义端点 SSRF 防护、有界流读取与 API Key 校验。"""

from __future__ import annotations

import contextlib
import ipaddress
import socket
import urllib.parse

import httpx

from prophex_gateway.services.infra.loopback import LOOPBACK_HOSTS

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


class HttpSecurityError(RuntimeError):
    """自定义端点 SSRF 校验或响应体体积上限拦截。"""

    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


def _nonstandard_ipv4(host: str) -> ipaddress.IPv4Address | None:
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


def is_local_or_private_host(hostname: str) -> bool:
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


def verify_custom_endpoint_dns(base_url: str) -> None:
    """对非官方自定义 HTTPS 端点校验 DNS 解析不含内网/保留 IP，防御 DNS Rebinding SSRF。"""
    parsed = urllib.parse.urlparse(base_url)
    host = (parsed.hostname or "").strip("[]").lower().rstrip(".")
    if not host or host in _TRUSTED_UPSTREAM_HOSTS or host in LOOPBACK_HOSTS:
        return
    if is_local_or_private_host(host):
        raise HttpSecurityError("invalid_url", "目标端点不接受内网或保留地址")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise HttpSecurityError("network_error", f"DNS 解析失败: {host}") from exc
    for _family, _socktype, _proto, _canonname, sockaddr in infos:
        resolved_ip = ipaddress.ip_address(sockaddr[0])
        if _is_non_global_ip(resolved_ip):
            raise HttpSecurityError("invalid_url", "目标端点解析为内网或保留地址")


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


def verify_connected_endpoint(base_url: str, response: httpx.Response, *, is_direct: bool) -> None:
    """响应头就绪后复核自定义端点的真实连接对端 IP（直连读底层套接字，走代理时复验 DNS）。"""
    parsed = urllib.parse.urlparse(base_url)
    host = (parsed.hostname or "").strip("[]").lower().rstrip(".")
    if not host or host in _TRUSTED_UPSTREAM_HOSTS or host in LOOPBACK_HOSTS:
        return
    if is_local_or_private_host(host):
        raise HttpSecurityError("invalid_url", "目标端点不接受内网或保留地址")
    network_stream = response.extensions.get("network_stream")
    if is_direct and network_stream is not None:
        peer_ip_raw = _extract_peer_ip(network_stream)
        if peer_ip_raw is not None:
            try:
                peer_ip = ipaddress.ip_address(peer_ip_raw.split("%")[0])
            except ValueError as exc:
                raise HttpSecurityError("invalid_url", "目标端点对端地址无法识别") from exc
            if _is_non_global_ip(peer_ip):
                raise HttpSecurityError("invalid_url", "目标端点连接到了内网或保留地址")
            return
    verify_custom_endpoint_dns(base_url)


def read_bounded_bytes(
    response: httpx.Response,
    *,
    max_bytes: int,
    fail_on_overflow: bool = True,
    overflow_detail: str = "上游响应超过体积上限",
) -> bytes:
    """流式读取响应体并严格执行字节上限，防止超大响应导致内存溢出。"""
    if fail_on_overflow:
        declared = response.headers.get("Content-Length")
        if declared is not None and declared.strip().isdigit() and int(declared) > max_bytes:
            raise HttpSecurityError("response_too_large", overflow_detail)
    chunks: list[bytes] = []
    total = 0
    for chunk in response.iter_bytes():
        if not chunk:
            continue
        if total + len(chunk) > max_bytes:
            if fail_on_overflow:
                raise HttpSecurityError("response_too_large", overflow_detail)
            chunks.append(chunk[: max_bytes - total])
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)
