"""行情流服务：订阅契约、客户端队列、快照替换与 WebSocket 生命周期。"""

from __future__ import annotations

import json
import queue
import time
from collections.abc import Callable
from typing import Any, cast

from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.proxy import ProxyRuntime
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market.market_stream_protocol import parse_control_error, stream_diff
from prophex_gateway.services.market.market_stream_service import MarketStreamService
from prophex_gateway.services.market.stream_client_queue import StreamClientQueue
from prophex_gateway.services.market.stream_health import STREAM_SILENCE_THRESHOLD_SECONDS


def _poll_event(client_queue: StreamClientQueue, timeout: float = 1.0) -> dict[str, object] | None:
    try:
        return client_queue.get(timeout=timeout)
    except queue.Empty:
        return None


class _NoOpMarketCache:
    """MarketCache stub that discards all stream ticker updates."""

    def apply_stream_ticker(self, symbol: str, *, price: str, change_pct: str) -> None:
        pass

    def apply_stream_kline(self, symbol: str, timeframe: str, point: object, closed: bool) -> None:
        pass


def test_market_stream_normalizes_ticker_and_kline_events() -> None:
    class MarketCache:
        def __init__(self) -> None:
            self.values: list[tuple[str, str, str]] = []

        def apply_stream_ticker(self, symbol: str, *, price: str, change_pct: str) -> None:
            self.values.append((symbol, price, change_pct))

        def apply_stream_kline(
            self, symbol: str, timeframe: str, point: object, closed: bool
        ) -> None:
            pass

    market = MarketCache()
    service = MarketStreamService(cast(MarketService, market), stream_url="wss://example.invalid")
    client_id, client_queue = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])
    service.handle_raw_event('{"data":{"e":"24hrTicker","s":"BTCUSDT","c":"100","P":"1.5"}}')
    service.handle_raw_event(
        '{"data":{"e":"kline","s":"BTCUSDT","k":{"i":"1h","t":1760000000000,"o":"99","h":"101","l":"98","c":"100","v":"9","x":false}}}'
    )

    events = [_poll_event(client_queue) for _ in range(5)]
    assert market.values == [("BTCUSDT", "100", "1.5")]
    assert any(event and event["type"] == "ticker" for event in events)
    assert any(event and event["type"] == "kline" for event in events)
    # 两个下游各有各的形状，且是**刻意**不同——
    # 缓存拿原值（`market_symbol_service` 读的时候才 format，先格式化会二次格式化成 "--"），
    # 发给浏览器的ticker则带着与 REST 同一个形状，前端不必再手工拼 "%"。
    ticker_event = next(event for event in events if event and event["type"] == "ticker")
    assert ticker_event["change_24h"] == "+1.50%"


def test_market_stream_does_not_leak_cached_events_before_or_across_subscriptions() -> None:
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )
    first_id, first_queue = service.open_client()
    service.subscribe(first_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])
    service.handle_raw_event('{"data":{"e":"24hrTicker","s":"BTCUSDT","c":"100","P":"1"}}')

    second_id, second_queue = service.open_client()
    initial = _poll_event(second_queue, timeout=0.01)
    assert initial is not None and initial["type"] == "connection"
    assert _poll_event(second_queue, timeout=0.01) is None

    service.subscribe(second_id, symbol="ETHUSDT", timeframe="1h", watchlist_symbols=["ETHUSDT"])
    snapshot = _poll_event(second_queue, timeout=0.01)
    assert snapshot is not None and snapshot["type"] == "snapshot"
    assert snapshot["tickers"] == []
    service.handle_raw_event('{"data":{"e":"24hrTicker","s":"ETHUSDT","c":"200","P":"2"}}')

    second_event = _poll_event(second_queue, timeout=0.01)
    assert second_event is not None and second_event["symbol"] == "ETHUSDT"
    first_events = [_poll_event(first_queue, timeout=0.01) for _ in range(3)]
    assert not any(event and event.get("symbol") == "ETHUSDT" for event in first_events)


def test_market_stream_drops_invalid_watchlist_symbols() -> None:
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )
    client_id, _ = service.open_client()
    service.subscribe(
        client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["", "<bad>", "ETHUSDT"]
    )

    # 清单里多了 `btcusdt@ticker`：**图表标的自己也要 ticker**（流连着时行情摘要栏的现价与 24h
    # 只能靠它），那条流与它在不在自选里无关。
    assert service.build_streams() == ["btcusdt@kline_1h", "btcusdt@ticker", "ethusdt@ticker"]


def test_market_stream_subscribes_the_chart_symbols_ticker_too() -> None:
    """图表标的不在自选里时，它的 ticker 也要订、也要送。

    流连着的时候行情摘要栏不再靠 REST 轮询，而 `@ticker` 此前只为自选订：于是"查一个没加自选的
    标的开图"会出现"蜡烛在动、顶部价格与 24h 不动"。这条与上面那条清单是同一条事实的两个面——
    订阅集合里要有它（上游那侧），逐客户端过滤那一层也要放它过去（`_client_accepts_event_locked`）。
    """
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )
    client_id, client_queue = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["ETHUSDT"])

    assert "btcusdt@ticker" in service.build_streams()
    service.handle_raw_event('{"data":{"e":"24hrTicker","s":"BTCUSDT","c":"100","P":"1.5"}}')

    ticker = _drain_until(client_queue, "ticker", timeout=0.5)
    assert ticker is not None and ticker["symbol"] == "BTCUSDT"


def test_market_stream_prunes_snapshots_after_a_subscription_closes() -> None:
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )
    client_id, _ = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["ETHUSDT"])
    service.handle_raw_event('{"data":{"e":"24hrTicker","s":"ETHUSDT","c":"100","P":"1"}}')
    service.handle_raw_event(
        '{"data":{"e":"kline","s":"BTCUSDT","k":{"i":"1h","t":1760000000000,"o":"99","h":"101","l":"98","c":"100","v":"9","x":false}}}'
    )

    service.close_client(client_id)

    # Pruning is observable: a new client sees an empty snapshot.
    new_id, new_queue = service.open_client()
    service.subscribe(new_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["ETHUSDT"])
    snapshot = _poll_event(new_queue, timeout=0.01)
    assert snapshot is not None and snapshot["type"] == "snapshot"
    assert snapshot["tickers"] == []
    assert snapshot["klines"] == []


def test_market_stream_ignores_events_from_a_replaced_subscription() -> None:
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )
    client_id, _ = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["ETHUSDT"])
    service.subscribe(client_id, symbol="SOLUSDT", timeframe="4h", watchlist_symbols=["XRPUSDT"])
    service.handle_raw_event('{"data":{"e":"24hrTicker","s":"ETHUSDT","c":"100","P":"1"}}')
    service.handle_raw_event(
        '{"data":{"e":"kline","s":"BTCUSDT","k":{"i":"1h","t":1760000000000,"o":"99","h":"101","l":"98","c":"100","v":"9","x":false}}}'
    )

    # Events for the replaced subscription are not retained.
    new_id, new_queue = service.open_client()
    service.subscribe(new_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["ETHUSDT"])
    snapshot = _poll_event(new_queue, timeout=0.01)
    assert snapshot is not None and snapshot["type"] == "snapshot"
    assert snapshot["tickers"] == []
    assert snapshot["klines"] == []


def test_market_stream_replaces_a_client_queue_with_the_current_snapshot() -> None:
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )
    client_id, client_queue = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["ETHUSDT"])
    service.handle_raw_event('{"data":{"e":"24hrTicker","s":"ETHUSDT","c":"100","P":"1"}}')

    service.subscribe(client_id, symbol="SOLUSDT", timeframe="4h", watchlist_symbols=["XRPUSDT"])
    event = _poll_event(client_queue)

    assert event is not None
    assert event["type"] == "snapshot"
    assert event["tickers"] == []
    assert _poll_event(client_queue, timeout=0.01) is None


def test_market_stream_does_not_switch_an_unknown_timeframe_to_one() -> None:
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )
    client_id, client_queue = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])
    snapshot = _poll_event(client_queue, timeout=0.01)
    assert snapshot is not None and snapshot["type"] == "snapshot"
    assert _poll_event(client_queue, timeout=0.01) is None

    # 认不出的周期曾被悄悄换成 "1h"：界面按它请求的周期给图打标，于是"标着 5m 的图"会收到 1h 的
    # K 线，而订阅键已经是 1h ——客户端过滤比的就是这个归一化值，下游谁都不会察觉。现在整帧不算数。
    service.subscribe(client_id, symbol="SOLUSDT", timeframe="5m", watchlist_symbols=["BTCUSDT"])
    assert _poll_event(client_queue, timeout=0.01) is None

    service.handle_raw_event(
        '{"data":{"e":"kline","s":"SOLUSDT","k":{"i":"1h","t":1760000000000,"o":"99","h":"101","l":"98","c":"100","v":"9","x":false}}}'
    )
    assert _poll_event(client_queue, timeout=0.01) is None

    # 反方向：不是"这个客户端整个坏了"——原来那条 BTCUSDT/1h 仍然在收。
    service.handle_raw_event(
        '{"data":{"e":"kline","s":"BTCUSDT","k":{"i":"1h","t":1760000000000,"o":"99","h":"101","l":"98","c":"100","v":"9","x":false}}}'
    )
    event = _poll_event(client_queue, timeout=0.01)
    assert event is not None and event["type"] == "kline"
    assert event["symbol"] == "BTCUSDT" and event["timeframe"] == "1h"


# ---------------------------------------------------------------------------
# WebSocket lifecycle (3.5)
# ---------------------------------------------------------------------------


def _drain_until(
    client_queue: StreamClientQueue, event_type: str, *, timeout: float = 3
) -> dict[str, Any] | None:
    """Drain non-matching events, return the first matching one (or None on timeout)."""
    deadline = timeout
    while True:
        try:
            event = client_queue.get(timeout=deadline)
        except queue.Empty:
            return None
        if event.get("type") == event_type:
            return event
        deadline = timeout


def _wait_until(predicate: Callable[[], bool], *, timeout: float = 5.0) -> bool:
    """轮询等待（10ms 一步），超时回 `False`。

    不用 `Condition.wait_for` 是因为这里等的东西没有通知点：假连接的 `sent` 由服务线程追加，
    "长度变了"本身就是信号。10ms 的粒度远细于被测的那一拍（`RECEIVE_TICK_SECONDS`）。
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def _control_methods(connection: _FakeStreamConnection) -> list[tuple[str, list[str]]]:
    """这条连接上收到的控制消息，按发送顺序。"""
    return [(item["method"], item["params"]) for item in connection.sent]


class _FakeStreamConnection:
    """Controllable WebSocket stub: feed events via recv_queue, poison with None.

    它同时收下 `send` 的原文（`sent`）：订阅变更**不再拆连接**，所以"这条连接上发了哪两条控制
    消息"就是那件事唯一的可观测面——连接数不再是判据。
    """

    def __init__(self) -> None:
        self.recv_queue: queue.Queue[str | None] = queue.Queue()
        self.sent: list[dict[str, Any]] = []
        self.closed = False

    def recv(self, timeout: float = 1) -> str:
        try:
            item = self.recv_queue.get(timeout=timeout)
        except queue.Empty as exc:
            raise TimeoutError from exc
        if item is None:
            raise ConnectionError("simulated disconnect")
        return item

    def send(self, payload: str) -> None:
        self.sent.append(json.loads(payload))

    def close(self) -> None:
        self.closed = True
        # 真实 socket 关闭会让阻塞中的 recv 立刻抛错；桩件用一条 poison 帧表达同一件事，
        # 否则"用户点重连"在测试里要等到下一个 0.2s 超时才被看见。
        self.recv_queue.put(None)


def test_market_stream_lifecycle_updates_subscriptions_on_the_live_connection() -> None:
    """订阅变更留在**同一条连接**上；只有真断线才重连。

    这条用例此前钉的是相反的语义（"改订阅会造出第二条连接"）：那时 `subscribe` 会拆掉连接、
    再按新集合重建，换周期因此有一段一秒级的推送空窗。现在差分经 `SUBSCRIBE` / `UNSUBSCRIBE`
    落在已开的连接上，所以判据从"连接数变了"换成"**那条连接上收到了哪两条控制消息**"，
    并顺带钉住"订阅变更不产生连接状态翻转"（界面徽章不闪）。
    """
    connections: list[_FakeStreamConnection] = []

    def factory(url: str) -> _FakeStreamConnection:
        connection = _FakeStreamConnection()
        connections.append(connection)
        return connection

    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()),
        stream_url="wss://example.invalid",
        connection_factory=factory,
    )
    client_id, client_queue = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])

    service.start()
    try:
        assert _wait_until(lambda: len(connections) >= 1), "连接没有建立"
        connection = connections[0]
        # 消息队列自带缓冲：不必 sleep 等 `_receive_loop` 就位——`_drain_until` 会确定性等到事件。
        connection.recv_queue.put('{"data":{"e":"24hrTicker","s":"BTCUSDT","c":"100","P":"1.5"}}')
        ticker = _drain_until(client_queue, "ticker", timeout=3)
        assert ticker is not None and ticker["price"] == "100"
        # 两族各来一帧：只喂 ticker 的话，kline 那一族仍是"一帧都没收到"。
        connection.recv_queue.put(
            '{"data":{"e":"kline","s":"BTCUSDT",'
            '"k":{"i":"1h","t":1750000000000,"o":"1","h":"2","l":"0.5","c":"1.5","v":"10","x":false}}}'
        )
        assert _drain_until(client_queue, "kline", timeout=3) is not None
        # 帧真的从这条连接上过来了 ⇒ 送达报告此刻必须是 ok（"连着"与"在送"是两条判据的实证）。
        assert service.delivery_report().ok is True

        # 换周期：kline 流换一条，ticker 也跟着换（ETHUSDT 成了图表标的，BTCUSDT 仍在自选里）。
        service.subscribe(
            client_id, symbol="ETHUSDT", timeframe="4h", watchlist_symbols=["BTCUSDT"]
        )
        assert _wait_until(lambda: len(connection.sent) >= 2), (
            f"控制消息没发出来：{connection.sent}"
        )
        assert _control_methods(connection) == [
            ("SUBSCRIBE", ["ethusdt@kline_4h", "ethusdt@ticker"]),
            ("UNSUBSCRIBE", ["btcusdt@kline_1h"]),
        ]
        assert len(connections) == 1, "订阅变更不该拆连接"
        assert not connection.closed

        # 状态不翻：没有任何 connecting / reconnecting 事件被送到这个客户端。
        events: list[dict[str, Any]] = []
        while (event := _poll_event(client_queue, timeout=0.01)) is not None:
            events.append(event)
        assert not any(
            item.get("type") == "connection" and item.get("status") != "connected"
            for item in events
        ), f"订阅变更不该产生连接状态翻转：{events}"

        # 真断线仍然重连，重连后按当时的期望集合建流并继续送 K 线。
        connection.recv_queue.put(None)
        assert _wait_until(lambda: len(connections) >= 2), "断线没有触发重连"

        connections[1].recv_queue.put(
            '{"data":{"e":"kline","s":"ETHUSDT","k":{"i":"4h","t":1760000000000,"o":"99","h":"101","l":"98","c":"100","v":"9","x":false}}}'
        )
        kline = _drain_until(client_queue, "kline", timeout=3)
        assert kline is not None and kline["timeframe"] == "4h"
    finally:
        service.stop()

    assert connection.closed
    assert connections[1].closed


def test_market_stream_user_reconnect_rebuilds_the_connection() -> None:
    """用户显式重连：当前 socket 立刻退场，新连接按同一订阅集合重建。"""
    connections: list[_FakeStreamConnection] = []

    def factory(url: str) -> _FakeStreamConnection:
        connection = _FakeStreamConnection()
        connections.append(connection)
        return connection

    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()),
        stream_url="wss://example.invalid",
        connection_factory=factory,
    )
    client_id, _ = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=[])
    service.start()
    try:
        assert _wait_until(lambda: len(connections) >= 1), "连接没有建立"
        service.request_reconnect()
        assert _wait_until(lambda: len(connections) >= 2), "用户重连没有重建上游连接"
        assert connections[0].closed is True
        assert connections[1].closed is False
    finally:
        service.stop()


def test_market_stream_rebuilds_when_the_proxy_generation_moves() -> None:
    """代理计划换代后，流在下一拍自己退场重建，不需要任何人触发别的轮询。

    网关先起、Clash 后开时，出口的变化只活在 ProxyRuntime 里：这条用例钉住"流的
    代际检查自足"——观察代际必须当场读到最新计划，不能指望行情侧恰好轮询过。
    """

    class _FlippingProxyRuntime:
        """代际先稳定、随后翻新的桩：模拟"网关起来之后用户才打开 Clash 的系统代理"。"""

        def __init__(self) -> None:
            self._flipped = False

        def flip(self) -> None:
            self._flipped = True

        @property
        def generation(self) -> int:
            return 2 if self._flipped else 1

        def websocket_proxy(self) -> str | None:
            return "http://127.0.0.1:7890" if self._flipped else None

    connections: list[_FakeStreamConnection] = []

    def factory(url: str) -> _FakeStreamConnection:
        connection = _FakeStreamConnection()
        connections.append(connection)
        return connection

    proxy = _FlippingProxyRuntime()
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()),
        stream_url="wss://example.invalid",
        connection_factory=factory,
        proxy_runtime=cast(ProxyRuntime, proxy),
    )
    client_id, _ = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=[])
    service.start()
    try:
        assert _wait_until(lambda: len(connections) >= 1), "连接没有建立"
        proxy.flip()
        assert _wait_until(lambda: len(connections) >= 2), "代理换代后流没有自行重建"
        assert connections[0].closed is True
        assert connections[1].closed is False
    finally:
        service.stop()


def test_market_stream_reconnects_when_the_upstream_goes_silent() -> None:
    """连着却不送帧不能一直挂着：超过门槛就断开重连，而不是让图冻着。"""
    connections: list[_FakeStreamConnection] = []

    def factory(url: str) -> _FakeStreamConnection:
        connection = _FakeStreamConnection()
        connections.append(connection)
        return connection

    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()),
        stream_url="wss://example.invalid",
        connection_factory=factory,
    )
    client_id, _ = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=[])
    service.start()
    try:
        assert _wait_until(lambda: len(connections) >= 1 and service._connected_at is not None), (
            "连接没有建立"
        )
        # 一帧都没来，且连接已经超过静默门槛：下一拍必须自我重连。
        service._connected_at = time.monotonic() - STREAM_SILENCE_THRESHOLD_SECONDS - 1
        assert _wait_until(lambda: len(connections) >= 2), "静默上游没有触发重连"
    finally:
        service.stop()


def test_market_stream_drops_oldest_event_when_client_queue_is_full() -> None:
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )
    client_id, client_queue = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])

    # 同标的未消费 ticker 就地合并，不挤掉 snapshot。
    for i in range(260):
        service.handle_raw_event(f'{{"data":{{"e":"24hrTicker","s":"BTCUSDT","c":"{i}","P":"0"}}}}')
    # 连续推进 260 根已收盘 K 线以触发 256 上限淘汰最旧项且不阻塞上游。
    for i in range(260):
        ts_ms = 1760000000000 + i * 3600000
        service.handle_raw_event(
            f'{{"data":{{"e":"kline","s":"BTCUSDT","k":{{"i":"1h","t":{ts_ms},"o":"1","h":"2","l":"1","c":"{i}","v":"1","x":true}}}}}}'
        )

    events: list[dict[str, Any]] = []
    while True:
        event = _poll_event(client_queue, timeout=0.01)
        if event is None:
            break
        events.append(event)

    assert len(events) == 256, "queue should be bounded at maxsize capacity"
    kline_events = [e for e in events if e.get("type") == "kline"]
    assert kline_events[-1]["point"]["close"] == "259"


# ---------------------------------------------------------------------------
# 订阅的控制面：差分、节流与上游拒绝
# ---------------------------------------------------------------------------


def test_stream_diff_reports_both_directions_in_a_stable_order() -> None:
    added, removed = stream_diff(
        frozenset({"btcusdt@kline_1h", "ethusdt@ticker"}),
        frozenset({"ethusdt@ticker", "solusdt@kline_1d"}),
    )

    assert added == ("solusdt@kline_1d",)
    assert removed == ("btcusdt@kline_1h",)


def test_control_error_parsing_never_eats_a_market_event() -> None:
    """`code` / `msg` 两个键本身不足以判定"这是控制帧"——行情事件永远优先。

    少了 `"e"` 那条守卫，日后任何一种新事件只要恰好带这两个键就会被当成"订阅被拒"吃掉，
    而"事件被静默吞掉"正是本仓吃过几次亏的形状：宁可漏认一条控制错误（它只影响日志），
    不可误吃一条行情。
    """
    assert parse_control_error({"code": 2, "msg": "Unknown variant", "id": 7}) is not None
    assert parse_control_error({"result": None, "id": 7}) is None
    assert parse_control_error({"e": "kline", "code": 2, "msg": "coincidence"}) is None
    assert parse_control_error({"code": "2", "msg": "Unknown variant"}) is None


def test_market_stream_logs_an_upstream_control_rejection() -> None:
    """上游拒绝一条控制消息要留痕（此前完全静默），而它不是发给浏览器的行情事件。"""
    warnings: list[str] = []

    class LogSpy:
        def warning(self, source: str, message: str, **kwargs: Any) -> None:
            warnings.append(message)

    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()),
        stream_url="wss://example.invalid",
        log_service=cast(LogService, LogSpy()),
    )
    client_id, client_queue = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])
    _drain_until(client_queue, "snapshot", timeout=0.5)

    service.handle_raw_event('{"code":2,"msg":"Unknown variant","id":7}')

    assert _poll_event(client_queue, timeout=0.01) is None
    assert any("code=2" in message and "id=7" in message for message in warnings), warnings


def test_a_rejected_control_message_is_named_and_unapplied() -> None:
    """拒了要能查出「是哪几条流」、把它们从「已应用」里摘掉（下一拍重发）、并退避。

    这条路上只有一句 warning 与"集合照旧算已应用"：那几条流此后再也不会被重订
    （`desired == _applied_streams` 恒成立），而日志里也不知道是哪几条——"某条流没订上"只能靠
    "它就是不来数据"去猜，那条推断离原因很远。
    """
    warnings: list[str] = []

    class LogSpy:
        def warning(self, source: str, message: str, **kwargs: Any) -> None:
            warnings.append(message)

    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()),
        stream_url="wss://example.invalid",
        log_service=cast(LogService, LogSpy()),
    )
    applied_before = frozenset({"btcusdt@ticker"})
    service._applied_streams = applied_before
    sent: list[str] = []
    service._send_control(sent.append, "SUBSCRIBE", ("btcusdt@kline_4h",))
    # 发送之后才记账（与 `_apply_subscription_changes` 同序）。
    service._applied_streams = applied_before | {"btcusdt@kline_4h"}

    service.handle_raw_event('{"code":2,"msg":"Unknown variant","id":1}')

    assert service._applied_streams == applied_before, "被拒的那条要从「已应用」里摘掉"
    assert any("btcusdt@kline_4h" in message for message in warnings), warnings
    assert service._control_retry_after > 0, "退避要设上，否则被拒的那一批会每 0.5 秒重发一次"


def test_a_kline_frame_missing_a_field_is_dropped_instead_of_becoming_zero() -> None:
    """缺字段的帧**整帧丢掉**。

    从前这里是 `or "0"` 兜底，而落库那条路对 OHLCV 是**无条件覆盖**（可选列才 `COALESCE` 保旧）：
    一次缺字段的帧会把库里那根好数据写成 0，图上多一根 0 极值的 K 线、分析样本里那根被整根剔掉。
    """
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )
    client_id, client_queue = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])
    _drain_until(client_queue, "snapshot", timeout=0.5)

    # 少了 `c`（close）那一格。
    service.handle_raw_event(
        '{"data":{"e":"kline","s":"BTCUSDT",'
        '"k":{"i":"1h","t":1750000000000,"o":"1","h":"2","l":"0.5","v":"10","x":false}}}'
    )

    assert _poll_event(client_queue, timeout=0.01) is None, "缺 close 的帧不该被发出去"


def test_market_stream_holds_a_subscription_change_off_until_the_next_tick() -> None:
    """紧挨着的两次变更只发**最后那一次**的目标集合，中间态根本不出现。

    上游对 JSON 消息有 ≤5 条/秒 的硬限制（超了直接断连），把每次变更排队发出去就会打满它。
    这里把节流时钟回拨来替代 sleep：要断言的是**合并**，不是等待。
    """
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )
    connection = _FakeStreamConnection()
    client_id, _ = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])

    assert service._apply_subscription_changes(connection) is True
    assert _control_methods(connection) == [("SUBSCRIBE", ["btcusdt@kline_1h", "btcusdt@ticker"])]

    # 两次变更撞在节流窗口里：这一拍什么都不发。
    service.subscribe(client_id, symbol="ETHUSDT", timeframe="4h", watchlist_symbols=["BTCUSDT"])
    service.subscribe(client_id, symbol="SOLUSDT", timeframe="1d", watchlist_symbols=["BTCUSDT"])
    assert service._apply_subscription_changes(connection) is True
    assert len(connection.sent) == 1, f"节流没生效：{connection.sent}"

    # 下一拍（把节流时钟回拨）发出的是**最后一次**那个目标集合，ETHUSDT 那个中间态不出现。
    service._last_control_at = 0.0
    assert service._apply_subscription_changes(connection) is True
    assert _control_methods(connection) == [
        ("SUBSCRIBE", ["btcusdt@kline_1h", "btcusdt@ticker"]),
        ("SUBSCRIBE", ["solusdt@kline_1d", "solusdt@ticker"]),
        ("UNSUBSCRIBE", ["btcusdt@kline_1h"]),
    ]


def test_market_stream_reports_when_no_subscription_is_left() -> None:
    """最后一个订阅走掉时差分那层如实回 `False`，而且**不发退订**：关连接本身就等于退订全部。"""
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()), stream_url="wss://example.invalid"
    )
    connection = _FakeStreamConnection()
    client_id, _ = service.open_client()
    service.subscribe(client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT"])
    assert service._apply_subscription_changes(connection) is True

    service.close_client(client_id)

    assert service.build_streams() == []
    assert service._apply_subscription_changes(connection) is False
    assert len(connection.sent) == 1, "收工那条路不该再发消息"


def test_market_stream_reconnect_gap_listener_runs_independently_per_symbol() -> None:
    """断流重连后必须按标的逐个在各自首帧到达时触发离线补核，不得被首个标的提前销账。"""
    connections: list[_FakeStreamConnection] = []

    def factory(url: str) -> _FakeStreamConnection:
        connection = _FakeStreamConnection()
        connections.append(connection)
        return connection

    recovered: list[str] = []
    service = MarketStreamService(
        cast(MarketService, _NoOpMarketCache()),
        stream_url="wss://example.invalid",
        connection_factory=factory,
    )

    class _RecoveryConsumer:
        def streams(self) -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
            return frozenset(), frozenset()

        def on_event(self, _event: dict[str, object]) -> None:
            pass

        def on_symbol_recovered(self, symbol: str) -> None:
            recovered.append(symbol)

        def on_status_changed(self, _status: str) -> None:
            pass

    service.register_consumer(_RecoveryConsumer())
    client_id, _ = service.open_client()
    service.subscribe(
        client_id, symbol="BTCUSDT", timeframe="1h", watchlist_symbols=["BTCUSDT", "ETHUSDT"]
    )
    service.start()
    try:
        assert _wait_until(lambda: len(connections) >= 1)
        # 触发一次真实断线重连。
        connections[0].recv_queue.put(None)
        assert _wait_until(lambda: len(connections) >= 2)
        assert _wait_until(lambda: "ETHUSDT" in service._pending_recovery_symbols)

        # ETHUSDT 首帧先到：仅补核 ETHUSDT，BTCUSDT 仍在待补核集合中。
        connections[1].recv_queue.put(
            '{"data":{"e":"24hrTicker","s":"ETHUSDT","c":"2100","P":"1.0"}}'
        )
        assert _wait_until(lambda: recovered == ["ETHUSDT"])
        assert "BTCUSDT" in service._pending_recovery_symbols

        # BTCUSDT 首帧稍后到达：独立触发 BTCUSDT 离线补核；后续帧不重复触发。
        connections[1].recv_queue.put(
            '{"data":{"e":"24hrTicker","s":"BTCUSDT","c":"70000","P":"2.0"}}'
        )
        connections[1].recv_queue.put(
            '{"data":{"e":"24hrTicker","s":"BTCUSDT","c":"70100","P":"2.1"}}'
        )
        assert _wait_until(lambda: recovered == ["ETHUSDT", "BTCUSDT"])
        assert service._pending_recovery_symbols == set()
    finally:
        service.stop()
