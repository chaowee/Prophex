from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Mapping

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from prophex_gateway.api.deps import (
    get_websocket_market_stream_service,
    get_websocket_settings,
)
from prophex_gateway.api.routers._websocket_auth import (
    STREAM_SUBPROTOCOL,
    auth_failed_event,
    has_valid_protocol_token,
    is_allowed_origin,
    server_busy_event,
)
from prophex_gateway.config import AppSettings
from prophex_gateway.contracts.generated import (
    ANALYSIS_TIMEFRAMES,
    STREAM_REASON_INVALID_SUBSCRIPTION,
    WATCHLIST_MAX_SYMBOLS,
)
from prophex_gateway.services.market.market_stream_service import MarketStreamService

router = APIRouter(tags=["market-stream"])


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
        or len(watchlist) > WATCHLIST_MAX_SYMBOLS
        or not all(isinstance(item, str) for item in watchlist)
    ):
        return None
    return symbol, timeframe, watchlist


def _invalid_subscription_event() -> dict[str, str]:
    return {
        "type": "connection",
        "status": "disconnected",
        "reason": STREAM_REASON_INVALID_SUBSCRIPTION,
    }


@router.websocket("/api/v1/market/stream")
async def market_stream(
    websocket: WebSocket,
    settings: AppSettings = Depends(get_websocket_settings),
    market_stream_service: MarketStreamService = Depends(get_websocket_market_stream_service),
) -> None:
    if not is_allowed_origin(websocket, settings) or not has_valid_protocol_token(
        websocket, settings
    ):
        # 先 accept 再发送 auth_failed 事件，客户端才能收到 WebSocket 消息；
        # 直接 close 会导致浏览器端仅收到关闭帧而无法区分鉴权失败与网络中断。
        await websocket.accept(subprotocol=STREAM_SUBPROTOCOL)
        await websocket.send_json(auth_failed_event())
        await websocket.close(code=1008)
        return
    try:
        client_id, client_queue = market_stream_service.open_client()
    except ConnectionError:
        await websocket.accept(subprotocol=STREAM_SUBPROTOCOL)
        await websocket.send_json(server_busy_event())
        await websocket.close(code=1013)
        return
    await websocket.accept(subprotocol=STREAM_SUBPROTOCOL)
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
                await asyncio.wait({event_task})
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
                        market_stream_service.subscribe(
                            client_id,
                            symbol=symbol,
                            timeframe=timeframe,
                            watchlist_symbols=watchlist,
                        )
            if event_task in done:
                event = event_task.result()
                if event is not None:
                    await websocket.send_json(event)
                if client_queue.closed:
                    with contextlib.suppress(WebSocketDisconnect, RuntimeError):
                        await websocket.close(code=1001)
                    return
    except WebSocketDisconnect:
        return
    finally:
        pending = [
            task for task in (receive_task, event_task) if task is not None and not task.done()
        ]
        for task in pending:
            task.cancel()
        try:
            # wait, not gather: a cancelled gather raises its child's CancelledError in
            # place of the caller's, so an enclosing anyio cancel scope no longer
            # recognises its own cancellation and lets it escape.
            if pending:
                await asyncio.wait(pending)
        finally:
            market_stream_service.close_client(client_id)
