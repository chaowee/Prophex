"""行情流路由的连接契约：同源校验、拒绝事件与订阅载荷。

家族与 reason 词表这一头由 `gate:contract` 与前端那张联合类型对账。
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import anyio
import pytest
from fastapi import WebSocket

from prophex_gateway.api.routers import market_stream
from prophex_gateway.api.routers._websocket_auth import is_allowed_origin


def test_market_stream_accepts_same_origin_and_configured_cross_origin() -> None:
    settings = SimpleNamespace(
        web_allowed_origins=["http://127.0.0.1:5174"], host="127.0.0.1", token="tok"
    )

    assert is_allowed_origin(
        cast(
            WebSocket,
            SimpleNamespace(headers={"origin": "http://127.0.0.1:5174", "host": "127.0.0.1:18432"}),
        ),
        cast(Any, settings),
    )
    assert is_allowed_origin(
        cast(
            WebSocket,
            SimpleNamespace(
                headers={"origin": "http://127.0.0.1:18432", "host": "127.0.0.1:18432"}
            ),
        ),
        cast(Any, settings),
    )
    assert is_allowed_origin(
        cast(
            WebSocket,
            SimpleNamespace(
                headers={"origin": "http://localhost:18432", "host": "localhost:18432"}
            ),
        ),
        cast(Any, settings),
    )
    assert is_allowed_origin(
        cast(
            WebSocket,
            SimpleNamespace(headers={"origin": "http://[::1]:18432", "host": "[::1]:18432"}),
        ),
        cast(Any, settings),
    )
    assert not is_allowed_origin(
        cast(
            WebSocket,
            SimpleNamespace(
                headers={"origin": "http://untrusted.example", "host": "127.0.0.1:18432"}
            ),
        ),
        cast(Any, settings),
    )
    assert not is_allowed_origin(
        cast(WebSocket, SimpleNamespace(headers={"host": "127.0.0.1:18432"})),
        cast(Any, settings),
    )
    assert not is_allowed_origin(
        cast(
            WebSocket,
            SimpleNamespace(headers={"origin": "http://127.0.0.1:5174", "host": "127.0.0.1:18432"}),
        ),
        cast(Any, SimpleNamespace(web_allowed_origins=[], host="127.0.0.1", token="tok")),
    )
    assert is_allowed_origin(
        cast(
            WebSocket,
            SimpleNamespace(
                headers={"origin": "http://127.0.0.1:18432", "host": "127.0.0.1:18432"}
            ),
        ),
        cast(Any, SimpleNamespace(web_allowed_origins=[], host="127.0.0.1", token="tok")),
    )


def test_market_stream_invalid_subscription_stays_within_connection_contract() -> None:
    assert market_stream._invalid_subscription_event() == {
        "type": "connection",
        "status": "disconnected",
        "reason": "invalid_subscription",
    }


def test_market_stream_auth_failure_sends_contract_event() -> None:
    from prophex_gateway.api.routers._websocket_auth import auth_failed_event

    assert auth_failed_event() == {
        "type": "connection",
        "status": "disconnected",
        "reason": "auth_failed",
    }


def test_market_stream_busy_refusal_stays_within_connection_contract() -> None:
    """转发名额已满也走 `connection` 家族，不自造第二套信封。

    它曾发过 `{"type": "error", ...}`——那一型前端不认识，事件在传输层被丢掉，界面于是把一次
    **有理由的拒绝**表现成无限重连。家族与 reason 词表这一头由 `gate:contract` 与
    前端那张联合类型对账。
    """
    from prophex_gateway.api.routers._websocket_auth import server_busy_event

    assert server_busy_event() == {
        "type": "connection",
        "status": "disconnected",
        "reason": "server_busy",
    }


def test_market_stream_rejects_an_oversized_watchlist_subscription() -> None:
    payload = {
        "type": "subscribe",
        "symbol": "BTCUSDT",
        "timeframe": "1h",
        "watchlist_symbols": [f"ASSET{index}" for index in range(51)],
    }

    assert market_stream._subscribe_payload(payload) is None


class _UnwindingQueue:
    """等待被取消的那一刻再取消外层 scope，把关闭时的一拍竞态变成确定窗口。"""

    def __init__(self, on_unwind: Callable[[], None]) -> None:
        self._on_unwind = on_unwind
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        self._closed = True

    async def wait_event(self, timeout: float = 1.0) -> dict[str, object] | None:
        del timeout
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self._on_unwind()
            raise
        return None


class _DisconnectWebSocket:
    headers = {
        "origin": "http://127.0.0.1:18432",
        "host": "127.0.0.1:18432",
        "sec-websocket-protocol": "prophex-v1, local-token",
    }

    async def accept(self, *, subprotocol: str | None = None) -> None:
        del subprotocol

    async def receive_json(self) -> object:
        return {}

    async def send_json(self, data: object) -> None:
        del data

    async def close(self, code: int = 1000) -> None:
        del code


class _RecordingMarketStreamService:
    def __init__(self, client_queue: _UnwindingQueue) -> None:
        self._queue = client_queue
        self.closed_ids: list[str] = []

    def open_client(self) -> tuple[str, _UnwindingQueue]:
        return "mkt_teardown", self._queue

    def close_client(self, client_id: str) -> None:
        self.closed_ids.append(client_id)


@pytest.mark.anyio
async def test_teardown_keeps_caller_cancellation_and_releases_market_stream_quota() -> None:
    """teardown 里的取消必须保持调用方身份，外层 cancel scope 才能识别并释放配额。"""
    with anyio.CancelScope() as scope:
        queue = _UnwindingQueue(scope.cancel)
        service = _RecordingMarketStreamService(queue)
        settings = SimpleNamespace(web_allowed_origins=[], host="127.0.0.1", token="local-token")
        await market_stream.market_stream(
            cast(Any, _DisconnectWebSocket()),
            settings=cast(Any, settings),
            market_stream_service=cast(Any, service),
        )

    assert scope.cancelled_caught
    assert service.closed_ids == ["mkt_teardown"]
