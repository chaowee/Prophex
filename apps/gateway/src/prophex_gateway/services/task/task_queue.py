"""任务队列推进、超时取消、保留期清理与后台巡检线程。"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from threading import Thread

from prophex_gateway.contracts.generated import TaskStatus
from prophex_gateway.models.tasks import Session, Task
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.task.task_lifecycle import TaskLifecycle
from prophex_gateway.services.task.task_persistence import TaskPersistenceCoordinator
from prophex_gateway.services.task.task_runtime import TaskRuntimeState
from prophex_gateway.services.task.task_state import TERMINAL_TASK_STATUSES

_EXPIRE_PRUNE_INTERVAL_SECONDS = 60.0


class TaskQueueManager:
    """管理排队任务 FIFO 提升、队列超时、保留期清理与巡检线程。"""

    def __init__(
        self,
        *,
        runtime: TaskRuntimeState,
        lifecycle: TaskLifecycle,
        persistence: TaskPersistenceCoordinator,
        launch_execution: Callable[[str], None],
        log_service: LogService | None = None,
        queue_timeout_seconds: float = 30.0,
        monitor_interval_seconds: float = 5.0,
        max_task_retention_seconds: float = 3600.0,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._runtime = runtime
        self._clock = clock
        self._lifecycle = lifecycle
        self._persistence = persistence
        self._launch_execution = launch_execution
        self._log_service = log_service
        self._queue_timeout_seconds = float(queue_timeout_seconds)
        self._monitor_interval_seconds = monitor_interval_seconds
        self._max_task_retention_seconds = max_task_retention_seconds
        self._monitor_thread: Thread | None = None

    def set_queue_timeout(self, timeout_seconds: int | float) -> None:
        self._queue_timeout_seconds = float(timeout_seconds)

    def start_monitor(self) -> None:
        """在运行锁与存储初始化完成后启动队列超时巡检线程（幂等）。"""
        with self._runtime.lock:
            if self._monitor_thread is not None and self._monitor_thread.is_alive():
                return
            self._runtime.stop_event.clear()
            self._monitor_thread = Thread(
                target=self._monitor_loop, daemon=True, name="task-monitor"
            )
            self._monitor_thread.start()

    def stop_monitor(self, timeout: float = 1.0) -> None:
        if self._monitor_thread is not None and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=timeout)

    def expire_old_tasks(self) -> None:
        """Remove terminal tasks older than the retention window."""
        with self._runtime.lock:
            barrier = self._expire_old_tasks_locked()
        self._persistence.wait_for(barrier)

    def check_queue_timeout(self) -> None:
        with self._runtime.lock:
            now = self._runtime.now()
            timeout = timedelta(seconds=self._queue_timeout_seconds)
            expired = [
                task_id
                for task_id in self._runtime.queued_task_ids
                if (task := self._runtime.tasks.get(task_id)) is not None
                and task.queued_at is not None
                and now - task.queued_at > timeout
            ]
            for task_id in expired:
                self.cancel_queued_task_locked(task_id, now, reason="queue_timeout")
            if expired and self._log_service:
                self._log_service.warning(
                    "gateway.tasks",
                    f"Queue timeout: cancelled {len(expired)} queued tasks",
                )
            persist_barrier = self._persistence.current_revision if expired else 0
        self._lifecycle.flush_events()
        self._persistence.wait_for(persist_barrier)

    def reconcile_locked(self, now: datetime | None = None) -> str | None:
        if self._runtime.shutting_down.is_set():
            return None
        target_now = now or self._runtime.now()
        return self.promote_next_locked(target_now)

    def promote_next_locked(self, now: datetime) -> str | None:
        if self._runtime.running_task_id is not None:
            return None

        while self._runtime.queued_task_ids:
            task_id = self._runtime.queued_task_ids.popleft()
            task = self._runtime.tasks[task_id]
            if task.status is not TaskStatus.queued:
                continue

            session = self._runtime.sessions[task_id]
            task.status = TaskStatus.running
            task.started_at = now
            task.updated_at = now
            session.status = TaskStatus.running
            session.started_at = now
            self._runtime.running_task_id = task_id
            self._persistence.persist_task_locked(task_id)
            return task_id
        return None

    def _expire_old_tasks_locked(self) -> int:
        now = self._runtime.now()
        cutoff = now - timedelta(seconds=self._max_task_retention_seconds)
        removable = [
            task_id
            for task_id, task in self._runtime.tasks.items()
            if task.status in TERMINAL_TASK_STATUSES
            and task.finished_at is not None
            and task.finished_at < cutoff
        ]
        for task_id in removable:
            self._runtime.tasks.pop(task_id, None)
            self._runtime.sessions.pop(task_id, None)
            self._runtime.task_requests.pop(task_id, None)
            self._runtime.cancel_events.pop(task_id, None)
            self._runtime.worker_threads.pop(task_id, None)
            self._runtime.event_bus.clear_task(task_id)
            self._persistence.queue_delete(task_id)
        self._persistence.queue_prune(cutoff.isoformat())
        cleaned = len(removable)
        if cleaned and self._log_service:
            self._log_service.info(
                "gateway.tasks",
                f"Cleaned up {cleaned} expired tasks",
            )
        return self._persistence.current_revision

    def cancel_queued_task_locked(
        self, task_id: str, now: datetime, *, reason: str | None = None
    ) -> None:
        if task_id not in self._runtime.tasks:
            return
        task = self._runtime.tasks[task_id]
        if task.status is not TaskStatus.queued:
            return
        session = self._runtime.sessions[task_id]
        task.status = TaskStatus.cancelled
        task.updated_at = now
        task.finished_at = now
        task.active_stage = None
        if reason is not None:
            task.error = reason
        session.status = TaskStatus.cancelled
        session.finished_at = now
        self._runtime.queued_task_ids = deque(
            item for item in self._runtime.queued_task_ids if item != task_id
        )
        self.emit_workflow_cancelled(task_id, task, session)
        self._persistence.persist_task_locked(task_id)

    def emit_workflow_cancelled(self, task_id: str, task: Task, session: Session) -> None:
        """Queue the canonical workflow_cancelled event for a cancelled task."""
        self._lifecycle.queue_event(
            task_id,
            session.session_id,
            "workflow_cancelled",
            {
                "status": task.status.value,
                "report_id": task.report_id,
                "active_stage": None,
                "stage_progress": task.stage_progress.model_dump(mode="json"),
            },
        )

    def _monitor_loop(self) -> None:
        last_expire_check = self._clock.monotonic() - _EXPIRE_PRUNE_INTERVAL_SECONDS
        while not self._runtime.stop_event.wait(timeout=self._monitor_interval_seconds):
            try:
                now_mono = self._clock.monotonic()
                should_expire = (now_mono - last_expire_check) >= _EXPIRE_PRUNE_INTERVAL_SECONDS
                with self._runtime.lock:
                    launched_task_id = self.reconcile_locked()
                    if should_expire:
                        self._expire_old_tasks_locked()
                        last_expire_check = now_mono
                    persist_barrier = (
                        self._persistence.current_revision
                        if launched_task_id is not None or should_expire
                        else 0
                    )
                if persist_barrier:
                    self._persistence.wait_for(persist_barrier)
                if launched_task_id is not None:
                    self._launch_execution(launched_task_id)
                self.check_queue_timeout()
            except Exception as exc:
                if self._log_service:
                    self._log_service.warning(
                        "gateway.tasks",
                        f"Task monitor iteration failed: {exc}",
                    )
