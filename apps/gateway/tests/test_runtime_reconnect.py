"""`NetworkReconnectService.reconnect` 的编排：强刷代理、行情取证、流重连、模型探针各一次。

client 池按代理代际自动换代（`HttpClientPool`），编排里不再有逐个重建 client 的动作。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from prophex_gateway.services.infra.network_reconnect import NetworkReconnectService
from prophex_gateway.services.infra.proxy import ProxyPlan, ProxyRuntime


class _Proxy:
    def __init__(self, *, egress_changed: bool) -> None:
        self._current = ProxyPlan(source="system", display="direct")
        self._refreshed = ProxyPlan(
            source="system",
            url="http://127.0.0.1:7890",
            display="http://127.0.0.1:7890",
            egress_fingerprint=("127.0.0.1:7890" if egress_changed else "direct"),
            generation=2,
        )
        self.refreshes = 0

    def current(self) -> ProxyPlan:
        return self._current

    def refresh(self) -> ProxyPlan:
        self.refreshes += 1
        return self._refreshed


class _Market:
    def __init__(self) -> None:
        self.calls = 0

    def reconnect(self) -> SimpleNamespace:
        self.calls += 1
        return SimpleNamespace(status="ok", detail="fresh live", data_source="live")

    def refresh_backoff_retry_after(self) -> None:
        return None


class _Stream:
    def __init__(self) -> None:
        self.calls = 0

    def request_reconnect(self) -> None:
        self.calls += 1


class _Readiness:
    def __init__(self) -> None:
        self.calls = 0

    def probe_model_connectivity(self) -> SimpleNamespace:
        self.calls += 1
        return SimpleNamespace(runtime_status="connected", error_message=None)


class _Alerts:
    def __init__(self) -> None:
        self.calls = 0

    def evaluate_startup_gaps(self) -> int:
        self.calls += 1
        return 0


def _service(*, egress_changed: bool) -> tuple[NetworkReconnectService, dict[str, object]]:
    proxy = _Proxy(egress_changed=egress_changed)
    market = _Market()
    stream = _Stream()
    readiness = _Readiness()
    alerts = _Alerts()
    service = NetworkReconnectService(
        proxy_runtime=cast(ProxyRuntime, proxy),
        market_service=cast(Any, market),
        alert_service=cast(Any, alerts),
        market_stream_service=cast(Any, stream),
        readiness_provider=lambda: cast(Any, readiness),
        log_service=cast(Any, SimpleNamespace(info=lambda *args: None)),
    )
    return service, {
        "proxy": proxy,
        "market": market,
        "stream": stream,
        "readiness": readiness,
        "alerts": alerts,
    }


def test_reconnect_forces_the_proxy_reread_and_reprobes_every_direction() -> None:
    service, parts = _service(egress_changed=True)

    result = service.reconnect()

    assert cast(_Proxy, parts["proxy"]).refreshes == 1
    assert cast(_Market, parts["market"]).calls == 1
    assert cast(_Alerts, parts["alerts"]).calls == 1
    assert cast(_Stream, parts["stream"]).calls == 1
    assert cast(_Readiness, parts["readiness"]).calls == 1
    assert result.egress_changed is True
    assert result.proxy == "http://127.0.0.1:7890"
    assert result.proxy_generation == 2
    assert result.market_status == "ok"
    assert result.model_status == "connected"


def test_reconnect_reports_when_the_egress_is_unchanged() -> None:
    service, _parts = _service(egress_changed=False)

    result = service.reconnect()

    assert result.egress_changed is False
    assert result.market_status == "ok"
