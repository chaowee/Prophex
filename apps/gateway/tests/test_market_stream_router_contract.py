"""行情流路由的连接契约：同源校验、拒绝事件与订阅载荷。

家族与 reason 词表这一头由 `gate:contract` 与前端那张联合类型对账。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from fastapi import WebSocket

from prophex_gateway.api.routers._websocket_auth import is_allowed_origin
from prophex_gateway.api.routers.market_stream import (
    _invalid_subscription_event,
    _subscribe_payload,
)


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
    assert _invalid_subscription_event() == {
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

    assert _subscribe_payload(payload) is None
