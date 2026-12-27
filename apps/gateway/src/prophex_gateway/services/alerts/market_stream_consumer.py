"""把提醒评估接到行情流消费者接口上的适配器。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from prophex_gateway.services.alerts.alert_event_channel import AlertEventChannel
from prophex_gateway.services.market.stream_client_queue import StreamEvent


class _AlertEvaluationSource(Protocol):
    def internal_streams(self) -> tuple[frozenset[str], frozenset[tuple[str, str]]]: ...

    def handle_stream_event(self, event: dict[str, object]) -> None: ...

    def evaluate_startup_gaps(self, *, symbol: str | None = None) -> Sequence[object]: ...


class AlertMarketStreamConsumer:
    def __init__(
        self,
        source: _AlertEvaluationSource,
        event_channel: AlertEventChannel,
    ) -> None:
        self._source = source
        self._event_channel = event_channel

    def streams(self) -> tuple[frozenset[str], frozenset[tuple[str, str]]]:
        return self._source.internal_streams()

    def on_event(self, event: StreamEvent) -> None:
        self._source.handle_stream_event(event)

    def on_symbol_recovered(self, symbol: str) -> None:
        self._source.evaluate_startup_gaps(symbol=symbol)

    def on_status_changed(self, status: str) -> None:
        self._event_channel.publish_connection(status)
