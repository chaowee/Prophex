from __future__ import annotations

import json
import time
import traceback
from collections import deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from statistics import median
from threading import Event, RLock, Thread, current_thread
from typing import Any, Callable, Literal
from uuid import uuid4

from prophex_gateway.error_codes import QUEUE_FULL, TASK_ALREADY_ACTIVE
from prophex_gateway.models.tasks import (
    Session,
    Task,
    TaskCreateRequest,
    TaskCreateResponse,
    TaskStatus,
)
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import AnalysisOrchestratorProtocol, StorageBackend
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.task.task_lifecycle import TaskLifecycle, TaskLifecycleState
from prophex_gateway.services.task.task_state import (
    QUEUE_ORDER_UNKNOWN,
    expire_timed_out_queued_tasks_locked,
    is_task_in_flight,
    parse_persisted_task,
    restore_unfinished_tasks_locked,
)

_RUNTIME_TASK_HISTORY_LIMIT = 20
_FALLBACK_TIMEOUT_SECONDS = 600
_EXPIRE_PRUNE_INTERVAL_SECONDS = 60.0


def _normalize_symbol(symbol: str) -> str:
    """统一交易对归一化入口：大写归一，供判重与查询共用同一规范化结果比对。"""
    return symbol.upper()


class TaskAlreadyActiveError(RuntimeError):
    pass


class TaskService:
    def __init__(
        self,
        event_bus: EventBus,
        log_service: LogService | None = None,
        *,
        queue_timeout_seconds: float = 30.0,
        progress_interval_seconds: float = 0.15,
        completion_interval_seconds: float = 0.30,
        monitor_interval_seconds: float = 5.0,
        max_task_retention_seconds: float = 3600.0,
        storage: StorageBackend | None = None,
        now: Callable[[], datetime] | None = None,
        auto_start_monitor: bool = True,
    ) -> None:
        self._event_bus = event_bus
        self._log_service = log_service
        self._tasks: dict[str, Task] = {}
        self._sessions: dict[str, Session] = {}
        self._task_requests: dict[str, TaskCreateRequest] = {}
        self._queued_task_ids: deque[str] = deque()
        self._cancel_events: dict[str, Event] = {}
        self._worker_threads: dict[str, Thread] = {}
        self._lock = RLock()
        self._stop_event = Event()
        self._shutting_down = Event()
        self._recent_durations: deque[float] = deque(maxlen=_RUNTIME_TASK_HISTORY_LIMIT)
        self._progress_interval_seconds = progress_interval_seconds
        self._completion_interval_seconds = completion_interval_seconds
        self._monitor_interval_seconds = monitor_interval_seconds
        self._queue_timeout_seconds = queue_timeout_seconds
        self._max_task_retention_seconds = max_task_retention_seconds
        self._orchestrator: AnalysisOrchestratorProtocol | None = None
        self._settings_service: SettingsService | None = None
        self._storage = storage
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._state = TaskLifecycleState(
            lock=self._lock,
            tasks=self._tasks,
            sessions=self._sessions,
            event_bus=self._event_bus,
            persist_task=self._persist_task_locked,
            log_service=self._log_service,
            now=self._now,
            on_terminal_duration=self._record_terminal_duration_locked,
        )
        self._lifecycle = TaskLifecycle(self._state)
        self._seed_recent_durations_from_storage()
        self._monitor_thread: Thread | None = None
        if auto_start_monitor:
            self.start_monitor()

    def start_monitor(self) -> None:
        """在运行锁与存储初始化完成后启动队列超时巡检线程（幂等）。"""
        with self._lock:
            if self._monitor_thread is not None and self._monitor_thread.is_alive():
                return
            self._stop_event.clear()
            self._monitor_thread = Thread(
                target=self._monitor_loop, daemon=True, name="task-monitor"
            )
            self._monitor_thread.start()

    @property
    def _running_task_id(self) -> str | None:
        return self._state.running_task_id

    @_running_task_id.setter
    def _running_task_id(self, task_id: str | None) -> None:
        self._state.running_task_id = task_id

    def record_workflow_started(self, task_id: str, *, total_stages: int) -> None:
        self._lifecycle.record_workflow_started(task_id, total_stages=total_stages)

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
        self._lifecycle.record_stage_event(
            task_id,
            active_stage,
            event_type,
            payload,
            completed_stages=completed_stages,
            total_stages=total_stages,
            current_index=current_index,
            current_label=current_label,
            current_note=current_note,
            concurrent=concurrent,
        )

    def record_report_updated(self, task_id: str, report_id: str, report_status: str) -> None:
        self._lifecycle.record_report_updated(task_id, report_id, report_status)

    def emit_event(
        self, task_id: str, event_type: str, payload: dict[str, Any] | None = None
    ) -> None:
        self._lifecycle.emit_event(task_id, event_type, payload)

    def complete_execution(self, task_id: str, report_id: str) -> None:
        self._lifecycle.complete_execution(task_id, report_id)

    def complete_cancelled_execution(self, task_id: str, report_id: str) -> None:
        self._lifecycle.complete_cancelled_execution(task_id, report_id)

    def finish_cancelled_without_report(self, task_id: str) -> None:
        self._lifecycle.finish_cancelled_without_report(task_id)

    def fail_execution(self, task_id: str, error: str) -> None:
        self._lifecycle.fail_execution(task_id, error)

    @property
    def completion_interval_seconds(self) -> float:
        return self._completion_interval_seconds

    def set_orchestrator(self, orchestrator: AnalysisOrchestratorProtocol) -> None:
        self._orchestrator = orchestrator

    def set_settings_service(self, settings_service: SettingsService) -> None:
        self._settings_service = settings_service
        self._queue_timeout_seconds = float(
            settings_service.workflow_defaults().queue_timeout_seconds
        )

    def update_queue_timeout(self, timeout_seconds: int | float) -> None:
        self._queue_timeout_seconds = float(timeout_seconds)

    def create_task(self, payload: TaskCreateRequest) -> TaskCreateResponse:
        now = self._now()
        task_id = f"task_{uuid4().hex[:12]}"
        session_id = f"session_{uuid4().hex[:12]}"
        launched_task_id: str | None = None

        error_to_raise: Exception | None = None
        response: TaskCreateResponse | None = None
        with self._lock:
            promoted_existing = self._reconcile_locked(now)
            normalized_symbol = _normalize_symbol(payload.symbol)
            if any(
                task.symbol == normalized_symbol and is_task_in_flight(task)
                for task in self._tasks.values()
            ):
                launched_task_id = promoted_existing
                error_to_raise = TaskAlreadyActiveError(TASK_ALREADY_ACTIVE)
            elif self._running_task_id and self._queued_task_ids:
                if self._log_service:
                    self._log_service.warning(
                        "gateway.tasks",
                        "Analysis queue full",
                        symbol=payload.symbol,
                    )
                launched_task_id = promoted_existing
                error_to_raise = OverflowError(QUEUE_FULL)
            else:
                initial_status = (
                    TaskStatus.running if self._running_task_id is None else TaskStatus.queued
                )
                effective_task_risk = (
                    Decimal(payload.position_inputs.risk_per_trade)
                    if payload.position_inputs is not None
                    and payload.position_inputs.risk_per_trade is not None
                    else payload.risk_per_trade
                )
                task = Task(
                    task_id=task_id,
                    symbol=payload.symbol,
                    output_language=payload.output_language,
                    status=initial_status,
                    workflow_snapshot=payload.workflow.model_copy(deep=True),
                    created_at=now,
                    updated_at=now,
                    queued_at=now if initial_status is TaskStatus.queued else None,
                    started_at=now if initial_status is TaskStatus.running else None,
                    risk_per_trade=effective_task_risk,
                )
                session = Session(
                    session_id=session_id,
                    task_id=task_id,
                    created_at=now,
                    status=initial_status,
                    queued_at=task.queued_at,
                    started_at=task.started_at,
                )
                self._tasks[task_id] = task
                self._sessions[task_id] = session
                self._task_requests[task_id] = payload
                self._cancel_events[task_id] = Event()

                if initial_status is TaskStatus.running:
                    self._running_task_id = task_id
                    launched_task_id = task_id
                else:
                    self._queued_task_ids.append(task_id)
                    launched_task_id = promoted_existing

                if self._log_service:
                    self._log_service.info(
                        "gateway.tasks",
                        "Task created",
                        task_id=task_id,
                        symbol=payload.symbol,
                    )

                self._persist_task_locked(task_id)

                response = TaskCreateResponse(
                    task_id=task_id,
                    output_language=task.output_language,
                    status=task.status,
                    workflow_snapshot=task.workflow_snapshot.model_copy(deep=True),
                )
        if launched_task_id is not None:
            self._launch_execution(launched_task_id)
        if error_to_raise is not None:
            raise error_to_raise
        assert response is not None
        return response

    def get_task(self, task_id: str) -> Task:
        launched_task_id: str | None = None
        with self._lock:
            launched_task_id = self._reconcile_locked()
            task = self._with_live_stage_progress(self._tasks[task_id])
            queue_position = 0 if task_id == self._running_task_id else None
            if task.status is TaskStatus.queued:
                queue_position = list(self._queued_task_ids).index(task_id) + 1
            wait = None
            if queue_position is not None and queue_position > 0:
                wait = self._estimate_wait_seconds_locked() * queue_position
            result = task.model_copy(
                update={
                    "queue_position": queue_position,
                    "queue_capacity": 1,
                    "estimated_wait_seconds": wait,
                },
                deep=True,
            )
        if launched_task_id is not None:
            self._launch_execution(launched_task_id)
        return result

    def get_task_request(self, task_id: str) -> TaskCreateRequest:
        with self._lock:
            return self._task_requests[task_id]

    def find_active_task_for_symbol(self, symbol: str) -> Task | None:
        normalized_symbol = _normalize_symbol(symbol)
        with self._lock:
            for task in self._tasks.values():
                if task.symbol == normalized_symbol and is_task_in_flight(task):
                    return task.model_copy(deep=True)
        return None

    def estimate_wait_seconds(self) -> int:
        """Estimated wait for a queued task, based on historical durations."""
        with self._lock:
            return self._estimate_wait_seconds_locked()

    def expire_old_tasks(self) -> None:
        """Remove terminal tasks older than the retention window."""
        with self._lock:
            self._expire_old_tasks_locked()

    def restore_unfinished_tasks(self) -> None:
        self._seed_recent_durations_from_storage()
        with self._lock:
            restored, launched_task_id = restore_unfinished_tasks_locked(self)
        for task_id in restored:
            self.emit_event(
                task_id, "workflow_restarted", {"restart_count": self._tasks[task_id].restart_count}
            )
        if launched_task_id is not None:
            self._launch_execution(launched_task_id)

    def _seed_recent_durations_from_storage(self) -> None:
        """在锁外从持久化历史一次性预热耗时缓存，避免请求持锁期间执行 SQLite I/O。"""
        if self._storage is None or not self._storage.is_connected():
            return
        seeded: list[float] = []
        for row in self._storage.list_recent_runtime_tasks(limit=_RUNTIME_TASK_HISTORY_LIMIT):
            persisted = parse_persisted_task(row)
            if persisted is None:
                continue
            task, _ = persisted
            if task.started_at is not None and task.finished_at is not None:
                seeded.append(max((task.finished_at - task.started_at).total_seconds(), 0.0))
        with self._lock:
            self._recent_durations.clear()
            self._recent_durations.extend(seeded[-_RUNTIME_TASK_HISTORY_LIMIT:])

    def _record_terminal_duration_locked(self, duration_seconds: float) -> None:
        self._recent_durations.append(max(duration_seconds, 0.0))

    def _persist_task_locked(self, task_id: str) -> None:
        if self._storage is None or task_id not in self._tasks:
            return
        task = self._tasks[task_id]
        request = self._task_requests[task_id]
        session = self._sessions[task_id]
        try:
            queue_order = list(self._queued_task_ids).index(task_id) + 1
        except ValueError:
            queue_order = 0 if task_id == self._running_task_id else QUEUE_ORDER_UNKNOWN
        self._storage.upsert_runtime_task(
            task_id=task_id,
            request_json=json.dumps(request.model_dump(mode="json"), ensure_ascii=True),
            task_json=json.dumps(task.model_dump(mode="json"), ensure_ascii=True),
            session_json=json.dumps(session.model_dump(mode="json"), ensure_ascii=True),
            queue_order=queue_order,
        )

    def _estimate_wait_seconds_locked(self) -> int:
        if self._recent_durations:
            return max(1, int(median(self._recent_durations)))
        if self._settings_service is not None:
            return int(self._settings_service.workflow_defaults().analysis_global_timeout_seconds)
        return _FALLBACK_TIMEOUT_SECONDS

    def cancel_task(self, task_id: str) -> Task:
        to_launch: list[str] = []
        with self._lock:
            reconciled = self._reconcile_locked()
            if reconciled is not None:
                to_launch.append(reconciled)
            task = self._tasks[task_id]
            session = self._sessions[task_id]
            if task.status in {TaskStatus.completed, TaskStatus.failed, TaskStatus.cancelled}:
                task_copy = task.model_copy(deep=True)
            else:
                now = self._now()
                task.cancel_requested_at = now

                if task_id == self._running_task_id:
                    task.status = TaskStatus.cancelled
                    task.updated_at = now
                    task.active_stage = "cancelling"
                    session.status = TaskStatus.cancelled
                    self._cancel_events[task_id].set()
                    self._event_bus.append(
                        task_id,
                        session.session_id,
                        "workflow_cancelling",
                        {"task_id": task_id, "reason": "user_requested"},
                    )
                else:
                    task.status = TaskStatus.cancelled
                    task.updated_at = now
                    task.finished_at = now
                    task.active_stage = None
                    session.status = TaskStatus.cancelled
                    session.finished_at = now
                    self._queued_task_ids = deque(
                        item for item in self._queued_task_ids if item != task_id
                    )
                    self._emit_workflow_cancelled(task_id, task, session)

                if self._log_service:
                    self._log_service.info("gateway.tasks", "Task cancelled", task_id=task_id)
                if task_id != self._running_task_id:
                    promoted = self._promote_next_locked(now)
                    if promoted is not None:
                        to_launch.append(promoted)
                self._persist_task_locked(task_id)
                task_copy = task.model_copy(deep=True)
        for pending_id in to_launch:
            self._launch_execution(pending_id)
        return task_copy

    def get_session(self, task_id: str) -> Session:
        with self._lock:
            launched_task_id = self._reconcile_locked()
            session_copy = self._sessions[task_id].model_copy(deep=True)
        if launched_task_id is not None:
            self._launch_execution(launched_task_id)
        return session_copy

    def get_symbol_status(self, symbol: str) -> str | None:
        normalized_symbol = _normalize_symbol(symbol)
        with self._lock:
            launched_task_id = self._reconcile_locked()
            tasks = [
                task
                for task in self._tasks.values()
                if _normalize_symbol(task.symbol) == normalized_symbol
            ]
        if launched_task_id is not None:
            self._launch_execution(launched_task_id)
        if any(is_task_in_flight(task) for task in tasks):
            return "running"
        if any(task.status is TaskStatus.completed for task in tasks):
            return "ready"
        return None

    def shutdown(self) -> None:
        self._stop_event.set()
        self._shutting_down.set()
        if self._monitor_thread is not None and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=1)
        current_ident = current_thread().ident
        with self._lock:
            worker_threads = list(self._worker_threads.values())
        for thread in worker_threads:
            if thread.ident == current_ident:
                continue
            if thread.is_alive():
                thread.join(timeout=1)
        self._event_bus.clear()

    def try_enqueue(self) -> tuple[Literal["accepted", "queued", "rejected"], str | None]:
        with self._lock:
            launched_task_id = self._reconcile_locked()
            if self._running_task_id is None:
                outcome: tuple[Literal["accepted", "queued", "rejected"], str | None] = (
                    "accepted",
                    None,
                )
            elif not self._queued_task_ids:
                outcome = ("queued", None)
            else:
                outcome = ("rejected", QUEUE_FULL)
        if launched_task_id is not None:
            self._launch_execution(launched_task_id)
        return outcome

    def check_queue_timeout(self) -> None:
        with self._lock:
            now = self._now()
            expired = expire_timed_out_queued_tasks_locked(self, now)
            if expired and self._log_service:
                self._log_service.warning(
                    "gateway.tasks",
                    f"Queue timeout: cancelled {len(expired)} queued tasks",
                )

    def request_cancel(self, task_id: str) -> Task:
        return self.cancel_task(task_id)

    def should_cancel(self, task_id: str) -> bool:
        event = self._cancel_events.get(task_id)
        return event.is_set() if event is not None else False

    def is_shutting_down(self) -> bool:
        return self._shutting_down.is_set()

    def _monitor_loop(self) -> None:
        last_expire_check = time.monotonic() - _EXPIRE_PRUNE_INTERVAL_SECONDS
        while not self._stop_event.wait(timeout=self._monitor_interval_seconds):
            try:
                now_mono = time.monotonic()
                should_expire = (now_mono - last_expire_check) >= _EXPIRE_PRUNE_INTERVAL_SECONDS
                with self._lock:
                    launched_task_id = self._reconcile_locked()
                    if should_expire:
                        self._expire_old_tasks_locked()
                        last_expire_check = now_mono
                if launched_task_id is not None:
                    self._launch_execution(launched_task_id)
                self.check_queue_timeout()
            except Exception as exc:
                if self._log_service:
                    self._log_service.warning(
                        "gateway.tasks",
                        f"Task monitor iteration failed: {exc}",
                    )

    def _reconcile_locked(self, now: datetime | None = None) -> str | None:
        if self._shutting_down.is_set():
            return None
        now = now or self._now()
        return self._promote_next_locked(now)

    def _promote_next_locked(self, now: datetime) -> str | None:
        if self._running_task_id is not None:
            return None

        while self._queued_task_ids:
            task_id = self._queued_task_ids.popleft()
            task = self._tasks[task_id]
            if task.status is not TaskStatus.queued:
                continue

            session = self._sessions[task_id]
            task.status = TaskStatus.running
            task.started_at = now
            task.updated_at = now
            session.status = TaskStatus.running
            session.started_at = now
            self._running_task_id = task_id
            self._persist_task_locked(task_id)
            return task_id
        return None

    def _expire_old_tasks_locked(self) -> None:
        now = self._now()
        cutoff = now - timedelta(seconds=self._max_task_retention_seconds)
        removable = []
        for task_id, task in self._tasks.items():
            if task.status in {TaskStatus.completed, TaskStatus.failed, TaskStatus.cancelled}:
                if task.finished_at and task.finished_at < cutoff:
                    removable.append(task_id)
        for task_id in removable:
            self._tasks.pop(task_id, None)
            self._sessions.pop(task_id, None)
            self._task_requests.pop(task_id, None)
            self._cancel_events.pop(task_id, None)
            self._worker_threads.pop(task_id, None)
            self._event_bus.clear_task(task_id)
            if self._storage is not None:
                self._storage.delete_runtime_task(task_id)
        pruned_persisted = 0
        if self._storage is not None:
            pruned_persisted = self._storage.prune_expired_runtime_tasks(
                cutoff.isoformat(), terminal_queue_order=QUEUE_ORDER_UNKNOWN
            )
        cleaned = len(removable) + pruned_persisted
        if cleaned and self._log_service:
            self._log_service.info(
                "gateway.tasks",
                f"Cleaned up {cleaned} expired tasks",
            )

    def _cancel_queued_task_locked(
        self, task_id: str, now: datetime, *, reason: str | None = None
    ) -> None:
        if task_id not in self._tasks:
            return
        task = self._tasks[task_id]
        if task.status is not TaskStatus.queued:
            return
        session = self._sessions[task_id]
        task.status = TaskStatus.cancelled
        task.updated_at = now
        task.finished_at = now
        task.active_stage = None
        if reason is not None:
            task.error = reason
        session.status = TaskStatus.cancelled
        session.finished_at = now
        self._queued_task_ids = deque(item for item in self._queued_task_ids if item != task_id)
        self._emit_workflow_cancelled(task_id, task, session)
        self._persist_task_locked(task_id)

    def _emit_workflow_cancelled(self, task_id: str, task: Task, session: "Session") -> None:
        """Emit the canonical workflow_cancelled event for a cancelled task."""
        self._event_bus.append(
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

    def _launch_execution(self, task_id: str) -> None:
        if self._orchestrator is None:
            return
        with self._lock:
            existing = self._worker_threads.get(task_id)
            if existing is not None and existing.is_alive():
                return
            thread = Thread(target=self._run_execution, args=(task_id,), daemon=True)
            self._worker_threads[task_id] = thread
        thread.start()

    def _with_live_stage_progress(self, task: Task) -> Task:
        if task.status is not TaskStatus.running:
            return task
        progress = task.stage_progress.model_copy(deep=True)
        if progress.current_started_at is not None:
            now = self._now()
            progress.current_elapsed_ms = max(
                int((now - progress.current_started_at).total_seconds() * 1000),
                0,
            )
        return task.model_copy(update={"stage_progress": progress})

    def _run_execution(self, task_id: str) -> None:
        try:
            if self._orchestrator is None:
                raise RuntimeError("Analysis orchestrator is unavailable")
            self._orchestrator.execute(self, task_id)
        except Exception as exc:
            if self._log_service:
                self._log_service.error(
                    "task_service",
                    f"task execution failed: {type(exc).__name__}: {exc}\n{traceback.format_exc()}",
                    task_id=task_id,
                )
            # `task.error` 是 API 可见的数据字段：语言中立写成，异常文本原样保留。
            self.fail_execution(task_id, f"task execution failed: {type(exc).__name__}: {exc}")
        finally:
            shutting_down = self.is_shutting_down()
            launched_task_id: str | None = None
            with self._lock:
                if self._running_task_id == task_id:
                    task = self._tasks.get(task_id)
                    if not shutting_down and task is not None:
                        if task.status not in {
                            TaskStatus.completed,
                            TaskStatus.failed,
                            TaskStatus.cancelled,
                        }:
                            self._lifecycle.fail_execution(
                                task_id,
                                "task execution exited without reaching a terminal state",
                            )
                        elif task.status is TaskStatus.cancelled and task.finished_at is None:
                            self._lifecycle.finish_cancelled_without_report(task_id)
                    self._running_task_id = None
                if not shutting_down:
                    launched_task_id = self._reconcile_locked()
            if launched_task_id is not None:
                self._launch_execution(launched_task_id)
