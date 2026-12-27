"""任务落盘单写线程与持久化屏障的行为测试。"""

from __future__ import annotations

import sqlite3
import threading
import time
from typing import cast

import pytest

from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.protocols import RuntimeTaskStorage
from prophex_gateway.services.task.task_persistence import (
    TaskPersistenceError,
    TaskPersistenceStore,
    TaskPersistenceWriter,
    TaskSnapshot,
)
from prophex_gateway.services.task.task_service import TaskService


class _RecordingStore:
    def __init__(self, *, block_first_upsert: bool = False) -> None:
        self.operations: list[tuple[str, str]] = []
        self._lock = threading.Lock()
        self.entered = threading.Event()
        self.release = threading.Event()
        if not block_first_upsert:
            self.release.set()

    def upsert_runtime_task(
        self,
        *,
        task_id: str,
        request_json: str,
        task_json: str,
        session_json: str,
        queue_order: int,
    ) -> None:
        del request_json, task_json, session_json, queue_order
        self.entered.set()
        self.release.wait(timeout=5.0)
        with self._lock:
            self.operations.append(("upsert", task_id))

    def delete_runtime_task(self, task_id: str) -> None:
        with self._lock:
            self.operations.append(("delete", task_id))

    def prune_expired_runtime_tasks(
        self, cutoff_iso: str, *, terminal_queue_order: int = 9999
    ) -> int:
        del cutoff_iso, terminal_queue_order
        with self._lock:
            self.operations.append(("prune", ""))
        return 0

    def is_connected(self) -> bool:
        return True

    def list_runtime_tasks(self) -> list[sqlite3.Row]:
        return []

    def list_recent_runtime_tasks(self, *, limit: int) -> list[sqlite3.Row]:
        del limit
        return []


def _snapshot(task_id: str, value: str) -> TaskSnapshot:
    return TaskSnapshot(
        task_id=task_id,
        request_json=value,
        task_json=value,
        session_json=value,
        queue_order=0,
    )


def test_writer_applies_operations_in_revision_order_and_exposes_barrier() -> None:
    store = _RecordingStore(block_first_upsert=True)
    writer = TaskPersistenceWriter(cast(TaskPersistenceStore, store))
    try:
        first = writer.submit_upsert(_snapshot("task_a", "1"))
        second = writer.submit_upsert(_snapshot("task_b", "2"))
        deleted = writer.submit_delete("task_a")
        assert store.entered.wait(timeout=2.0)
        assert writer.written_revision == 0
        assert writer.wait_for(first, timeout=0.05) is False
        store.release.set()
        assert writer.wait_for(deleted, timeout=2.0) is True
        assert writer.written_revision >= deleted
        assert store.operations == [
            ("upsert", "task_a"),
            ("upsert", "task_b"),
            ("delete", "task_a"),
        ]
        assert first < second < deleted
    finally:
        store.release.set()
        writer.stop(timeout=2.0)


def test_create_task_keeps_other_queries_free_while_its_snapshot_is_writing() -> None:
    store = _RecordingStore(block_first_upsert=True)
    service = TaskService(
        EventBus(),
        monitor_interval_seconds=60,
        storage=cast(RuntimeTaskStorage, store),
    )
    result: list[str] = []

    def create() -> None:
        response = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        result.append(response.task_id)

    worker = threading.Thread(target=create, daemon=True)
    try:
        worker.start()
        assert store.entered.wait(timeout=2.0)
        started = time.monotonic()
        assert service.estimate_wait_seconds() >= 1
        assert time.monotonic() - started < 0.5, "任务锁内不得被写盘阻塞"
        assert result == [], "创建接口必须在快照落盘屏障完成后才返回"
        store.release.set()
        worker.join(timeout=2.0)
        assert len(result) == 1
    finally:
        store.release.set()
        service.shutdown()


def test_cancel_task_waits_for_its_cancel_snapshot_to_be_written() -> None:
    store = _RecordingStore()
    service = TaskService(
        EventBus(),
        monitor_interval_seconds=60,
        storage=cast(RuntimeTaskStorage, store),
    )
    try:
        response = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        store.operations.clear()
        store.entered.clear()
        store.release.clear()
        result = []
        worker = threading.Thread(
            target=lambda: result.append(service.cancel_task(response.task_id)),
            daemon=True,
        )
        worker.start()
        assert store.entered.wait(timeout=2.0)
        assert result == [], "取消接口必须等取消快照落盘后再返回"
        store.release.set()
        worker.join(timeout=2.0)
        assert [task.status.value for task in result] == ["cancelled"]
        assert ("upsert", response.task_id) in store.operations
    finally:
        store.release.set()
        service.shutdown()


class _FailingFirstStore(_RecordingStore):
    def __init__(self) -> None:
        super().__init__()
        self.fail_upserts = True

    def upsert_runtime_task(
        self,
        *,
        task_id: str,
        request_json: str,
        task_json: str,
        session_json: str,
        queue_order: int,
    ) -> None:
        if self.fail_upserts:
            raise RuntimeError("disk full")
        super().upsert_runtime_task(
            task_id=task_id,
            request_json=request_json,
            task_json=task_json,
            session_json=session_json,
            queue_order=queue_order,
        )


def test_writer_surfaces_failed_revision_and_continues_with_later_writes() -> None:
    store = _FailingFirstStore()
    writer = TaskPersistenceWriter(cast(TaskPersistenceStore, store))
    try:
        failed = writer.submit_upsert(_snapshot("task_a", "1"))
        with pytest.raises(TaskPersistenceError, match="disk full"):
            writer.wait_for(failed, timeout=2.0)

        store.fail_upserts = False
        succeeded = writer.submit_upsert(_snapshot("task_b", "2"))
        assert writer.wait_for(succeeded, timeout=2.0) is True
        assert store.operations == [("upsert", "task_b")]
    finally:
        writer.stop(timeout=2.0)
