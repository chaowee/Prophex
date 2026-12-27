"""任务启动恢复：读取持久化行、关闭遗留取消、重置排队/运行任务并预热耗时历史。"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta
from threading import Event
from uuid import uuid4

from pydantic import ValidationError

from prophex_gateway.contracts.generated import TaskStatus
from prophex_gateway.models.tasks import (
    Session,
    StageProgress,
    Task,
    TaskCreateRequest,
)
from prophex_gateway.services.task.task_estimator import TaskWaitEstimator
from prophex_gateway.services.task.task_lifecycle import TaskLifecycle
from prophex_gateway.services.task.task_persistence import TaskPersistenceCoordinator
from prophex_gateway.services.task.task_queue import TaskQueueManager
from prophex_gateway.services.task.task_runtime import (
    RUNTIME_TASK_HISTORY_LIMIT,
    TaskRuntimeState,
)
from prophex_gateway.services.task.task_state import (
    MAX_RESTART_COUNT,
    QUEUE_ORDER_UNKNOWN,
    parse_persisted_task,
)


class TaskRecoveryService:
    """从持久化行恢复未完成任务，并在锁外还原事件与启动被提升的任务。"""

    def __init__(
        self,
        *,
        runtime: TaskRuntimeState,
        lifecycle: TaskLifecycle,
        persistence: TaskPersistenceCoordinator,
        queue: TaskQueueManager,
        estimator: TaskWaitEstimator,
        launch_execution: Callable[[str], None],
        max_task_retention_seconds: float,
    ) -> None:
        self._runtime = runtime
        self._lifecycle = lifecycle
        self._persistence = persistence
        self._queue = queue
        self._estimator = estimator
        self._launch_execution = launch_execution
        self._max_task_retention_seconds = max_task_retention_seconds

    def seed_wait_history(self) -> None:
        """在锁外从持久化历史一次性预热耗时缓存，避免请求持锁期间执行 SQLite I/O。"""
        rows = self._persistence.list_recent_runtime_tasks(limit=RUNTIME_TASK_HISTORY_LIMIT)
        seeded: list[float] = []
        for row in rows:
            persisted = parse_persisted_task(row)
            if persisted is None:
                continue
            task, _ = persisted
            if task.started_at is not None and task.finished_at is not None:
                seeded.append(max((task.finished_at - task.started_at).total_seconds(), 0.0))
        self._estimator.seed_durations(seeded)

    def restore_unfinished_tasks(self) -> None:
        self.seed_wait_history()
        rows = self._persistence.list_runtime_tasks_if_connected()
        with self._runtime.lock:
            restored, launched_task_id, event_restore_ids = self._restore_locked(rows)
            persist_barrier = self._persistence.current_revision
        for event_task_id in event_restore_ids:
            self._runtime.event_bus.restore_task(event_task_id)
        self._lifecycle.flush_events()
        self._persistence.wait_for(persist_barrier)
        for task_id in restored:
            self._lifecycle.emit_event(
                task_id,
                "workflow_restarted",
                {"restart_count": self._runtime.tasks[task_id].restart_count},
            )
            self._lifecycle.flush_events()
        if launched_task_id is not None:
            self._launch_execution(launched_task_id)

    def _restore_locked(self, rows: list[sqlite3.Row]) -> tuple[list[str], str | None, list[str]]:
        if not self._persistence.has_storage:
            return [], None, []
        restored: list[str] = []
        event_restore_ids: list[str] = []
        for row in rows:
            self._restore_row_locked(row, restored, event_restore_ids)
        cutoff = self._runtime.now() - timedelta(seconds=self._max_task_retention_seconds)
        self._persistence.queue_prune(cutoff.isoformat())
        launched_task_id = self._queue.promote_next_locked(self._runtime.now())
        return restored, launched_task_id, event_restore_ids

    def _restore_row_locked(
        self, row: sqlite3.Row, restored: list[str], event_restore_ids: list[str]
    ) -> None:
        # 解析函数自己负责把「哪一列哪个字段为什么读不出来」写进日志；
        # 这里不再补一条无信息的通用告警，避免同一行淹在两条日志里。
        persisted = parse_persisted_task(row, self._runtime.log_service)
        if persisted is None:
            # 坏行永远进不了内存，也就永远不会被过期清理遍历到；
            # 留着只会在每次启动重复同一条告警。`parse_persisted_task` 已经把
            # column/field/reason 写进日志，这里排队删掉这行。
            self._persistence.queue_delete(str(row["task_id"]))
            return
        task, request = persisted
        if task.status is TaskStatus.cancelled and task.finished_at is None:
            self._close_persisted_cancellation(row, task, request)
            return
        if task.status not in {TaskStatus.queued, TaskStatus.running}:
            return
        self._restore_task_locked(row, task, request, restored, event_restore_ids)

    def _restore_task_locked(
        self,
        row: sqlite3.Row,
        task: Task,
        request: TaskCreateRequest,
        restored: list[str],
        event_restore_ids: list[str],
    ) -> None:
        now = self._runtime.now()
        if task.restart_count >= MAX_RESTART_COUNT:
            # 熔断：超过崩溃重启上限，诚实标记为 failed 并保留至正常过期窗口结束，
            # 避免前端轮询该 task_id 时收到 404 丢失崩溃原因。
            session = self._session_for_restart_limit(row, task, now)
            self._register_task(task, request, session)
            event_restore_ids.append(task.task_id)
            self._lifecycle.fail_execution(
                task.task_id,
                f"Task exceeded MAX_RESTART_COUNT ({MAX_RESTART_COUNT}) crash restarts",
            )
            self._lifecycle.emit_event(
                task.task_id,
                "workflow_failed",
                {
                    "reason": "restart_limit_exceeded",
                    "restart_count": task.restart_count,
                },
            )
            log_service = self._runtime.log_service
            if log_service:
                log_service.warning(
                    "gateway.tasks",
                    "Task permanently failed after exceeding crash restart limit",
                    task_id=task.task_id,
                    restart_count=task.restart_count,
                )
            return
        was_running = task.status is TaskStatus.running
        task.status = TaskStatus.queued
        task.active_stage = None
        task.stage_progress = StageProgress()
        task.updated_at = now
        task.queued_at = now
        task.started_at = None
        if was_running:
            task.restart_count += 1
        session = Session(
            session_id=f"session_{uuid4().hex[:12]}",
            task_id=task.task_id,
            created_at=now,
            status=TaskStatus.queued,
            queued_at=now,
        )
        self._register_task(task, request, session)
        self._runtime.queued_task_ids.append(task.task_id)
        event_restore_ids.append(task.task_id)
        self._persistence.persist_task_locked(task.task_id)
        restored.append(task.task_id)

    def _session_for_restart_limit(self, row: sqlite3.Row, task: Task, now: datetime) -> Session:
        try:
            return Session.model_validate(json.loads(str(row["session_json"])))
        except (json.JSONDecodeError, TypeError, ValidationError):
            return Session(
                session_id=f"session_{uuid4().hex[:12]}",
                task_id=task.task_id,
                created_at=now,
                status=TaskStatus.queued,
                queued_at=now,
            )

    def _close_persisted_cancellation(
        self, row: sqlite3.Row, task: Task, request: TaskCreateRequest
    ) -> None:
        try:
            session = Session.model_validate(json.loads(str(row["session_json"])))
            now = self._runtime.now()
            task.active_stage = None
            task.stage_progress.active_labels = []
            task.stage_progress.current_started_at = None
            task.finished_at = now
            task.updated_at = now
            session.status = TaskStatus.cancelled
            session.finished_at = now
            self._persistence.queue_snapshot_locked(task, request, session, QUEUE_ORDER_UNKNOWN)
        except (json.JSONDecodeError, TypeError, ValueError):
            log_service = self._runtime.log_service
            if log_service:
                log_service.warning(
                    "gateway.tasks",
                    "Skipped malformed persisted cancellation during recovery",
                    task_id=task.task_id,
                )

    def _register_task(self, task: Task, request: TaskCreateRequest, session: Session) -> None:
        self._runtime.tasks[task.task_id] = task
        self._runtime.sessions[task.task_id] = session
        self._runtime.task_requests[task.task_id] = request
        self._runtime.cancel_events[task.task_id] = Event()
