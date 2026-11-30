from __future__ import annotations

from collections.abc import Callable
from typing import cast

import httpx
import pytest

from prophex_gateway.services.infra.http_client_pool import HttpClientPool
from prophex_gateway.services.infra.proxy import (
    ProxyResolver,
    ProxyRuntime,
    proxy_egress_fingerprint,
    redact_proxy_credentials,
    redact_proxy_url,
)


class _FakeClient:
    def __init__(self) -> None:
        self.closed = False
        self.requests: list[str] = []

    def get(self, url: str) -> str:
        self.requests.append(url)
        return url

    def close(self) -> None:
        self.closed = True


def test_proxy_resolver_uses_system_https_proxy_and_redacts_credentials() -> None:
    resolver = ProxyResolver(getproxies=lambda: {"https": "http://user:pass@127.0.0.1:7890"})
    plan = resolver.resolve()

    assert plan.url == "http://user:pass@127.0.0.1:7890"
    assert plan.display == "http://127.0.0.1:7890"
    assert plan.egress_fingerprint == "127.0.0.1:7890"
    assert "user:pass" not in repr(plan)


def test_proxy_resolver_falls_back_to_direct() -> None:
    plan = ProxyResolver(getproxies=lambda: {}).resolve()

    assert plan.url is None
    assert plan.display == "direct"
    assert plan.egress_fingerprint == "direct"


def test_proxy_runtime_rereads_the_system_proxy_on_every_observation() -> None:
    """系统代理是外部事实：每次观察都当场重读，出口变了立刻换代——后开代理自愈的根。"""
    proxies: dict[str, str] = {}
    runtime = ProxyRuntime(ProxyResolver(getproxies=lambda: proxies))
    first = runtime.current()

    proxies["https"] = "http://127.0.0.1:7890"
    second = runtime.current()
    assert second.egress_fingerprint == "127.0.0.1:7890"
    assert second.generation == first.generation + 1

    third = runtime.current()
    assert third.generation == second.generation, "出口没变不换代"


def test_proxy_runtime_refresh_always_rebuilds_the_generation() -> None:
    """显式重连语义：重读之外无条件换代——出口没变也要把连接重建一遍。"""
    proxies: dict[str, str] = {"https": "http://127.0.0.1:7890"}
    runtime = ProxyRuntime(ProxyResolver(getproxies=lambda: proxies))
    first = runtime.current()

    second = runtime.refresh()
    assert second.egress_fingerprint == first.egress_fingerprint
    assert second.generation == first.generation + 1


def test_proxy_helpers() -> None:
    assert redact_proxy_url("127.0.0.1:7890") == "http://127.0.0.1:7890"
    assert redact_proxy_url("http://u:p@host:1/path?q=1") == "http://host:1"
    assert proxy_egress_fingerprint("http://u:p@host:1/path") == "host:1"
    assert "u:p" not in redact_proxy_credentials("proxy=http://u:p@host:1 failed")


def test_pool_keeps_an_in_flight_generation_alive_until_release() -> None:
    clients: list[_FakeClient] = []

    def factory() -> _FakeClient:
        client = _FakeClient()
        clients.append(client)
        return client

    pool = HttpClientPool(cast(Callable[[], httpx.Client], factory))
    with pool.lease() as first:
        first.get("one")
        pool.reconfigure()
        assert clients[0].closed is False
        with pool.lease() as second:
            assert cast(_FakeClient, second) is clients[1]
    assert clients[0].closed is True
    assert clients[1].closed is False
    pool.close()
    assert clients[1].closed is True


def test_pool_keeps_the_previous_generation_when_build_fails() -> None:
    client = _FakeClient()
    calls = 0

    def factory() -> _FakeClient:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("no client")
        return client

    pool = HttpClientPool(cast(Callable[[], httpx.Client], factory))
    with pytest.raises(RuntimeError, match="no client"):
        pool.reconfigure()
    with pool.lease() as leased:
        assert cast(_FakeClient, leased) is client
    pool.close()


def test_pool_rejects_new_leases_after_close() -> None:
    pool = HttpClientPool(lambda: httpx.Client())
    pool.close()
    with pytest.raises(RuntimeError, match="http_client_pool_closed"):
        with pool.lease():
            pass


def test_pool_rebuilds_when_the_proxy_generation_moves() -> None:
    """代理代际变了，下一个借出自动换到新出口——不等任何人点重连。"""
    clients: list[_FakeClient] = []

    def factory() -> _FakeClient:
        client = _FakeClient()
        clients.append(client)
        return client

    generation = {"value": 1}
    pool = HttpClientPool(
        cast(Callable[[], httpx.Client], factory), generation=lambda: generation["value"]
    )
    with pool.lease() as first:
        assert cast(_FakeClient, first) is clients[0]

    generation["value"] = 2
    with pool.lease() as second:
        assert cast(_FakeClient, second) is clients[1]
    assert clients[0].closed is True, "旧代无人借出后即关闭"
    pool.close()
    assert clients[1].closed is True


def test_pool_reuses_the_client_while_the_generation_is_unchanged() -> None:
    clients: list[_FakeClient] = []

    def factory() -> _FakeClient:
        client = _FakeClient()
        clients.append(client)
        return client

    pool = HttpClientPool(cast(Callable[[], httpx.Client], factory), generation=lambda: 3)
    with pool.lease() as first:
        pass
    with pool.lease() as second:
        pass
    assert len(clients) == 1
    assert first is second
    pool.close()


def test_pool_without_a_generation_provider_never_rebuilds_on_lease() -> None:
    clients: list[_FakeClient] = []

    def factory() -> _FakeClient:
        client = _FakeClient()
        clients.append(client)
        return client

    pool = HttpClientPool(cast(Callable[[], httpx.Client], factory))
    with pool.lease():
        pass
    with pool.lease():
        pass
    assert len(clients) == 1, "没有代际来源就不自动换代，换代只走显式 reconfigure"
    pool.close()
