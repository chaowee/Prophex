"""本地浏览器行情流客户端中心：订阅集合合并、快照回放裁剪与逐客户端事件过滤。"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable, Mapping

from prophex_gateway.contracts.generated import ANALYSIS_TIMEFRAMES
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.market.market_stream_frames import normalize_stream_symbol
from prophex_gateway.services.market.stream_client_queue import (
    StreamClientQueue,
    StreamEvent,
)

StreamsProvider = Callable[[], tuple[frozenset[str], frozenset[tuple[str, str]]]]


class StreamSubscriptionHub:
    """维护本地 WebSocket 客户端队列、合并前后台订阅并缓存最新快照帧。"""

    def __init__(
        self,
        *,
        lock: threading.RLock,
        max_clients: int,
        max_watchlist_symbols: int,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._lock = lock
        self._max_clients = max_clients
        self._max_watchlist_symbols = max_watchlist_symbols
        self._clock = clock
        self._subscriptions: dict[str, tuple[str | None, str, frozenset[str]]] = {}
        self._queues: dict[str, StreamClientQueue] = {}
        self._latest_tickers: dict[str, StreamEvent] = {}
        self._latest_klines: dict[tuple[str, str], StreamEvent] = {}
        self._last_closed_klines: dict[tuple[str, str], StreamEvent] = {}
        self._streams_provider: StreamsProvider | None = None

    def set_streams_provider(self, provider: StreamsProvider | None) -> None:
        with self._lock:
            self._streams_provider = provider

    def clear(self) -> None:
        with self._lock:
            queues = list(self._queues.values())
            self._subscriptions.clear()
            self._queues.clear()
            self._latest_tickers.clear()
            self._latest_klines.clear()
            self._last_closed_klines.clear()
        for client_queue in queues:
            client_queue.close()

    def open_client(self, connection_event: StreamEvent) -> tuple[str, StreamClientQueue]:
        client_id = uuid.uuid4().hex
        client_queue = StreamClientQueue(maxsize=256)
        with self._lock:
            if len(self._queues) >= self._max_clients:
                raise ConnectionError("max stream clients reached")
            self._queues[client_id] = client_queue
            client_queue.put_nowait(connection_event)
        return client_id, client_queue

    def close_client(self, client_id: str) -> bool:
        """移除客户端；若该客户端持有活跃订阅则返回 True 以便触发上游差分。"""
        with self._lock:
            self._queues.pop(client_id, None)
            removed = self._subscriptions.pop(client_id, None) is not None
            if removed:
                self.prune_latest_events_locked()
            return removed

    def subscribe(
        self,
        client_id: str,
        *,
        symbol: str | None,
        timeframe: str,
        watchlist_symbols: list[str],
        connection_status: str,
    ) -> bool:
        """更新客户端订阅并回发快照；订阅集合发生变化时返回 True。"""
        if timeframe not in ANALYSIS_TIMEFRAMES:
            return False
        normalized_symbol = normalize_stream_symbol(symbol) if symbol else None
        normalized_watchlist = frozenset(
            normalized
            for item in watchlist_symbols[: self._max_watchlist_symbols]
            if (normalized := normalize_stream_symbol(item))
        )
        with self._lock:
            if client_id not in self._queues:
                return False
            previous = self._subscriptions.get(client_id)
            current = (normalized_symbol, timeframe, normalized_watchlist)
            if previous == current:
                return False
            self._subscriptions[client_id] = current
            self.prune_latest_events_locked()
            client_queue = self._queues[client_id]
            same_chart = (
                previous is not None
                and normalized_symbol is not None
                and (previous[0], previous[1]) == (normalized_symbol, timeframe)
            )
            if same_chart:
                client_queue.retain_matching(
                    lambda ev: (
                        self._client_accepts_event_locked(client_id, ev)
                        and ev.get("type") != "snapshot"
                    )
                )
            else:
                client_queue.clear()
            client_queue.put_nowait(self._snapshot_event_locked(client_id, connection_status))
            return True

    def record_and_publish_ticker(self, symbol: str, event: StreamEvent) -> bool:
        with self._lock:
            if not self._ticker_is_subscribed_locked(symbol):
                return False
            self._latest_tickers[symbol] = event
            queues = self._matching_queues_locked(event)
        for client_queue in queues:
            client_queue.put_nowait(event)
        return True

    def is_kline_subscribed(self, symbol: str, timeframe: str) -> bool:
        with self._lock:
            return self._kline_is_subscribed_locked(symbol, timeframe)

    def record_and_publish_kline(
        self, symbol: str, timeframe: str, event: StreamEvent, *, closed: bool
    ) -> bool:
        with self._lock:
            if not self._kline_is_subscribed_locked(symbol, timeframe):
                return False
            self._latest_klines[(symbol, timeframe)] = event
            if closed:
                self._last_closed_klines[(symbol, timeframe)] = event
            queues = self._matching_queues_locked(event)
        for client_queue in queues:
            client_queue.put_nowait(event)
        return True

    def publish(self, event: StreamEvent) -> None:
        with self._lock:
            queues = self._matching_queues_locked(event)
        for client_queue in queues:
            client_queue.put_nowait(event)

    def build_streams(self) -> list[str]:
        with self._lock:
            internal_tickers, internal_klines = self._internal_desired_locked()
            selected = {
                (symbol, timeframe)
                for symbol, timeframe, _ in self._subscriptions.values()
                if symbol
            } | set(internal_klines)
            ticker_symbols = {
                item
                for symbol, _, watchlist in self._subscriptions.values()
                for item in self._ticker_symbols(symbol, watchlist)
            } | set(internal_tickers)
        streams = {f"{symbol.lower()}@ticker" for symbol in ticker_symbols}
        streams.update(f"{symbol.lower()}@kline_{timeframe}" for symbol, timeframe in selected)
        return sorted(streams)

    def prune_latest_events_locked(self) -> None:
        internal_tickers, internal_klines = self._internal_desired_locked()
        ticker_symbols = {
            item
            for symbol, _, watchlist in self._subscriptions.values()
            for item in self._ticker_symbols(symbol, watchlist)
        } | set(internal_tickers)
        kline_keys = {
            (symbol, timeframe)
            for symbol, timeframe, _ in self._subscriptions.values()
            if symbol is not None
        } | set(internal_klines)
        self._latest_tickers = {
            symbol: event
            for symbol, event in self._latest_tickers.items()
            if symbol in ticker_symbols
        }
        self._latest_klines = {
            key: event for key, event in self._latest_klines.items() if key in kline_keys
        }
        self._last_closed_klines = {
            key: event for key, event in self._last_closed_klines.items() if key in kline_keys
        }

    @staticmethod
    def _ticker_symbols(symbol: str | None, watchlist: frozenset[str]) -> frozenset[str]:
        return watchlist | ({symbol} if symbol else set[str]())

    def _internal_desired_locked(self) -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
        provider = self._streams_provider
        if provider is None:
            return frozenset(), frozenset()
        return provider()

    def _snapshot_event_locked(self, client_id: str, connection_status: str) -> StreamEvent:
        subscription = self._subscriptions.get(client_id)
        if subscription is None:
            return {
                "type": "snapshot",
                "tickers": [],
                "klines": [],
                "connection": connection_status,
                "event_at": self._clock.now_iso(),
            }
        symbol, timeframe, watchlist = subscription
        ticker_symbols = self._ticker_symbols(symbol, watchlist)
        snapshot_at = self._clock.now_iso()
        klines: list[StreamEvent] = []
        if symbol is not None:
            key = (symbol, timeframe)
            closed_ev = self._last_closed_klines.get(key)
            latest_ev = self._latest_klines.get(key)
            closed_pt = closed_ev.get("point") if closed_ev is not None else None
            latest_pt = latest_ev.get("point") if latest_ev is not None else None
            closed_ts = closed_pt.get("ts") if isinstance(closed_pt, Mapping) else None
            latest_ts = latest_pt.get("ts") if isinstance(latest_pt, Mapping) else None
            if (
                closed_ev is not None
                and isinstance(closed_ts, str)
                and isinstance(latest_ts, str)
                and closed_ts < latest_ts
            ):
                klines.append({**closed_ev, "event_at": snapshot_at})
            if latest_ev is not None:
                klines.append({**latest_ev, "event_at": snapshot_at})
        return {
            "type": "snapshot",
            "tickers": [
                event for key, event in self._latest_tickers.items() if key in ticker_symbols
            ],
            "klines": klines,
            "connection": connection_status,
            "event_at": snapshot_at,
        }

    def _ticker_is_subscribed_locked(self, symbol: str) -> bool:
        internal_tickers, _ = self._internal_desired_locked()
        if symbol in internal_tickers:
            return True
        return any(
            symbol in self._ticker_symbols(subscribed_symbol, watchlist)
            for subscribed_symbol, _, watchlist in self._subscriptions.values()
        )

    def _kline_is_subscribed_locked(self, symbol: str, timeframe: str) -> bool:
        _, internal_klines = self._internal_desired_locked()
        if (symbol, timeframe) in internal_klines:
            return True
        return any(
            subscribed_symbol == symbol and subscribed_timeframe == timeframe
            for subscribed_symbol, subscribed_timeframe, _ in self._subscriptions.values()
        )

    def _matching_queues_locked(self, event: StreamEvent) -> list[StreamClientQueue]:
        return [
            client_queue
            for client_id, client_queue in self._queues.items()
            if self._client_accepts_event_locked(client_id, event)
        ]

    def _client_accepts_event_locked(self, client_id: str, event: StreamEvent) -> bool:
        event_type = event.get("type")
        if event_type == "connection":
            return True
        subscription = self._subscriptions.get(client_id)
        if subscription is None:
            return False
        symbol, timeframe, watchlist = subscription
        if event_type == "ticker":
            return event.get("symbol") in self._ticker_symbols(symbol, watchlist)
        if event_type == "kline":
            return symbol is not None and (event.get("symbol"), event.get("timeframe")) == (
                symbol,
                timeframe,
            )
        return True
