"""任务只读查询：实时阶段进度、排队位置、等待估算与会话查询。"""

from __future__ import annotations

from collections.abc import Callable

from prophex_gateway.contracts.generated import TaskStatus
from prophex_gateway.models.symbols import normalize_symbol_code, parse_symbol
from prophex_gateway.models.tasks import Session, Task
from prophex_gateway.services.task.task_estimator import TaskWaitEstimator
from prophex_gateway.services.task.task_persistence import TaskPersistenceCoordinator
from prophex_gateway.services.task.task_queue import TaskQueueManager
from prophex_gateway.services.task.task_runtime import TaskRuntimeState
from prophex_gateway.services.task.task_state import is_task_in_flight


class TaskQueries:
    """在不持存储 I/O 的前提下读取任务快照，并在需要时启动被提升的任务。"""

    def __init__(
        self,
        *,
        runtime: TaskRuntimeState,
        estimator: TaskWaitEstimator,
        queue: TaskQueueManager,
        persistence: TaskPersistenceCoordinator,
        launch_execution: Callable[[str], None],
    ) -> None:
        self._runtime = runtime
        self._estimator = estimator
        self._queue = queue
        self._persistence = persistence
        self._launch_execution = launch_execution

    def get_task(self, task_id: str) -> Task:
        launched_task_id: str | None = None
        persist_barrier = 0
        with self._runtime.lock:
            launched_task_id = self._queue.reconcile_locked()
            if launched_task_id is not None:
                persist_barrier = self._persistence.current_revision
            task = self._with_live_stage_progress(self._runtime.tasks[task_id])
            queue_position: int | None = 0 if task_id == self._runtime.running_task_id else None
            if task.status is TaskStatus.queued:
                queue_position = list(self._runtime.queued_task_ids).index(task_id) + 1
            wait = None
            if queue_position is not None and queue_position > 0:
                wait = self._estimator.estimate_locked() * queue_position
            result = task.model_copy(
                update={
                    "queue_position": queue_position,
                    "queue_capacity": 1,
                    "estimated_wait_seconds": wait,
                },
                deep=True,
            )
        if launched_task_id is not None:
            self._persistence.wait_for(persist_barrier)
            self._launch_execution(launched_task_id)
        return result

    def get_session(self, task_id: str) -> Session:
        launched_task_id: str | None = None
        persist_barrier = 0
        with self._runtime.lock:
            launched_task_id = self._queue.reconcile_locked()
            if launched_task_id is not None:
                persist_barrier = self._persistence.current_revision
            session_copy = self._runtime.sessions[task_id].model_copy(deep=True)
        if launched_task_id is not None:
            self._persistence.wait_for(persist_barrier)
            self._launch_execution(launched_task_id)
        return session_copy

    def estimate_wait_seconds(self) -> int:
        """Estimated wait for a queued task, based on historical durations."""
        with self._runtime.lock:
            return self._estimator.estimate_locked()

    def symbol_status(self, symbol: str) -> str | None:
        normalized_symbol = parse_symbol(symbol)
        launched_task_id: str | None = None
        persist_barrier = 0
        with self._runtime.lock:
            launched_task_id = self._queue.reconcile_locked()
            if launched_task_id is not None:
                persist_barrier = self._persistence.current_revision
            tasks = [
                task
                for task in self._runtime.tasks.values()
                if normalize_symbol_code(task.symbol) == normalized_symbol
            ]
        if launched_task_id is not None:
            self._persistence.wait_for(persist_barrier)
            self._launch_execution(launched_task_id)
        if any(is_task_in_flight(task) for task in tasks):
            return "running"
        if any(task.status is TaskStatus.completed for task in tasks):
            return "ready"
        return None

    def _with_live_stage_progress(self, task: Task) -> Task:
        if task.status is not TaskStatus.running:
            return task
        progress = task.stage_progress.model_copy(deep=True)
        if progress.current_started_at is not None:
            now = self._runtime.now()
            progress.current_elapsed_ms = max(
                int((now - progress.current_started_at).total_seconds() * 1000),
                0,
            )
        return task.model_copy(update={"stage_progress": progress})
