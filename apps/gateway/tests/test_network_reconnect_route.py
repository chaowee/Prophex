"""`POST /api/v1/network/reconnect` 的 HTTP 契约：本地 token + 稳定信封。"""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.api.routers import network
from prophex_gateway.models.system import NetworkReconnectResponse
from prophex_gateway.runtime import GatewayRuntime

_RESULT = NetworkReconnectResponse(
    proxy="http://127.0.0.1:7890",
    proxy_generation=2,
    egress_changed=True,
    market_status="ok",
    market_detail="fresh live (last_success_at=2026-11-17T00:00:00+00:00)",
    market_retry_after_seconds=None,
    model_status="connected",
    model_error=None,
)


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(network.router)
    app.state.runtime = cast(
        GatewayRuntime,
        SimpleNamespace(
            settings=SimpleNamespace(token="local-token"),
            network_reconnect_service=SimpleNamespace(reconnect=lambda: _RESULT),
        ),
    )
    return TestClient(app)


def test_reconnect_requires_the_local_token() -> None:
    response = _client().post("/api/v1/network/reconnect")

    assert response.status_code == 401


def test_reconnect_returns_the_proxy_and_both_upstream_verdicts() -> None:
    response = _client().post(
        "/api/v1/network/reconnect", headers={"X-Prophex-Token": "local-token"}
    )

    assert response.status_code == 200
    assert response.json()["data"] == _RESULT.model_dump(mode="json")
