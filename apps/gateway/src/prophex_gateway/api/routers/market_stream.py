from __future__ import annotations

import asyncio
import hmac
import json
from collections.abc import Mapping
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from prophex_gateway.models.tasks import ANALYSIS_TIMEFRAMES
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.market.market_stream_service import MAX_STREAM_WATCHLIST_SYMBOLS
from prophex_gateway.web_static import is_trusted_host_header

router = APIRouter(tags=["market-stream"])
# 界只有一个住处：`market_stream_service.MAX_STREAM_WATCHLIST_SYMBOLS`。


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


def _same_origin(
    origin: str, host: str | None, *, configured_host: str, peer_host: str | None = None
) -> bool:
    if not host or not is_trusted_host_header(
        host, configured_host=configured_host, peer_host=peer_host
    ):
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


def _is_allowed_origin(websocket: WebSocket, runtime: GatewayRuntime) -> bool:
    origin = websocket.headers.get("origin")
    allowed = runtime.settings.web_allowed_origins
    configured_host = str(getattr(runtime.settings, "host", "127.0.0.1") or "127.0.0.1")
    client = getattr(websocket, "client", None)
    peer_host = getattr(client, "host", None)
    # 同源页面由网关自己托管时，Origin 与受信任的回环/绑定 Host 一致；
    # 缺失 Origin、未受信任的 Host（如 DNS Rebinding）以及未配置的跨源来源一律拒绝。
    return origin is not None and (
        origin in allowed
        or _same_origin(
            origin,
            websocket.headers.get("host"),
            configured_host=configured_host,
            peer_host=peer_host,
        )
    )


def _has_valid_protocol_token(websocket: WebSocket, runtime: GatewayRuntime) -> bool:
    protocols = [
        value.strip() for value in websocket.headers.get("sec-websocket-protocol", "").split(",")
    ]
    return any(hmac.compare_digest(value, runtime.settings.token) for value in protocols if value)


def _subscribe_payload(payload: object) -> tuple[str | None, str, list[str]] | None:
    if not isinstance(payload, Mapping) or payload.get("type") != "subscribe":
        return None
    symbol = payload.get("symbol")
    timeframe = payload.get("timeframe")
    watchlist = payload.get("watchlist_symbols")
    if symbol is not None and not isinstance(symbol, str):
        return None
    if (
        not isinstance(timeframe, str)
        or timeframe not in ANALYSIS_TIMEFRAMES
        or not isinstance(watchlist, list)
        or len(watchlist) > MAX_STREAM_WATCHLIST_SYMBOLS
        or not all(isinstance(item, str) for item in watchlist)
    ):
        return None
    return symbol, timeframe, watchlist


def _invalid_subscription_event() -> dict[str, str]:
    return {"type": "connection", "status": "disconnected", "reason": "invalid_subscription"}


def _auth_failed_event() -> dict[str, str]:
    return {"type": "connection", "status": "disconnected", "reason": "auth_failed"}


def _server_busy_event() -> dict[str, str]:
    """转发名额已满：与上面两条同一个 `connection` 家族。

    不进 `connection` 家族的自造 error 事件在前端那张联合类型里没有成员，
    会在传输层被丢掉——网关明知道拒绝了、界面却一直在重连。改名进家族，界面上才有出口。
    """
    return {"type": "connection", "status": "disconnected", "reason": "server_busy"}


@router.websocket("/api/v1/market/stream")
async def market_stream(websocket: WebSocket) -> None:
    runtime: GatewayRuntime = websocket.app.state.runtime
    if not _is_allowed_origin(websocket, runtime) or not _has_valid_protocol_token(
        websocket, runtime
    ):
        # 先 accept 再发送 auth_failed 事件，客户端才能收到 WebSocket 消息；
        # 直接 close 会导致浏览器端仅收到关闭帧而无法区分鉴权失败与网络中断。
        await websocket.accept(subprotocol="prophex-v1")
        await websocket.send_json(_auth_failed_event())
        await websocket.close(code=1008)
        return
    try:
        client_id, client_queue = runtime.market_stream_service.open_client()
    except ConnectionError:
        await websocket.accept(subprotocol="prophex-v1")
        await websocket.send_json(_server_busy_event())
        await websocket.close(code=1013)
        return
    await websocket.accept(subprotocol="prophex-v1")
    receive_task: asyncio.Task[object] | None = None
    event_task: asyncio.Task[dict[str, object] | None] | None = None
    try:
        while True:
            if receive_task is None:
                receive_task = asyncio.create_task(websocket.receive_json())
            event_task = asyncio.create_task(client_queue.wait_event(1.0))
            done, _ = await asyncio.wait(
                {receive_task, event_task}, return_when=asyncio.FIRST_COMPLETED
            )
            if event_task not in done:
                event_task.cancel()
                await asyncio.gather(event_task, return_exceptions=True)
            if receive_task in done:
                try:
                    incoming = receive_task.result()
                except (ValueError, json.JSONDecodeError, KeyError, TypeError):
                    receive_task = None
                    await websocket.send_json(_invalid_subscription_event())
                else:
                    receive_task = None
                    parsed = _subscribe_payload(incoming)
                    if parsed is None:
                        await websocket.send_json(_invalid_subscription_event())
                    else:
                        symbol, timeframe, watchlist = parsed
                        runtime.market_stream_service.subscribe(
                            client_id,
                            symbol=symbol,
                            timeframe=timeframe,
                            watchlist_symbols=watchlist,
                        )
            if event_task in done:
                event = event_task.result()
                if event is not None:
                    await websocket.send_json(event)
    except WebSocketDisconnect:
        return
    finally:
        pending = [task for task in (receive_task, event_task) if task is not None]
        for task in pending:
            if not task.done():
                task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        runtime.market_stream_service.close_client(client_id)
