"""独立提醒事件通道：提醒触发与行情连接状态不搭载在行情流客户端上。"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from datetime import datetime

from prophex_gateway.models.alerts import PriceAlertResponse
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.market.stream_client_queue import StreamClientQueue, StreamEvent


class AlertEventChannel:
    def __init__(
        self,
        *,
        max_clients: int = 16,
        now: Callable[[], datetime] | None = None,
        clock: Clock = SYSTEM_CLOCK,
        max_queue_size: int = 256,
    ) -> None:
        self._max_clients = max_clients
        self._max_queue_size = max_queue_size
        self._now = now or clock.now
        self._lock = threading.RLock()
        self._clients: dict[str, StreamClientQueue] = {}
        self._status = "disconnected"
        self._closed = False

    def open_client(self) -> tuple[str, StreamClientQueue]:
        client_id = uuid.uuid4().hex
        client_queue = StreamClientQueue(maxsize=self._max_queue_size)
        with self._lock:
            if self._closed:
                raise ConnectionError("alert stream channel closed")
            if len(self._clients) >= self._max_clients:
                raise ConnectionError("max alert stream clients reached")
            self._clients[client_id] = client_queue
            client_queue.put_nowait(self._connection_event_locked(self._status))
        return client_id, client_queue

    def close_client(self, client_id: str) -> None:
        with self._lock:
            client_queue = self._clients.pop(client_id, None)
        if client_queue is not None:
            client_queue.close()

    def close_all(self) -> None:
        """停机时关闭全部提醒流客户端队列并拒绝新连接，避免 Uvicorn 退出挂起。"""
        with self._lock:
            self._closed = True
            queues = list(self._clients.values())
            self._clients.clear()
        for client_queue in queues:
            client_queue.close()

    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)

    def publish_alert(self, alert: PriceAlertResponse) -> None:
        self._broadcast(
            {
                "type": "alert_triggered",
                "alert": alert.model_dump(mode="json"),
                "event_at": self._now().isoformat(),
            }
        )

    def publish_connection(self, status: str) -> None:
        with self._lock:
            if self._status == status:
                return
            self._status = status
            event = self._connection_event_locked(status)
            queues = list(self._clients.values())
        for client_queue in queues:
            client_queue.put_nowait(event)

    def _connection_event_locked(self, status: str) -> StreamEvent:
        return {
            "type": "connection",
            "status": status,
            "event_at": self._now().isoformat(),
        }

    def _broadcast(self, event: StreamEvent) -> None:
        with self._lock:
            queues = list(self._clients.values())
        for client_queue in queues:
            client_queue.put_nowait(event)
