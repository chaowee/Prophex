"""本机 WebSocket 端点的来源与令牌鉴权及连接拒绝事件形状。"""

from __future__ import annotations

import hmac
from urllib.parse import urlsplit

from fastapi import WebSocket

from prophex_gateway.config import AppSettings
from prophex_gateway.contracts.generated import (
    STREAM_REASON_AUTH_FAILED,
    STREAM_REASON_SERVER_BUSY,
)
from prophex_gateway.web_static import is_trusted_host_header

STREAM_SUBPROTOCOL = "prophex-v1"


def _origin_key(value: str) -> tuple[str, int] | None:
    """把 Origin/Host 归一成 (host, port)；解析失败或非 http(s) 来源返回 None。"""
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        default_port = 80 if parsed.scheme == "http" else 443
        return (parsed.hostname.lower(), parsed.port or default_port)
    except ValueError:
        return None


def _same_origin(origin: str, host: str | None, *, configured_host: str) -> bool:
    if not host or not is_trusted_host_header(host, configured_host=configured_host):
        return False
    try:
        parsed_host = urlsplit(f"//{host}")
        if not parsed_host.hostname:
            return False
        origin_key = _origin_key(origin)
        if origin_key is None:
            return False
        default_port = 80 if urlsplit(origin).scheme == "http" else 443
        host_key = (parsed_host.hostname.lower(), parsed_host.port or default_port)
        return origin_key == host_key
    except ValueError:
        return False


def is_allowed_origin(websocket: WebSocket, settings: AppSettings) -> bool:
    origin = websocket.headers.get("origin")
    allowed = settings.web_allowed_origins
    configured_host = str(settings.host or "127.0.0.1")
    # 同源页面由网关自己托管时，Origin 与受信任的回环/绑定 Host 一致；
    # 缺失 Origin、未受信任的 Host（如 DNS Rebinding）以及未配置的跨源来源一律拒绝。
    return origin is not None and (
        origin in allowed
        or _same_origin(
            origin,
            websocket.headers.get("host"),
            configured_host=configured_host,
        )
    )


def has_valid_protocol_token(websocket: WebSocket, settings: AppSettings) -> bool:
    protocols = [
        value.strip() for value in websocket.headers.get("sec-websocket-protocol", "").split(",")
    ]
    return any(hmac.compare_digest(value, settings.token) for value in protocols if value)


def auth_failed_event() -> dict[str, str]:
    return {"type": "connection", "status": "disconnected", "reason": STREAM_REASON_AUTH_FAILED}


def server_busy_event() -> dict[str, str]:
    return {"type": "connection", "status": "disconnected", "reason": STREAM_REASON_SERVER_BUSY}
