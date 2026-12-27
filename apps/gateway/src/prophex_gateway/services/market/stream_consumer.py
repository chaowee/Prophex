"""行情流内部消费者契约：订阅集合与实时帧/恢复/状态事件回调。"""

from __future__ import annotations

from typing import Protocol

from prophex_gateway.services.market.stream_client_queue import StreamEvent


class MarketStreamConsumer(Protocol):
    def streams(self) -> tuple[frozenset[str], frozenset[tuple[str, str]]]: ...

    def on_event(self, event: StreamEvent) -> None: ...

    def on_symbol_recovered(self, symbol: str) -> None: ...

    def on_status_changed(self, status: str) -> None: ...
