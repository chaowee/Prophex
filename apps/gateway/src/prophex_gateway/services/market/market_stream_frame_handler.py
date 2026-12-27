"""上游行情帧的后处理：解析后的 ticker / kline 写入缓存并转发给订阅者。"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Protocol

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.market.market_stream_frames import (
    parse_kline_frame,
    parse_ticker_frame,
)
from prophex_gateway.services.market.stream_client_queue import (
    KlinePersistenceQueue,
    StreamEvent,
)
from prophex_gateway.services.market.stream_subscription_hub import StreamSubscriptionHub


class StreamMarketSink(Protocol):
    """流帧落地到行情缓存与本地行情库的最小接口。"""

    def apply_stream_ticker(self, symbol: str, *, price: str, change_pct: str) -> None: ...

    def apply_stream_kline(
        self, symbol: str, timeframe: str, point: Mapping[str, object], closed: bool
    ) -> None: ...


class MarketStreamFrameHandler:
    """把解析后的 ticker / kline 帧写入行情缓存、持久化队列与内部消费者。"""

    def __init__(
        self,
        *,
        hub: StreamSubscriptionHub,
        market_sink: StreamMarketSink,
        kline_persister: KlinePersistenceQueue,
        persist_closed_kline: Callable[[str, str, Mapping[str, object]], None],
        log_service: LogService | None,
        event_consumer: Callable[[StreamEvent], None],
        on_price_update: Callable[[str], None],
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._hub = hub
        self._market_sink = market_sink
        self._kline_persister = kline_persister
        self._persist_closed_kline = persist_closed_kline
        self._log_service = log_service
        self._event_consumer = event_consumer
        self._on_price_update = on_price_update
        self._clock = clock

    def handle_ticker(self, data: Mapping[str, object]) -> None:
        parsed = parse_ticker_frame(data, clock=self._clock)
        if parsed is None:
            return
        symbol, price, raw_change, event = parsed
        if not self._hub.record_and_publish_ticker(symbol, event):
            return
        self._market_sink.apply_stream_ticker(symbol, price=price, change_pct=raw_change)
        self._on_price_update(symbol)
        self._event_consumer(event)

    def handle_kline(self, data: Mapping[str, object]) -> None:
        parsed = parse_kline_frame(data, log_service=self._log_service, clock=self._clock)
        if parsed is None:
            return
        symbol, timeframe, point, closed, event = parsed
        if closed and self._kline_persister.is_running:
            if not self._hub.is_kline_subscribed(symbol, timeframe):
                return
            # 先在接收线程同步更新热尾与实时价、按到达序判定 touch 提醒，再将纯落盘交给后台队列。
            self._market_sink.apply_stream_kline(symbol, timeframe, point, False)
            self._on_price_update(symbol)
            self._event_consumer({**event, "_alert_eval_mode": "touch_only"})

            def _after_write() -> None:
                self._hub.record_and_publish_kline(symbol, timeframe, event, closed=True)
                self._event_consumer({**event, "_alert_eval_mode": "close_only"})

            if self._kline_persister.submit(symbol, timeframe, point, after_write=_after_write):
                return
            self._persist_closed_kline(symbol, timeframe, point)
            _after_write()
            return
        if not self._hub.record_and_publish_kline(symbol, timeframe, event, closed=closed):
            return
        self._market_sink.apply_stream_kline(symbol, timeframe, point, closed)
        self._on_price_update(symbol)
        self._event_consumer(event)
