"""EventBus 持久化写入在缓存锁外完成：慢盘不会阻塞其他内存查询。"""

from __future__ import annotations

import threading
import time
from typing import cast

from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.protocols import TaskEventStorage


class _BlockingEventStorage:
    def __init__(self) -> None:
        self.entered = threading.Event()
        self.release = threading.Event()
        self.rows: list[tuple[str, int, str, str]] = []

    def append_runtime_task_event(
        self, task_id: str, seq: int, payload_json: str, created_at: str
    ) -> None:
        self.entered.set()
        self.release.wait(timeout=5.0)
        self.rows.append((task_id, seq, payload_json, created_at))

    def list_runtime_task_events(self, task_id: str, after_seq: int = 0) -> list[str]:
        del task_id, after_seq
        return []

    def max_runtime_task_event_seq(self, task_id: str) -> int:
        del task_id
        return 0


def test_event_bus_releases_its_lock_while_persisting() -> None:
    storage = _BlockingEventStorage()
    bus = EventBus(cast(TaskEventStorage, storage))
    result: list[int] = []

    def append() -> None:
        result.append(bus.append("task_1", "session_1", "workflow_started").seq)

    worker = threading.Thread(target=append, daemon=True)
    try:
        worker.start()
        assert storage.entered.wait(timeout=2.0)
        started = time.monotonic()
        assert bus.stats() == {"total_events": 0, "active_tasks": 0}
        assert time.monotonic() - started < 0.5, "缓存锁不得跨越持久化写入"
        storage.release.set()
        worker.join(timeout=2.0)
        assert result == [1]
        assert storage.rows and storage.rows[0][1] == 1
        assert bus.stats()["total_events"] == 1
    finally:
        storage.release.set()
        worker.join(timeout=2.0)
