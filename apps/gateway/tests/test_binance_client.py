from __future__ import annotations

import json
from unittest import mock

import httpx
import pytest

from prophex_gateway.services.infra.proxy import ProxyResolver, ProxyRuntime
from prophex_gateway.services.market.binance_client import BinanceClient, BinanceClientError
from prophex_gateway.services.market.refresh_backoff import MarketRefreshBackoff


def _client_answering(
    payload: object, *, status_code: int = 200, raw_body: str | None = None
) -> BinanceClient:
    """只把**网络那一层**换成 mock 传输：`_request_with_retry` 是真的，判据也是真的。

    工厂注入发生在连接池构造时，生产代码里没有给测试留后门字段。
    """

    def handler(request: httpx.Request) -> httpx.Response:
        body = raw_body if raw_body is not None else json.dumps(payload)
        return httpx.Response(status_code, content=body.encode())

    return BinanceClient(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )


def test_get_ticker_24h_maps_trade_count() -> None:
    """DR-2 见证：get_ticker_24h 必须把上游 count 映射为 trade_count。

    回退（不补该键）会让快照 trade_count_24h 恒为 None——与 get_symbol_ticker
    的不一致，也是观察「trade_count_24h 恒 None」直接原因。
    """
    client = BinanceClient()
    with (
        mock.patch.object(
            client,
            "_request_with_retry",
            return_value=[
                {
                    "symbol": "BTCUSDT",
                    "lastPrice": "100",
                    "priceChangePercent": "1.5",
                    "volume": "1000",
                    "quoteVolume": "100000",
                    "count": "12345",
                },
                {
                    "symbol": "ETHUSDT",
                    "lastPrice": "10",
                    "priceChangePercent": "-0.5",
                    "volume": "200",
                    "quoteVolume": "2000",
                    "count": "77",
                },
            ],
        ),
    ):
        tickers = client.get_ticker_24h()
    assert tickers["BTCUSDT"]["trade_count"] == "12345"
    assert tickers["ETHUSDT"]["trade_count"] == "77"


def test_an_empty_klines_window_is_an_answer_not_a_failure() -> None:
    """窗口整段落在合约最早那根之前时，上游回 `200 + []`——那是"这一段没有数据"。

    旧判据把它读成 `empty_payload`：`全部` 深度的第一次请求正打在这里，于是整段下载在第一个缺口上
    失败、同一段里真实的洞一根都没取到（"完成段数 0/33"）。这一条钉住客户端这一侧：K 线端点放行
    空数组，其余端点一个字不变（下一条钉住那个"不变"）。
    """
    client = _client_answering([])

    assert client.get_klines("BTCUSDT", interval="1h", limit=1000) == []


def test_the_shared_empty_payload_guard_still_rejects_an_empty_array_elsewhere() -> None:
    """放行是**按端点**给的：别的端点拿到空数组仍然是故障——否则会拿一个空结果编出结论来。"""
    client = _client_answering([])

    with pytest.raises(BinanceClientError) as excinfo:
        client.get_ticker_24h()

    assert excinfo.value.code == "empty_payload"


def test_a_klines_payload_that_is_not_an_array_is_still_rejected() -> None:
    client = _client_answering({"code": -1121})

    with pytest.raises(BinanceClientError) as excinfo:
        client.get_klines("BTCUSDT", interval="1h", limit=5)

    assert excinfo.value.code == "invalid_klines_payload"


def test_a_payload_that_is_neither_object_nor_array_is_still_rejected() -> None:
    client = _client_answering("x")  # JSON 字符串：既不是对象也不是数组

    with pytest.raises(BinanceClientError) as excinfo:
        client.get_klines("BTCUSDT", interval="1h", limit=5)

    assert excinfo.value.code == "invalid_payload_shape"


def test_a_body_that_is_not_json_is_rejected_as_such() -> None:
    """代理/边缘回一页 HTML 时不许被读成"空窗口"——这是放行那条边界最要紧的一半。"""
    client = _client_answering(None, raw_body="<html>502 Bad Gateway</html>")

    with pytest.raises(BinanceClientError) as excinfo:
        client.get_klines("BTCUSDT", interval="1h", limit=5)

    assert excinfo.value.code == "invalid_json_response"


def test_a_proxy_failure_fails_fast_and_never_leaks_credentials() -> None:
    """代理不在时重试只是白等：一次就抛出，且 detail 里没有代理凭据。"""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ProxyError("proxy=http://user:secret@127.0.0.1:7890 refused")

    client = BinanceClient(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )

    with pytest.raises(BinanceClientError) as excinfo:
        client.get_klines("BTCUSDT", interval="1h", limit=5)

    assert excinfo.value.code == "proxy_error"
    assert "secret" not in str(excinfo.value)
    assert calls == 1
    client.shutdown()


def test_a_rate_limit_response_preserves_retry_after_for_the_backoff() -> None:
    proxies: dict[str, str] = {}
    client = BinanceClient(
        proxy_runtime=ProxyRuntime(ProxyResolver(getproxies=lambda: proxies)),
        client_factory=lambda: httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    429, headers={"Retry-After": "42"}, text="{}", request=request
                )
            )
        ),
    )

    with pytest.raises(BinanceClientError) as excinfo:
        client.get_ticker_24h()

    assert excinfo.value.retry_after_seconds == 42.0
    backoff = MarketRefreshBackoff()
    message = backoff.record(excinfo.value)
    assert message == "binance_rate_limited_retry_after_42s"
    assert backoff.retry_after_seconds("direct") == pytest.approx(42, abs=1)
    client.shutdown()


def test_snapshot_endpoints_attempt_upstream_exactly_once() -> None:
    """取证端点单次尝试：用户点重试时用户自己就是重试，级联只会把"没反应"挂满半分钟。"""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503, text="{}")

    client = BinanceClient(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )

    with pytest.raises(BinanceClientError) as excinfo:
        client.get_usdtm_symbols()

    assert excinfo.value.code == "http_503"
    assert calls == 1
    client.shutdown()


def test_egress_fingerprint_follows_the_proxy_plan() -> None:
    """出口指纹读的是当前代理计划，不是环境变量——退避判据与客户端看到同一份事实。"""
    proxies: dict[str, str] = {}
    runtime = ProxyRuntime(ProxyResolver(getproxies=lambda: proxies))
    client = BinanceClient(proxy_runtime=runtime)

    assert client.egress_fingerprint == "direct"
    proxies["https"] = "http://127.0.0.1:7890"
    runtime.refresh()
    assert client.egress_fingerprint == "127.0.0.1:7890"
    client.shutdown()


def test_get_spot_klines_prefers_data_api_vision_and_falls_back_on_451() -> None:
    """现货 K 线默认优先免 451 的 data-api.binance.vision，遇 451/网络错时单次回退 api.binance.com。"""
    hosts: list[str] = []
    sample = [
        [1_700_000_000_000, "100", "105", "95", "102", "50", 0, "5100", 40, "26", "2652", "0"]
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.host == "data-api.binance.vision":
            return httpx.Response(451, text="restricted")
        return httpx.Response(200, content=json.dumps(sample).encode())

    client = BinanceClient(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )
    try:
        rows = client.get_spot_klines("BTCUSDT", interval="1h", limit=5)
        assert len(rows) == 1
        assert rows[0]["taker_buy_quote_volume"] == "2652"
        assert hosts == ["data-api.binance.vision", "api.binance.com"]
    finally:
        client.shutdown()


def test_get_spot_klines_caches_400_without_calling_fallback() -> None:
    """现货不存在（HTTP 400）立即缓存跳过，不再向回退主站重复探测。"""
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(400, content=json.dumps({"code": -1121}).encode())

    client = BinanceClient(
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler))
    )
    try:
        assert client.get_spot_klines("1000BONKUSDT", interval="1h", limit=5) == []
        assert client.get_spot_klines("1000BONKUSDT", interval="1h", limit=5) == []
        assert hosts == ["data-api.binance.vision"]
    finally:
        client.shutdown()
