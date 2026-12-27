"""独立提醒事件通道：客户端名额、广播、桌面令牌直连与浏览器来源校验。"""

from __future__ import annotations

import asyncio
import queue
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.api.routers import alert_stream
from prophex_gateway.models.alerts import PriceAlertResponse
from prophex_gateway.services.alerts.alert_event_channel import AlertEventChannel
from prophex_gateway.services.alerts.market_stream_consumer import AlertMarketStreamConsumer


def _alert(alert_id: str = "alt_1") -> PriceAlertResponse:
    return PriceAlertResponse(
        alert_id=alert_id,
        symbol="BTCUSDT",
        timeframe="1h",
        source_kind="manual",
        label="突破",
        trigger_mode="touch",
        condition="cross_up",
        price_low="100",
        price_high="100",
        status="triggered",
        triggered_price="101",
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def _drain(client_queue: Any) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    while True:
        try:
            events.append(client_queue.get_nowait())
        except queue.Empty:
            return events


def test_channel_enforces_its_own_client_quota_and_broadcasts_alert_and_connection() -> None:
    channel = AlertEventChannel(max_clients=1)
    client_id, client_queue = channel.open_client()
    assert channel.client_count() == 1
    initial = _drain(client_queue)
    assert [event["type"] for event in initial] == ["connection"]
    with pytest.raises(ConnectionError):
        channel.open_client()
    channel.publish_alert(_alert())
    channel.publish_connection("connected")
    events = _drain(client_queue)
    assert [event["type"] for event in events] == ["alert_triggered", "connection"]
    assert cast(dict[str, object], events[0]["alert"])["alert_id"] == "alt_1"
    assert events[1]["status"] == "connected"
    channel.close_client(client_id)
    assert channel.client_count() == 0
    channel.open_client()


def test_alert_market_consumer_adapts_streams_events_recovery_and_status() -> None:
    channel = AlertEventChannel()
    client_id, client_queue = channel.open_client()
    calls: list[tuple[str, object]] = []

    class Source:
        def internal_streams(self) -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
            return frozenset({"BTCUSDT"}), frozenset({("BTCUSDT", "1h")})

        def handle_stream_event(self, event: dict[str, object]) -> None:
            calls.append(("event", event))

        def evaluate_startup_gaps(self, *, symbol: str | None = None) -> list[object]:
            calls.append(("gaps", symbol))
            return []

    consumer = AlertMarketStreamConsumer(cast(Any, Source()), channel)
    assert consumer.streams() == (frozenset({"BTCUSDT"}), frozenset({("BTCUSDT", "1h")}))
    consumer.on_event({"type": "ticker", "symbol": "BTCUSDT", "price": "101"})
    consumer.on_symbol_recovered("BTCUSDT")
    consumer.on_status_changed("connected")
    assert calls == [
        ("event", {"type": "ticker", "symbol": "BTCUSDT", "price": "101"}),
        ("gaps", "BTCUSDT"),
    ]
    events = _drain(client_queue)
    assert events[-1]["type"] == "connection"
    assert events[-1]["status"] == "connected"
    channel.close_client(client_id)


def _route_client(*, max_clients: int = 4) -> tuple[TestClient, AlertEventChannel]:
    channel = AlertEventChannel(max_clients=max_clients)
    app = FastAPI()
    app.include_router(alert_stream.router)
    app.state.runtime = SimpleNamespace(
        settings=SimpleNamespace(
            token="local-token",
            host="127.0.0.1",
            web_allowed_origins=[],
        ),
        alert_event_channel=channel,
    )
    return TestClient(app), channel


def test_desktop_token_only_connection_receives_events_without_origin_spoof() -> None:
    client, channel = _route_client()
    with client.websocket_connect(
        "/api/v1/alerts/stream",
        headers={"Host": "127.0.0.1:18432"},
        subprotocols=["prophex-v1", "local-token"],
    ) as websocket:
        initial = websocket.receive_json()
        assert initial["type"] == "connection"
        channel.publish_alert(_alert("alt_live"))
        event = websocket.receive_json()
        assert event["type"] == "alert_triggered"
        assert event["alert"]["alert_id"] == "alt_live"


def test_browser_alert_connection_requires_allowed_origin_and_token() -> None:
    client, _channel = _route_client()
    with client.websocket_connect(
        "/api/v1/alerts/stream",
        headers={"Host": "127.0.0.1:18432", "Origin": "http://evil.example"},
        subprotocols=["prophex-v1", "local-token"],
    ) as websocket:
        event = websocket.receive_json()
        assert event == {
            "type": "connection",
            "status": "disconnected",
            "reason": "auth_failed",
        }
    with client.websocket_connect(
        "/api/v1/alerts/stream",
        headers={"Host": "127.0.0.1:18432", "Origin": "http://127.0.0.1:18432"},
        subprotocols=["prophex-v1", "local-token"],
    ) as websocket:
        assert websocket.receive_json()["type"] == "connection"


def test_alert_connection_reports_server_busy_when_channel_quota_is_full() -> None:
    client, channel = _route_client(max_clients=1)
    held_id, _held = channel.open_client()
    try:
        with client.websocket_connect(
            "/api/v1/alerts/stream",
            headers={"Host": "127.0.0.1:18432"},
            subprotocols=["prophex-v1", "local-token"],
        ) as websocket:
            assert websocket.receive_json()["reason"] == "server_busy"
    finally:
        channel.close_client(held_id)


def test_accept_failure_releases_alert_channel_quota() -> None:
    channel = AlertEventChannel(max_clients=1)
    settings = SimpleNamespace(token="local-token", host="127.0.0.1", web_allowed_origins=[])

    class RejectingWebSocket:
        headers = {"sec-websocket-protocol": "prophex-v1, local-token"}

        async def accept(self, *, subprotocol: str | None = None) -> None:
            del subprotocol
            raise RuntimeError("client disconnected before accept")

    with pytest.raises(RuntimeError, match="client disconnected before accept"):
        asyncio.run(
            alert_stream.alert_stream(
                cast(Any, RejectingWebSocket()),
                settings=cast(Any, settings),
                alert_event_channel=channel,
            )
        )
    assert channel.client_count() == 0
