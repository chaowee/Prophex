from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime
from typing import Callable, Literal

from prophex_gateway.contracts.generated import (
    WATCHLIST_MAX_SYMBOLS,
)
from prophex_gateway.models.system import StreamDelivery
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.proxy import ProxyRuntime, redact_proxy_credentials
from prophex_gateway.services.market.market_service import MarketService
from prophex_gateway.services.market.market_stream_frame_handler import (
    MarketStreamFrameHandler,
)
from prophex_gateway.services.market.market_stream_frames import connection_event
from prophex_gateway.services.market.market_stream_protocol import (
    UpstreamControlError,
    parse_control_error,
    stream_diff,
    stream_symbol,
    subscribed_families,
)
from prophex_gateway.services.market.stream_client_queue import (
    KlinePersistenceQueue,
    StreamClientQueue,
    StreamEvent,
)
from prophex_gateway.services.market.stream_consumer import MarketStreamConsumer
from prophex_gateway.services.market.stream_health import (
    STREAM_SILENCE_THRESHOLD_SECONDS,
    build_stream_delivery,
    is_upstream_silent,
)
from prophex_gateway.services.market.stream_subscription_hub import StreamSubscriptionHub

StreamStatus = Literal["connecting", "connected", "reconnecting", "disconnected"]
WebSocketFactory = Callable[[str], object]

#: `recv` 的节拍，也是订阅差分生效的周期上界（0.2 秒兼顾低延迟与低空转开销）。
RECEIVE_TICK_SECONDS = 0.2

#: 两条控制消息之间的最小间隔：上游限制 JSON 控制帧 ≤5 条/秒，0.5 秒将单次差分（最多 2 条）压在 4 条/秒内。
CONTROL_MIN_INTERVAL_SECONDS = 0.5

#: 上游拒绝控制消息后的全局控制节流退避（秒）。
CONTROL_REJECT_BACKOFF_SECONDS = 5.0


def _close_stream_connection(connection: object | None) -> None:
    closer = getattr(connection, "close", None)
    if callable(closer):
        try:
            closer()
        except Exception as exc:
            logging.getLogger(__name__).debug("market stream socket close error: %s", exc)


class MarketStreamService:
    """单条上游 WebSocket 承载本地所有浏览器订阅并按差分动态增减流。"""

    def __init__(
        self,
        market_service: MarketService,
        *,
        stream_url: str,
        log_service: LogService | None = None,
        connection_factory: WebSocketFactory | None = None,
        proxy_runtime: ProxyRuntime | None = None,
        max_clients: int = 64,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._market_service = market_service
        self._stream_url = stream_url.rstrip("/")
        self._log_service = log_service
        self._connection_factory = connection_factory
        self._proxy_runtime = proxy_runtime or ProxyRuntime()
        self._clock = clock
        self._lock = threading.RLock()
        self._hub = StreamSubscriptionHub(
            lock=self._lock,
            max_clients=max_clients,
            max_watchlist_symbols=WATCHLIST_MAX_SYMBOLS,
            clock=clock,
        )
        self._stop = threading.Event()
        self._reconnect_requested = threading.Event()
        self._connected_at: float | None = None
        self._connect_generation = 0
        self._changed = threading.Event()
        self._thread: threading.Thread | None = None
        self._active_connection: object | None = None
        self._applied_streams: frozenset[str] = frozenset()
        self._rejected_streams: set[str] = set()
        self._last_control_at = 0.0
        self._control_request_id = 0
        self._pending_controls: dict[int, tuple[str, tuple[str, ...]]] = {}
        self._control_retry_after = 0.0
        self._last_frame_at: datetime | None = None
        self._last_family_frame_at: dict[str, datetime] = {}
        self._last_family_monotonic: dict[str, float] = {}
        self._family_subscribed_at: dict[str, float] = {}
        self._family_subscribed_utc: dict[str, datetime] = {}
        self._status: StreamStatus = "disconnected"
        self._had_disconnect = False
        self._pending_recovery_symbols: set[str] = set()
        self._consumers: list[MarketStreamConsumer] = []
        persist_fn = getattr(self._market_service, "persist_closed_stream_kline", None)
        self._persist_closed_kline: Callable[[str, str, Mapping[str, object]], None] = (
            persist_fn
            if callable(persist_fn)
            else (lambda sym, tf, pt: self._market_service.apply_stream_kline(sym, tf, pt, True))
        )
        self._kline_persister = KlinePersistenceQueue(self._persist_closed_kline)
        self._frame_handler = MarketStreamFrameHandler(
            hub=self._hub,
            market_sink=market_service,
            kline_persister=self._kline_persister,
            persist_closed_kline=self._persist_closed_kline,
            log_service=log_service,
            event_consumer=self._dispatch_event,
            on_price_update=self._flush_recovery_gaps_after_price_update,
            clock=clock,
        )
        self._hub.set_streams_provider(self._consumer_streams)

    def register_consumer(self, consumer: MarketStreamConsumer) -> None:
        """注册行情流内部消费者（提醒评估等）；订阅集合与事件分发由消费者接口统一驱动。"""
        with self._lock:
            self._consumers.append(consumer)
        self._changed.set()

    def notify_consumer_subscriptions_changed(self) -> None:
        """通知接收循环按最新内部订阅重算上游差分。"""
        with self._lock:
            self._hub.prune_latest_events_locked()
            self._rejected_streams &= frozenset(self.build_streams())
        self._changed.set()

    def _consumer_streams(self) -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
        with self._lock:
            consumers = list(self._consumers)
        tickers: set[str] = set()
        klines: set[tuple[str, str]] = set()
        for consumer in consumers:
            consumer_tickers, consumer_klines = consumer.streams()
            tickers.update(consumer_tickers)
            klines.update(consumer_klines)
        return frozenset(tickers), frozenset(klines)

    def _dispatch_event(self, event: StreamEvent) -> None:
        with self._lock:
            consumers = list(self._consumers)
        for consumer in consumers:
            try:
                consumer.on_event(event)
            except Exception as exc:
                if self._log_service is not None:
                    self._log_service.warning(
                        "gateway.market_stream",
                        f"Market stream consumer failed: {type(exc).__name__}: {exc}",
                    )

    def start(self) -> None:
        self._kline_persister.start()
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="prophex-market-stream", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._changed.set()
        self._hub.clear()
        self._close_active_connection()
        if self._thread is not None:
            self._thread.join(timeout=3)
            if not self._thread.is_alive():
                self._thread = None
        self._kline_persister.stop()
        self._set_status("disconnected")
        self._hub.clear()
        with self._lock:
            self._rejected_streams.clear()
            self._last_frame_at = None
            self._last_family_frame_at.clear()
            self._last_family_monotonic.clear()
            self._family_subscribed_at.clear()
            self._family_subscribed_utc.clear()
            self._had_disconnect = False
            self._pending_recovery_symbols.clear()

    def request_reconnect(self) -> None:
        """让当前上游连接立刻退场；`_run` 用当前代理计划重新建连。"""
        if self._thread is None or not self._thread.is_alive():
            self.start()
            return
        self._reconnect_requested.set()
        self._had_disconnect = True
        self._set_status("reconnecting")
        self._changed.set()
        self._close_active_connection()

    def open_client(self) -> tuple[str, StreamClientQueue]:
        with self._lock:
            if self._stop.is_set():
                raise ConnectionError("market_stream_stopped")
            return self._hub.open_client(connection_event(self._status, clock=self._clock))

    def close_client(self, client_id: str) -> None:
        with self._lock:
            if self._hub.close_client(client_id):
                self._rejected_streams &= frozenset(self.build_streams())
                self._changed.set()

    def subscribe(
        self, client_id: str, *, symbol: str | None, timeframe: str, watchlist_symbols: list[str]
    ) -> None:
        with self._lock:
            changed = self._hub.subscribe(
                client_id,
                symbol=symbol,
                timeframe=timeframe,
                watchlist_symbols=watchlist_symbols,
                connection_status=self._status,
            )
            if changed:
                self._rejected_streams &= frozenset(self.build_streams())
        if changed:
            self._changed.set()

    def build_streams(self) -> list[str]:
        return self._hub.build_streams()

    def delivery_report(self, language: str = "zh-CN") -> StreamDelivery:
        """上游那条流此刻在不在送帧：运行时状态与系统诊断共用这一处判据。"""
        with self._lock:
            last_frame_at = self._last_frame_at
            family_frame_at = dict(self._last_family_frame_at)
            family_subscribed_at = dict(self._family_subscribed_utc)
        return build_stream_delivery(
            streams=self.build_streams(),
            last_frame_at=last_frame_at,
            family_frame_at=family_frame_at,
            family_subscribed_at=family_subscribed_at,
            language=language,
            now=self._clock.now(),
        )

    def _run(self) -> None:
        retry_seconds = 1.0
        while not self._stop.is_set():
            self._changed.clear()
            streams = self.build_streams()
            if not streams:
                self._set_status("disconnected")
                self._changed.wait(1.0)
                continue
            self._set_status("connecting" if retry_seconds == 1.0 else "reconnecting")
            try:
                with self._open_connection(streams) as connection:
                    self._active_connection = connection
                    self._applied_streams = frozenset(streams)
                    self._last_control_at = 0.0
                    self._control_retry_after = 0.0
                    self._pending_controls.clear()
                    self._connected_at = self._clock.monotonic()
                    connected_utc = self._clock.now()
                    self._connect_generation = self._proxy_runtime.generation
                    with self._lock:
                        self._rejected_streams.clear()
                        self._last_frame_at = None
                        self._last_family_frame_at = {}
                        self._last_family_monotonic = {}
                        self._family_subscribed_at = {
                            family: self._connected_at
                            for family in subscribed_families(self._applied_streams)
                        }
                        self._family_subscribed_utc = {
                            family: connected_utc
                            for family in subscribed_families(self._applied_streams)
                        }
                        if self._had_disconnect:
                            self._pending_recovery_symbols = {
                                sym
                                for stream in self._applied_streams
                                if (sym := stream_symbol(stream)) is not None
                            }
                        else:
                            self._pending_recovery_symbols.clear()
                    self._reconnect_requested.clear()
                    self._set_status("connected")
                    retry_seconds = 1.0
                    self._receive_loop(connection)
            except Exception as exc:
                if not self._stop.is_set() and self._log_service is not None:
                    self._log_service.warning(
                        "gateway.market_stream",
                        f"Binance stream disconnected: {redact_proxy_credentials(str(exc))}",
                    )
            finally:
                self._active_connection = None
                self._connected_at = None
                with self._lock:
                    self._family_subscribed_utc.clear()
            if self._stop.is_set():
                break
            self._changed.clear()
            if not self.build_streams():
                self._set_status("disconnected")
                continue
            self._had_disconnect = True
            reconnect_requested = self._reconnect_requested.is_set()
            if reconnect_requested:
                self._reconnect_requested.clear()
                retry_seconds = 1.0
            self._set_status("reconnecting")
            if not reconnect_requested and not self._stop.is_set():
                self._changed.wait(retry_seconds)
            if not reconnect_requested:
                retry_seconds = min(retry_seconds * 2, 15.0)

    @contextmanager
    def _open_connection(self, streams: list[str]) -> Iterator[object]:
        url = f"{self._stream_url}/stream?streams={'/'.join(streams)}"
        if self._connection_factory is not None:
            connection = self._connection_factory(url)
            try:
                yield connection
            finally:
                _close_stream_connection(connection)
            return
        from websockets.sync.client import connect

        with connect(
            url,
            proxy=self._proxy_runtime.websocket_proxy(url),
            open_timeout=10,
            close_timeout=2,
        ) as connection:
            yield connection

    def _receive_loop(self, connection: object) -> None:
        recv = getattr(connection, "recv", None)
        if not callable(recv):
            raise RuntimeError("stream_connection_missing_recv")
        last_proxy_check = self._clock.monotonic()
        last_silence_check = last_proxy_check
        while not self._stop.is_set():
            now_mono = self._clock.monotonic()
            if now_mono - last_proxy_check >= 1.0:
                last_proxy_check = now_mono
                if self._proxy_runtime.generation != self._connect_generation:
                    if self._log_service is not None:
                        self._log_service.info(
                            "gateway.market_stream",
                            "Proxy settings changed; reconnecting upstream stream",
                        )
                    return
            try:
                raw = recv(timeout=RECEIVE_TICK_SECONDS)
            except TimeoutError:
                last_proxy_check = self._clock.monotonic()
                if self._proxy_runtime.generation != self._connect_generation:
                    if self._log_service is not None:
                        self._log_service.info(
                            "gateway.market_stream",
                            "Proxy settings changed; reconnecting upstream stream",
                        )
                    return
                last_silence_check = last_proxy_check
                if self._stream_is_silent():
                    if self._log_service is not None:
                        self._log_service.warning(
                            "gateway.market_stream",
                            "Upstream stream silent for over "
                            f"{int(STREAM_SILENCE_THRESHOLD_SECONDS)}s; reconnecting",
                        )
                    return
                if not self._apply_subscription_changes(connection):
                    return
                continue
            if raw is not None:
                with self._lock:
                    self._last_frame_at = self._clock.now()
                self.handle_raw_event(raw)
            after_mono = self._clock.monotonic()
            if after_mono - last_silence_check >= RECEIVE_TICK_SECONDS:
                last_silence_check = after_mono
                if self._stream_is_silent():
                    if self._log_service is not None:
                        self._log_service.warning(
                            "gateway.market_stream",
                            "Upstream stream family silent for over "
                            f"{int(STREAM_SILENCE_THRESHOLD_SECONDS)}s; reconnecting",
                        )
                    return
            if self._changed.is_set():
                if not self._apply_subscription_changes(connection):
                    return

    def _stream_is_silent(self) -> bool:
        now_mono = self._clock.monotonic()
        with self._lock:
            last_frame_at = self._last_frame_at
            last_family_monotonic = dict(self._last_family_monotonic)
            family_subscribed_at = dict(self._family_subscribed_at)
        last_age = (
            (self._clock.now() - last_frame_at).total_seconds()
            if last_frame_at is not None
            else None
        )
        return is_upstream_silent(
            applied_streams=self._applied_streams,
            last_family_monotonic=last_family_monotonic,
            family_subscribed_at=family_subscribed_at,
            connected_at=self._connected_at,
            last_frame_age_seconds=last_age,
            now_monotonic=now_mono,
        )

    def _apply_subscription_changes(self, connection: object) -> bool:
        # 先清标志再读目标流：读取期间并发到达的新订阅会重新置位，避免丢失唤醒。
        self._changed.clear()
        raw_desired = frozenset(self.build_streams())
        if not raw_desired:
            with self._lock:
                self._rejected_streams.clear()
            return False
        with self._lock:
            self._rejected_streams &= raw_desired
            desired = raw_desired - frozenset(self._rejected_streams)
        if not desired and not self._applied_streams:
            return True
        if desired == self._applied_streams:
            return True
        if self._clock.monotonic() - self._last_control_at < CONTROL_MIN_INTERVAL_SECONDS:
            self._changed.set()
            return True
        if self._clock.monotonic() < self._control_retry_after:
            self._changed.set()
            return True
        sender = getattr(connection, "send", None)
        if not callable(sender):
            raise RuntimeError("stream_connection_missing_send")
        previous_families = subscribed_families(self._applied_streams)
        to_subscribe, to_unsubscribe = stream_diff(self._applied_streams, desired)
        if to_subscribe:
            self._send_control(sender, "SUBSCRIBE", to_subscribe)
        if to_unsubscribe:
            self._send_control(sender, "UNSUBSCRIBE", to_unsubscribe)
        self._applied_streams = desired
        now_mono = self._clock.monotonic()
        now_utc = self._clock.now()
        self._last_control_at = now_mono
        active_families = subscribed_families(desired)
        with self._lock:
            for family in active_families - previous_families:
                self._family_subscribed_at[family] = now_mono
                self._family_subscribed_utc[family] = now_utc
            for stale_family in previous_families - active_families:
                self._family_subscribed_at.pop(stale_family, None)
                self._family_subscribed_utc.pop(stale_family, None)
                self._last_family_monotonic.pop(stale_family, None)
                self._last_family_frame_at.pop(stale_family, None)
        if self._log_service is not None:
            self._log_service.info(
                "gateway.market_stream",
                f"Upstream subscription updated added={len(to_subscribe)}"
                f" removed={len(to_unsubscribe)} total={len(desired)}",
            )
        return True

    def _send_control(
        self, sender: Callable[[str], object], method: str, streams: tuple[str, ...]
    ) -> None:
        self._control_request_id += 1
        request_id = self._control_request_id
        self._pending_controls[request_id] = (method, streams)
        while len(self._pending_controls) > 16:
            self._pending_controls.pop(next(iter(self._pending_controls)))
        sender(json.dumps({"method": method, "params": list(streams), "id": request_id}))

    def handle_raw_event(self, raw: object) -> None:
        if not isinstance(raw, str):
            return
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return
        if not isinstance(payload, Mapping):
            return
        data = payload.get("data", payload)
        if not isinstance(data, Mapping):
            return
        event_type = data.get("e")
        if event_type == "24hrTicker":
            with self._lock:
                self._last_family_frame_at["ticker"] = self._clock.now()
                self._last_family_monotonic["ticker"] = self._clock.monotonic()
            self._frame_handler.handle_ticker(data)
        elif event_type == "kline":
            with self._lock:
                self._last_family_frame_at["kline"] = self._clock.now()
                self._last_family_monotonic["kline"] = self._clock.monotonic()
            self._frame_handler.handle_kline(data)
        else:
            control_error = parse_control_error(data)
            if control_error is not None:
                self._log_control_error(control_error)

    def _log_control_error(self, error: UpstreamControlError) -> None:
        batch = self._pending_controls.pop(error.request_id, None) if error.request_id else None
        if batch is not None:
            method, streams = batch
            if method == "SUBSCRIBE":
                self._applied_streams -= frozenset(streams)
                with self._lock:
                    self._rejected_streams.update(streams)
            else:
                self._applied_streams |= frozenset(streams)
        self._control_retry_after = self._clock.monotonic() + CONTROL_REJECT_BACKOFF_SECONDS
        if self._log_service is None:
            return
        self._log_service.warning(
            "gateway.market_stream",
            f"Upstream rejected a control message: code={error.code} id={error.request_id}"
            f" streams={list(batch[1]) if batch is not None else 'unknown'}"
            f" message={error.message}",
        )

    def _flush_recovery_gaps_after_price_update(self, symbol: str) -> None:
        normalized = symbol.upper()
        with self._lock:
            if normalized not in self._pending_recovery_symbols:
                return
            self._pending_recovery_symbols.discard(normalized)
        with self._lock:
            consumers = list(self._consumers)
        for consumer in consumers:
            try:
                consumer.on_symbol_recovered(normalized)
            except Exception as exc:
                if self._log_service is not None:
                    self._log_service.warning(
                        "gateway.market_stream",
                        f"Market stream recovery consumer failed: {type(exc).__name__}: {exc}",
                    )

    def _set_status(self, status: StreamStatus) -> None:
        with self._lock:
            if self._status == status:
                return
            self._status = status
            consumers = list(self._consumers)
        self._hub.publish(connection_event(status, clock=self._clock))
        for consumer in consumers:
            try:
                consumer.on_status_changed(status)
            except Exception as exc:
                if self._log_service is not None:
                    self._log_service.warning(
                        "gateway.market_stream",
                        f"Market stream status consumer failed: {type(exc).__name__}: {exc}",
                    )

    def _close_active_connection(self) -> None:
        _close_stream_connection(self._active_connection)
