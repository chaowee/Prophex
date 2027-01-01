"""独立提醒事件 WebSocket 通道。

浏览器连接同时校验 Origin 与令牌；桌面壳只凭令牌直连（不带 Origin）。
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import MutableMapping
from typing import Any

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from prophex_gateway.api.deps import (
    get_websocket_alert_event_channel,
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
from prophex_gateway.services.alerts.alert_event_channel import AlertEventChannel

router = APIRouter(tags=["alert-stream"])


def _is_authorized(websocket: WebSocket, settings: AppSettings) -> bool:
    if not has_valid_protocol_token(websocket, settings):
        return False
    if websocket.headers.get("origin") is None:
        return True
    return is_allowed_origin(websocket, settings)


@router.websocket("/api/v1/alerts/stream")
async def alert_stream(
    websocket: WebSocket,
    settings: AppSettings = Depends(get_websocket_settings),
    alert_event_channel: AlertEventChannel = Depends(get_websocket_alert_event_channel),
) -> None:
    if not _is_authorized(websocket, settings):
        await websocket.accept(subprotocol=STREAM_SUBPROTOCOL)
        await websocket.send_json(auth_failed_event())
        await websocket.close(code=1008)
        return
    try:
        client_id, client_queue = alert_event_channel.open_client()
    except ConnectionError:
        await websocket.accept(subprotocol=STREAM_SUBPROTOCOL)
        await websocket.send_json(server_busy_event())
        await websocket.close(code=1013)
        return
    receive_task: asyncio.Task[MutableMapping[str, Any]] | None = None
    event_task: asyncio.Task[dict[str, object] | None] | None = None
    try:
        await websocket.accept(subprotocol=STREAM_SUBPROTOCOL)
        while True:
            if receive_task is None:
                receive_task = asyncio.create_task(websocket.receive())
            event_task = asyncio.create_task(client_queue.wait_event(1.0))
            done, _ = await asyncio.wait(
                {receive_task, event_task}, return_when=asyncio.FIRST_COMPLETED
            )
            if event_task not in done:
                event_task.cancel()
                await asyncio.wait({event_task})
                event_task = None
            if event_task is not None:
                event = event_task.result()
                event_task = None
                if event is not None:
                    await websocket.send_json(event)
                if client_queue.closed:
                    with contextlib.suppress(WebSocketDisconnect, RuntimeError):
                        await websocket.close(code=1001)
                    return
            if receive_task in done:
                try:
                    incoming = receive_task.result()
                except WebSocketDisconnect:
                    receive_task = None
                    return
                receive_task = None
                if incoming.get("type") == "websocket.disconnect":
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
            alert_event_channel.close_client(client_id)
