from __future__ import annotations

from threading import RLock
from typing import Any

from prophex_gateway.contracts.generated import TaskStatus
from prophex_gateway.models.tasks import Session, StageProgress, Task
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.task.task_runtime import TaskRuntimeState


class TaskLifecycle:
    """Task event and terminal-state transitions shared by TaskService."""

    def __init__(self, state: TaskRuntimeState) -> None:
        self._state = state

    @property
    def _lock(self) -> RLock:
        return self._state.lock

    @property
    def _tasks(self) -> dict[str, Task]:
        return self._state.tasks

    @property
    def _sessions(self) -> dict[str, Session]:
        return self._state.sessions

    @property
    def _event_bus(self) -> EventBus:
        return self._state.event_bus

    def queue_event(
        self, task_id: str, session_id: str, event_type: str, payload: dict[str, Any]
    ) -> None:
        self._state.pending_events.append((task_id, session_id, event_type, payload))

    def flush_events(self) -> None:
        with self._state.event_flush_lock:
            while True:
                with self._lock:
                    if not self._state.pending_events:
                        return
                    batch = self._state.pending_events
                    self._state.pending_events = []
                for index, (task_id, session_id, event_type, payload) in enumerate(batch):
                    try:
                        self._event_bus.append(task_id, session_id, event_type, payload)
                    except BaseException:
                        with self._lock:
                            self._state.pending_events[:0] = batch[index:]
                        raise

    @property
    def _running_task_id(self) -> str | None:
        return self._state.running_task_id

    @_running_task_id.setter
    def _running_task_id(self, task_id: str | None) -> None:
        self._state.running_task_id = task_id

    @property
    def _log_service(self) -> LogService | None:
        return self._state.log_service

    def _persist_task_locked(self, task_id: str) -> None:
        self._state.persist_task(task_id)

    def _finish_terminal_locked(
        self,
        task_id: str,
        task: Task,
        session: Session,
        event_type: str,
        lead_key: str,
        lead_value: Any,
    ) -> None:
        """终态的三件收尾（事件、释放运行槽、落库）与事件四键的写法只此一处。

        `lead_key` 是四种终态各自的第一格（完成/取消是 `report_id`，失败是 `error`）：
        它必须排在 `status` 前面，保持既有事件载荷的键序。调用方已持锁。
        """
        self.queue_event(
            task_id,
            session.session_id,
            event_type,
            {
                lead_key: lead_value,
                "status": task.status.value,
                "active_stage": None,
                "stage_progress": task.stage_progress.model_dump(mode="json"),
            },
        )
        if self._running_task_id == task_id:
            self._running_task_id = None
        if (
            self._state.on_terminal_duration is not None
            and task.started_at is not None
            and task.finished_at is not None
        ):
            self._state.on_terminal_duration(
                max((task.finished_at - task.started_at).total_seconds(), 0.0)
            )
        self._persist_task_locked(task_id)

    def record_workflow_started(self, task_id: str, *, total_stages: int) -> None:
        with self._lock:
            task = self._tasks[task_id]
            if task.status in {TaskStatus.cancelled, TaskStatus.completed, TaskStatus.failed}:
                return
            now = self._state.now()
            session = self._sessions[task_id]
            task.stage_progress = StageProgress(
                completed_stages=0,
                total_stages=total_stages,
                current_index=0,
                current_label="workflow",
                active_labels=["workflow"],
                current_started_at=now,
            )
            task.updated_at = now
            self.queue_event(
                task_id,
                session.session_id,
                "workflow_started",
                {
                    "status": task.status.value,
                    "workflow_snapshot": task.workflow_snapshot.model_dump(mode="json"),
                    "stage_progress": task.stage_progress.model_dump(mode="json"),
                },
            )
            self._persist_task_locked(task_id)

    def record_stage_event(
        self,
        task_id: str,
        active_stage: str,
        event_type: str,
        payload: dict[str, Any],
        *,
        completed_stages: int | None = None,
        total_stages: int | None = None,
        current_index: int | None = None,
        current_label: str | None = None,
        current_note: str | None = None,
        concurrent: bool = False,
    ) -> None:
        with self._lock:
            task = self._tasks[task_id]
            if task.status in {TaskStatus.cancelled, TaskStatus.completed, TaskStatus.failed}:
                return
            now = self._state.now()
            session = self._sessions[task_id]
            task.active_stage = active_stage
            progress = task.stage_progress.model_copy(deep=True)
            previous_label = progress.current_label
            if completed_stages is not None:
                progress.completed_stages = completed_stages
            if total_stages is not None:
                progress.total_stages = total_stages
            if current_index is not None:
                progress.current_index = current_index
            if current_label is not None:
                progress.current_label = current_label
            if current_note is not None:
                progress.current_note = current_note
            elif event_type == "stage_started":
                progress.current_note = None
            if event_type == "stage_started":
                stage_label = current_label or active_stage
                if concurrent:
                    if stage_label and stage_label not in progress.active_labels:
                        progress.active_labels.append(stage_label)
                    if progress.current_started_at is None:
                        progress.current_started_at = now
                        progress.current_elapsed_ms = 0
                else:
                    progress.active_labels = [stage_label] if stage_label else []
                    progress.current_started_at = now
                    progress.current_elapsed_ms = 0
            else:
                started_at = progress.current_started_at or now
                progress.current_elapsed_ms = max(
                    int((now - started_at).total_seconds() * 1000),
                    0,
                )
                if event_type in {"stage_completed", "stage_degraded"}:
                    completed_label = current_label or active_stage or previous_label
                    if completed_label:
                        progress.active_labels = [
                            label for label in progress.active_labels if label != completed_label
                        ]
                        if progress.active_labels:
                            progress.current_label = progress.active_labels[0]
                        progress.last_completed_label = completed_label
                        if completed_label not in progress.completed_labels:
                            progress.completed_labels.append(completed_label)
                        if (
                            event_type == "stage_degraded"
                            and completed_label not in progress.degraded_labels
                        ):
                            progress.degraded_labels.append(completed_label)
                        elif (
                            event_type == "stage_completed"
                            and completed_label in progress.degraded_labels
                        ):
                            progress.degraded_labels.remove(completed_label)
            task.stage_progress = progress
            task.updated_at = now
            self.queue_event(
                task_id,
                session.session_id,
                event_type,
                {
                    "active_stage": active_stage,
                    "stage_progress": progress.model_dump(mode="json"),
                    **payload,
                },
            )
            self._persist_task_locked(task_id)

    def record_report_updated(self, task_id: str, report_id: str, report_status: str) -> None:
        with self._lock:
            task = self._tasks[task_id]
            session = self._sessions[task_id]
            task.report_id = report_id
            task.updated_at = self._state.now()
            self.queue_event(
                task_id,
                session.session_id,
                "report_updated",
                {
                    "report_id": report_id,
                    "report_status": report_status,
                    "active_stage": task.active_stage,
                    "stage_progress": task.stage_progress.model_dump(mode="json"),
                },
            )
            self._persist_task_locked(task_id)

    def emit_event(
        self, task_id: str, event_type: str, payload: dict[str, Any] | None = None
    ) -> None:
        """Emit a custom event via the EventBus for this task."""
        with self._lock:
            session = self._sessions[task_id]
            self.queue_event(task_id, session.session_id, event_type, payload or {})
            self._persist_task_locked(task_id)

    def complete_execution(self, task_id: str, report_id: str) -> None:
        with self._lock:
            now = self._state.now()
            task = self._tasks[task_id]
            if task.status in {TaskStatus.cancelled, TaskStatus.completed, TaskStatus.failed}:
                return
            session = self._sessions[task_id]
            task.status = TaskStatus.completed
            task.report_id = report_id
            task.active_stage = None
            task.stage_progress.completed_stages = max(
                task.stage_progress.completed_stages,
                task.stage_progress.total_stages,
            )
            task.stage_progress.current_index = task.stage_progress.total_stages
            task.stage_progress.current_label = None
            task.stage_progress.active_labels = []
            task.stage_progress.current_started_at = None
            task.finished_at = now
            task.updated_at = now
            session.status = TaskStatus.completed
            session.finished_at = now
            self._finish_terminal_locked(
                task_id, task, session, "workflow_completed", "report_id", report_id
            )
        if self._log_service:
            self._log_service.info(
                "gateway.tasks",
                "Task completed",
                task_id=task_id,
                report_id=report_id,
            )

    def complete_cancelled_execution(self, task_id: str, report_id: str) -> None:
        with self._lock:
            now = self._state.now()
            task = self._tasks[task_id]
            # cancel_task marks a running task as cancelled immediately so the UI can
            # reflect the request. It still needs this terminal transition to save a
            # partial report, release the running slot, and close the session.
            if task.status in {TaskStatus.completed, TaskStatus.failed} or (
                task.status is TaskStatus.cancelled and task.finished_at is not None
            ):
                return
            task.status = TaskStatus.cancelled
            session = self._sessions[task_id]
            session.status = TaskStatus.cancelled
            task.report_id = report_id
            task.active_stage = None
            task.stage_progress.active_labels = []
            task.stage_progress.current_started_at = None
            task.finished_at = now
            task.updated_at = now
            session.finished_at = now
            self._finish_terminal_locked(
                task_id, task, session, "workflow_cancelled", "report_id", report_id
            )

    def finish_cancelled_without_report(self, task_id: str) -> None:
        with self._lock:
            now = self._state.now()
            task = self._tasks[task_id]
            if task.status in {TaskStatus.completed, TaskStatus.failed} or (
                task.status is TaskStatus.cancelled and task.finished_at is not None
            ):
                return
            task.status = TaskStatus.cancelled
            session = self._sessions[task_id]
            session.status = TaskStatus.cancelled
            task.active_stage = None
            task.stage_progress.active_labels = []
            task.stage_progress.current_started_at = None
            task.finished_at = now
            task.updated_at = now
            session.finished_at = now
            self._finish_terminal_locked(
                task_id, task, session, "workflow_cancelled", "report_id", task.report_id
            )

    def fail_execution(self, task_id: str, error: str) -> None:
        with self._lock:
            now = self._state.now()
            task = self._tasks[task_id]
            if task.status in {TaskStatus.completed, TaskStatus.failed}:
                return
            if task.status is TaskStatus.cancelled and task.finished_at is not None:
                return
            session = self._sessions[task_id]
            if task.status is TaskStatus.cancelled:
                # 取消决策之后 worker 才抛的异常：取消仍是终态语义（用户要的是停止），
                # 这里只负责收口——置 finished_at、释放运行槽。否则僵尸任务占着
                # `_running_task_id`，队列与新任务全被卡到重启。
                task.active_stage = None
                task.stage_progress.active_labels = []
                task.stage_progress.current_started_at = None
                task.finished_at = now
                task.updated_at = now
                session.status = TaskStatus.cancelled
                session.finished_at = now
                self._finish_terminal_locked(
                    task_id, task, session, "workflow_cancelled", "report_id", task.report_id
                )
                return
            task.status = TaskStatus.failed
            task.error = error
            task.active_stage = None
            started_at = task.stage_progress.current_started_at or now
            task.stage_progress.current_elapsed_ms = max(
                int((now - started_at).total_seconds() * 1000),
                0,
            )
            task.stage_progress.active_labels = []
            task.stage_progress.current_started_at = None
            task.finished_at = now
            task.updated_at = now
            session.status = TaskStatus.failed
            session.finished_at = now
            self._finish_terminal_locked(task_id, task, session, "stage_failed", "error", error)
        if self._log_service:
            self._log_service.error(
                "gateway.tasks",
                "Task failed",
                task_id=task_id,
            )
