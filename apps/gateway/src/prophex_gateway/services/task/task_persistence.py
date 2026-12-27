"""任务状态的异步单写落盘队列。

任务锁内只生成带单调修订号的不可变快照，数据库写入全部由本模块的单个写线程按入队
顺序执行；创建/取消等需要持久化屏障的入口在锁外等待对应修订号写完。这样慢盘或
数据库锁不会阻塞所有任务查询与队列推进。
"""

from __future__ import annotations

import json
import sqlite3
from collections import deque
from dataclasses import dataclass
from threading import Condition, Thread
from typing import Literal, Protocol

from prophex_gateway.models.tasks import Session, Task, TaskCreateRequest
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import RuntimeTaskStorage
from prophex_gateway.services.task.task_runtime import TaskRuntimeState
from prophex_gateway.services.task.task_state import QUEUE_ORDER_UNKNOWN


class TaskPersistenceStore(Protocol):
    def upsert_runtime_task(
        self,
        *,
        task_id: str,
        request_json: str,
        task_json: str,
        session_json: str,
        queue_order: int,
    ) -> None: ...

    def delete_runtime_task(self, task_id: str) -> None: ...

    def prune_expired_runtime_tasks(
        self, cutoff_iso: str, *, terminal_queue_order: int = 9999
    ) -> int: ...


@dataclass(frozen=True)
class TaskSnapshot:
    task_id: str
    request_json: str
    task_json: str
    session_json: str
    queue_order: int


class TaskPersistenceError(RuntimeError):
    """任务状态快照未能按屏障要求落盘。"""

    def __init__(
        self,
        message: str,
        *,
        revision: int | None = None,
        cause: BaseException | None = None,
    ) -> None:
        super().__init__(message)
        self.revision = revision
        self.cause = cause


@dataclass(frozen=True)
class _WriteOperation:
    kind: Literal["upsert", "delete", "prune"]
    snapshot: TaskSnapshot | None = None
    task_id: str | None = None
    cutoff_iso: str | None = None
    terminal_queue_order: int = 9999


class TaskPersistenceWriter:
    """按修订号顺序执行任务落盘操作的单写线程。"""

    def __init__(
        self,
        storage: TaskPersistenceStore,
        *,
        log_service: LogService | None = None,
    ) -> None:
        self._storage = storage
        self._log_service = log_service
        self._condition = Condition()
        self._queue: deque[tuple[int, _WriteOperation]] = deque()
        self._submitted = 0
        self._written = 0
        self._closed = False
        self._failures: dict[int, BaseException] = {}
        self._fatal_error: BaseException | None = None
        self._thread = Thread(
            target=self._run,
            daemon=True,
            name="prophex-task-persistence",
        )
        self._thread.start()

    @property
    def submitted_revision(self) -> int:
        with self._condition:
            return self._submitted

    @property
    def written_revision(self) -> int:
        with self._condition:
            return self._written

    def submit_upsert(self, snapshot: TaskSnapshot) -> int:
        return self._enqueue(_WriteOperation(kind="upsert", snapshot=snapshot))

    def submit_delete(self, task_id: str) -> int:
        return self._enqueue(_WriteOperation(kind="delete", task_id=task_id))

    def submit_prune(self, cutoff_iso: str, *, terminal_queue_order: int = 9999) -> int:
        return self._enqueue(
            _WriteOperation(
                kind="prune",
                cutoff_iso=cutoff_iso,
                terminal_queue_order=terminal_queue_order,
            )
        )

    def _enqueue(self, operation: _WriteOperation) -> int:
        with self._condition:
            if self._closed:
                raise TaskPersistenceError("Task persistence writer is stopped")
            self._submitted += 1
            revision = self._submitted
            self._queue.append((revision, operation))
            self._condition.notify_all()
            return revision

    def wait_for(self, revision: int, timeout: float | None = None) -> bool:
        if revision <= 0:
            return True
        with self._condition:
            completed = self._condition.wait_for(
                lambda: self._written >= revision or self._fatal_error is not None,
                timeout=timeout,
            )
            if not completed:
                return False
            failed_error = self._failures.get(revision)
            if failed_error is not None:
                raise TaskPersistenceError(
                    f"Task persistence write failed at revision {revision}: {failed_error}",
                    revision=revision,
                    cause=failed_error,
                ) from failed_error
            if self._written < revision:
                fatal = self._fatal_error or RuntimeError("task persistence writer stopped")
                raise TaskPersistenceError(
                    "Task persistence writer stopped before completing revision "
                    f"{revision}: {fatal}",
                    revision=revision,
                    cause=fatal,
                ) from fatal
            return True

    def flush(self, timeout: float | None = None) -> bool:
        return self.wait_for(self.submitted_revision, timeout=timeout)

    def stop(self, timeout: float | None = None) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()
        self._thread.join(timeout=timeout)

    def _run(self) -> None:
        try:
            while True:
                with self._condition:
                    while not self._queue and not self._closed:
                        self._condition.wait()
                    if not self._queue:
                        return
                    revision, operation = self._queue.popleft()
                error: BaseException | None = None
                try:
                    self._apply(operation)
                except BaseException as exc:
                    error = exc
                if error is not None:
                    with self._condition:
                        self._failures[revision] = error
                    if self._log_service is not None:
                        self._log_service.warning(
                            "gateway.tasks",
                            f"Task persistence write failed for revision {revision}: {error}",
                        )
                with self._condition:
                    self._written = max(self._written, revision)
                    self._condition.notify_all()
        except BaseException as exc:
            with self._condition:
                self._fatal_error = exc
                self._condition.notify_all()

    def _apply(self, operation: _WriteOperation) -> None:
        if operation.kind == "upsert":
            snapshot = operation.snapshot
            if snapshot is None:
                raise ValueError("upsert operation missing snapshot")
            self._storage.upsert_runtime_task(
                task_id=snapshot.task_id,
                request_json=snapshot.request_json,
                task_json=snapshot.task_json,
                session_json=snapshot.session_json,
                queue_order=snapshot.queue_order,
            )
            return
        if operation.kind == "delete":
            if operation.task_id is None:
                raise ValueError("delete operation missing task_id")
            self._storage.delete_runtime_task(operation.task_id)
            return
        if operation.cutoff_iso is None:
            raise ValueError("prune operation missing cutoff")
        self._storage.prune_expired_runtime_tasks(
            operation.cutoff_iso,
            terminal_queue_order=operation.terminal_queue_order,
        )


class TaskPersistenceCoordinator:
    """把任务运行态快照排入异步写线程，并在锁外提供存储读取与持久化屏障。"""

    def __init__(
        self,
        runtime: TaskRuntimeState,
        storage: RuntimeTaskStorage | None,
        *,
        log_service: LogService | None = None,
    ) -> None:
        self._runtime = runtime
        self._storage = storage
        self._writer = (
            None if storage is None else TaskPersistenceWriter(storage, log_service=log_service)
        )

    def persist_task_locked(self, task_id: str) -> None:
        if self._writer is None or task_id not in self._runtime.tasks:
            return
        task = self._runtime.tasks[task_id]
        request = self._runtime.task_requests[task_id]
        session = self._runtime.sessions[task_id]
        try:
            queue_order = list(self._runtime.queued_task_ids).index(task_id) + 1
        except ValueError:
            queue_order = 0 if task_id == self._runtime.running_task_id else QUEUE_ORDER_UNKNOWN
        self.queue_snapshot_locked(task, request, session, queue_order)

    def queue_snapshot_locked(
        self,
        task: Task,
        request: TaskCreateRequest,
        session: Session,
        queue_order: int,
    ) -> None:
        if self._writer is None:
            return
        self._writer.submit_upsert(
            TaskSnapshot(
                task_id=task.task_id,
                request_json=json.dumps(request.model_dump(mode="json"), ensure_ascii=True),
                task_json=json.dumps(task.model_dump(mode="json"), ensure_ascii=True),
                session_json=json.dumps(session.model_dump(mode="json"), ensure_ascii=True),
                queue_order=queue_order,
            )
        )

    def queue_delete(self, task_id: str) -> None:
        if self._writer is not None:
            self._writer.submit_delete(task_id)

    def queue_prune(self, cutoff_iso: str) -> None:
        if self._writer is not None:
            self._writer.submit_prune(cutoff_iso, terminal_queue_order=QUEUE_ORDER_UNKNOWN)

    @property
    def has_storage(self) -> bool:
        return self._storage is not None

    @property
    def current_revision(self) -> int:
        return 0 if self._writer is None else self._writer.submitted_revision

    def wait_for(self, revision: int) -> None:
        if self._writer is not None and revision > 0:
            self._writer.wait_for(revision)

    def stop(self, timeout: float | None = None) -> None:
        if self._writer is not None:
            self._writer.stop(timeout=timeout)

    def list_runtime_tasks_if_connected(self) -> list[sqlite3.Row]:
        if self._storage is None or not self._storage.is_connected():
            return []
        return self._storage.list_runtime_tasks()

    def list_recent_runtime_tasks(self, *, limit: int) -> list[sqlite3.Row]:
        if self._storage is None or not self._storage.is_connected():
            return []
        return self._storage.list_recent_runtime_tasks(limit=limit)
