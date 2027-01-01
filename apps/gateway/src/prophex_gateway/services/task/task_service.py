from __future__ import annotations

from collections import deque
from datetime import datetime
from decimal import Decimal
from threading import Event
from typing import Any, Callable, Literal
from uuid import uuid4

from prophex_gateway.contracts.generated import TaskStatus
from prophex_gateway.error_codes import QUEUE_FULL, TASK_ALREADY_ACTIVE
from prophex_gateway.models.symbols import parse_symbol
from prophex_gateway.models.tasks import (
    Session,
    Task,
    TaskCreateRequest,
    TaskCreateResponse,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import (
    AnalysisOrchestratorProtocol,
    RuntimeTaskStorage,
)
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.task.task_estimator import TaskWaitEstimator
from prophex_gateway.services.task.task_executor import TaskExecutor
from prophex_gateway.services.task.task_lifecycle import TaskLifecycle
from prophex_gateway.services.task.task_persistence import TaskPersistenceCoordinator
from prophex_gateway.services.task.task_queries import TaskQueries
from prophex_gateway.services.task.task_queue import TaskQueueManager
from prophex_gateway.services.task.task_recovery import TaskRecoveryService
from prophex_gateway.services.task.task_runtime import TaskRuntimeState
from prophex_gateway.services.task.task_state import TERMINAL_TASK_STATUSES, is_task_in_flight


class TaskAlreadyActiveError(RuntimeError):
    def __init__(
        self, message: str = TASK_ALREADY_ACTIVE, *, active_task: Task | None = None
    ) -> None:
        self.active_task = active_task
        super().__init__(message)


class TaskShuttingDownError(RuntimeError):
    """网关已进入停机回收态，不再接收新的分析任务。"""


EnqueueOutcome = Literal["accepted", "queued", "rejected"]


class TaskService:
    def __init__(
        self,
        event_bus: EventBus,
        log_service: LogService | None = None,
        *,
        queue_timeout_seconds: float = 30.0,
        completion_interval_seconds: float = 0.30,
        monitor_interval_seconds: float = 5.0,
        max_task_retention_seconds: float = 3600.0,
        storage: RuntimeTaskStorage | None = None,
        now: Callable[[], datetime] | None = None,
        clock: Clock = SYSTEM_CLOCK,
        auto_start_monitor: bool = True,
    ) -> None:
        self.completion_interval_seconds = completion_interval_seconds
        self._clock = clock
        runtime = TaskRuntimeState(
            event_bus=event_bus,
            log_service=log_service,
            now=now or clock.now,
        )
        self._runtime = runtime
        self._lock = runtime.lock
        self._tasks = runtime.tasks
        self._persistence = TaskPersistenceCoordinator(runtime, storage, log_service=log_service)
        runtime.persist_task = self._persistence.persist_task_locked
        self._lifecycle = TaskLifecycle(runtime)
        self._estimator = TaskWaitEstimator(runtime)
        runtime.on_terminal_duration = self._estimator.record_terminal_duration
        self._executor = TaskExecutor(
            runtime=runtime,
            lifecycle=self._lifecycle,
            persistence=self._persistence,
            task_service=self,
            clock=clock,
        )
        self.queue = TaskQueueManager(
            runtime=runtime,
            lifecycle=self._lifecycle,
            persistence=self._persistence,
            launch_execution=self._executor.launch_execution,
            log_service=log_service,
            queue_timeout_seconds=queue_timeout_seconds,
            monitor_interval_seconds=monitor_interval_seconds,
            max_task_retention_seconds=max_task_retention_seconds,
            clock=clock,
        )
        self._executor.bind_queue(self.queue)
        self.queries = TaskQueries(
            runtime=runtime,
            estimator=self._estimator,
            queue=self.queue,
            persistence=self._persistence,
            launch_execution=self._executor.launch_execution,
        )
        self._recovery = TaskRecoveryService(
            runtime=runtime,
            lifecycle=self._lifecycle,
            persistence=self._persistence,
            queue=self.queue,
            estimator=self._estimator,
            launch_execution=self._executor.launch_execution,
            max_task_retention_seconds=max_task_retention_seconds,
        )
        self._recovery.seed_wait_history()
        if auto_start_monitor:
            self.start_monitor()

    def start_monitor(self) -> None:
        """在运行锁与存储初始化完成后启动队列超时巡检线程（幂等）。"""
        self.queue.start_monitor()

    def record_workflow_started(self, task_id: str, *, total_stages: int) -> None:
        self._lifecycle.record_workflow_started(task_id, total_stages=total_stages)
        self._lifecycle.flush_events()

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
        self._lifecycle.flush_events()

    def record_report_updated(self, task_id: str, report_id: str, report_status: str) -> None:
        self._lifecycle.record_report_updated(task_id, report_id, report_status)
        self._lifecycle.flush_events()

    def emit_event(
        self, task_id: str, event_type: str, payload: dict[str, Any] | None = None
    ) -> None:
        self._lifecycle.emit_event(task_id, event_type, payload)
        self._lifecycle.flush_events()

    def complete_execution(self, task_id: str, report_id: str) -> None:
        self._lifecycle.complete_execution(task_id, report_id)
        self._lifecycle.flush_events()

    def complete_cancelled_execution(self, task_id: str, report_id: str) -> None:
        self._lifecycle.complete_cancelled_execution(task_id, report_id)
        self._lifecycle.flush_events()

    def finish_cancelled_without_report(self, task_id: str) -> None:
        self._lifecycle.finish_cancelled_without_report(task_id)
        self._lifecycle.flush_events()

    def fail_execution(self, task_id: str, error: str) -> None:
        self._lifecycle.fail_execution(task_id, error)
        self._lifecycle.flush_events()

    def set_orchestrator(self, orchestrator: AnalysisOrchestratorProtocol) -> None:
        self._executor.set_orchestrator(orchestrator)

    def set_settings_service(self, settings_service: SettingsService) -> None:
        self._estimator.settings_service = settings_service
        self.queue.set_queue_timeout(
            float(settings_service.workflow_defaults().queue_timeout_seconds)
        )

    def update_queue_timeout(self, timeout_seconds: int | float) -> None:
        self.queue.set_queue_timeout(timeout_seconds)

    def create_task(self, payload: TaskCreateRequest) -> TaskCreateResponse:
        now = self._runtime.now()
        task_id = f"task_{uuid4().hex[:12]}"
        session_id = f"session_{uuid4().hex[:12]}"
        launched_task_id: str | None = None
        persist_barrier = 0

        error_to_raise: Exception | None = None
        response: TaskCreateResponse | None = None
        with self._lock:
            if self._runtime.shutting_down.is_set():
                raise TaskShuttingDownError("task service is shutting down")
            promoted_existing = self.queue.reconcile_locked(now)
            normalized_symbol = parse_symbol(payload.symbol)
            existing_active = next(
                (
                    task.model_copy(deep=True)
                    for task in self._runtime.tasks.values()
                    if task.symbol == normalized_symbol and is_task_in_flight(task)
                ),
                None,
            )
            if existing_active is not None:
                launched_task_id = promoted_existing
                if launched_task_id is not None:
                    persist_barrier = self._persistence.current_revision
                error_to_raise = TaskAlreadyActiveError(
                    TASK_ALREADY_ACTIVE, active_task=existing_active
                )
            elif self._runtime.running_task_id and self._runtime.queued_task_ids:
                log_service = self._runtime.log_service
                if log_service:
                    log_service.warning(
                        "gateway.tasks",
                        "Analysis queue full",
                        symbol=payload.symbol,
                    )
                launched_task_id = promoted_existing
                if launched_task_id is not None:
                    persist_barrier = self._persistence.current_revision
                error_to_raise = OverflowError(QUEUE_FULL)
            else:
                initial_status = (
                    TaskStatus.running
                    if self._runtime.running_task_id is None
                    else TaskStatus.queued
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
                self._runtime.tasks[task_id] = task
                self._runtime.sessions[task_id] = session
                self._runtime.task_requests[task_id] = payload
                self._runtime.cancel_events[task_id] = Event()

                if initial_status is TaskStatus.running:
                    self._runtime.running_task_id = task_id
                    launched_task_id = task_id
                else:
                    self._runtime.queued_task_ids.append(task_id)
                    launched_task_id = promoted_existing

                log_service = self._runtime.log_service
                if log_service:
                    log_service.info(
                        "gateway.tasks",
                        "Task created",
                        task_id=task_id,
                        symbol=payload.symbol,
                    )

                self._persistence.persist_task_locked(task_id)
                persist_barrier = self._persistence.current_revision

                response = TaskCreateResponse(
                    task_id=task_id,
                    output_language=task.output_language,
                    status=task.status,
                    workflow_snapshot=task.workflow_snapshot.model_copy(deep=True),
                )
        self._persistence.wait_for(persist_barrier)
        if launched_task_id is not None:
            self._executor.launch_execution(launched_task_id)
        if error_to_raise is not None:
            raise error_to_raise
        assert response is not None
        return response

    def get_task(self, task_id: str) -> Task:
        return self.queries.get_task(task_id)

    def get_task_request(self, task_id: str) -> TaskCreateRequest:
        with self._lock:
            return self._runtime.task_requests[task_id]

    def find_active_task_for_symbol(self, symbol: str) -> Task | None:
        normalized_symbol = parse_symbol(symbol)
        with self._lock:
            for task in self._runtime.tasks.values():
                if task.symbol == normalized_symbol and is_task_in_flight(task):
                    return task.model_copy(deep=True)
        return None

    def estimate_wait_seconds(self) -> int:
        """Estimated wait for a queued task, based on historical durations."""
        return self.queries.estimate_wait_seconds()

    def restore_unfinished_tasks(self) -> None:
        self._recovery.restore_unfinished_tasks()

    def cancel_task(self, task_id: str) -> Task:
        to_launch: list[str] = []
        persist_barrier = 0
        with self._lock:
            reconciled = self.queue.reconcile_locked()
            if reconciled is not None:
                to_launch.append(reconciled)
                persist_barrier = self._persistence.current_revision
            task = self._runtime.tasks[task_id]
            session = self._runtime.sessions[task_id]
            if task.status in TERMINAL_TASK_STATUSES:
                task_copy = task.model_copy(deep=True)
            else:
                now = self._runtime.now()
                task.cancel_requested_at = now

                if task_id == self._runtime.running_task_id:
                    task.status = TaskStatus.cancelled
                    task.updated_at = now
                    task.active_stage = "cancelling"
                    session.status = TaskStatus.cancelled
                    self._runtime.cancel_events[task_id].set()
                    self._lifecycle.queue_event(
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
                    self._runtime.queued_task_ids = deque(
                        item for item in self._runtime.queued_task_ids if item != task_id
                    )
                    self.queue.emit_workflow_cancelled(task_id, task, session)

                log_service = self._runtime.log_service
                if log_service:
                    log_service.info("gateway.tasks", "Task cancelled", task_id=task_id)
                if task_id != self._runtime.running_task_id:
                    promoted = self.queue.promote_next_locked(now)
                    if promoted is not None:
                        to_launch.append(promoted)
                self._persistence.persist_task_locked(task_id)
                persist_barrier = self._persistence.current_revision
                task_copy = task.model_copy(deep=True)
        self._lifecycle.flush_events()
        self._persistence.wait_for(persist_barrier)
        for pending_id in to_launch:
            self._executor.launch_execution(pending_id)
        return task_copy

    def get_symbol_status(self, symbol: str) -> str | None:
        return self.queries.symbol_status(symbol)

    def request_shutdown(self) -> None:
        """进入停机态：拒收新任务并设置停机标志，不标记用户取消以保留重启恢复语义。"""
        self._runtime.stop_event.set()
        self._runtime.shutting_down.set()

    def shutdown(self) -> None:
        self.request_shutdown()
        self.queue.stop_monitor(timeout=1.0)
        self._executor.shutdown(timeout=1.0)
        self._persistence.stop(timeout=5.0)
        self._runtime.event_bus.shutdown(timeout=5.0)
        self._runtime.event_bus.clear()

    def try_enqueue(self) -> tuple[EnqueueOutcome, str | None]:
        launched_task_id: str | None = None
        persist_barrier = 0
        with self._lock:
            launched_task_id = self.queue.reconcile_locked()
            if launched_task_id is not None:
                persist_barrier = self._persistence.current_revision
            if self._runtime.running_task_id is None:
                outcome: tuple[EnqueueOutcome, str | None] = (
                    "accepted",
                    None,
                )
            elif not self._runtime.queued_task_ids:
                outcome = ("queued", None)
            else:
                outcome = ("rejected", QUEUE_FULL)
        if launched_task_id is not None:
            self._persistence.wait_for(persist_barrier)
            self._executor.launch_execution(launched_task_id)
        return outcome

    def should_cancel(self, task_id: str) -> bool:
        event = self._runtime.cancel_events.get(task_id)
        return event.is_set() if event is not None else False

    def is_shutting_down(self) -> bool:
        return self._runtime.shutting_down.is_set()
