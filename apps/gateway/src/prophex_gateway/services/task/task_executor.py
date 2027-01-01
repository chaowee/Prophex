"""任务执行线程：启动编排器、兜底收口异常退出并衔接下一任务。"""

from __future__ import annotations

import traceback
from threading import Thread, current_thread

from prophex_gateway.contracts.generated import TaskStatus
from prophex_gateway.localization import current_output_language, output_language_context
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock
from prophex_gateway.services.infra.protocols import (
    AnalysisOrchestratorProtocol,
    TaskServiceProtocol,
)
from prophex_gateway.services.task.task_lifecycle import TaskLifecycle
from prophex_gateway.services.task.task_persistence import TaskPersistenceCoordinator
from prophex_gateway.services.task.task_queue import TaskQueueManager
from prophex_gateway.services.task.task_runtime import TaskRuntimeState
from prophex_gateway.services.task.task_state import TERMINAL_TASK_STATUSES


class TaskExecutor:
    """在独立线程中运行编排器，并在退出时释放运行槽与提升下一排队任务。"""

    def __init__(
        self,
        *,
        runtime: TaskRuntimeState,
        lifecycle: TaskLifecycle,
        persistence: TaskPersistenceCoordinator,
        task_service: TaskServiceProtocol,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._runtime = runtime
        self._lifecycle = lifecycle
        self._persistence = persistence
        self._task_service = task_service
        self._clock = clock
        self._orchestrator: AnalysisOrchestratorProtocol | None = None
        self._queue: TaskQueueManager | None = None

    def set_orchestrator(self, orchestrator: AnalysisOrchestratorProtocol) -> None:
        self._orchestrator = orchestrator

    def bind_queue(self, queue: TaskQueueManager) -> None:
        self._queue = queue

    def launch_execution(self, task_id: str) -> None:
        if self._orchestrator is None or self._runtime.shutting_down.is_set():
            return
        with self._runtime.lock:
            if self._runtime.shutting_down.is_set():
                return
            existing = self._runtime.worker_threads.get(task_id)
            if existing is not None and existing.is_alive():
                return
            thread = Thread(target=self.run_execution, args=(task_id,), daemon=True)
            self._runtime.worker_threads[task_id] = thread
        thread.start()

    def shutdown(self, timeout: float = 1.0) -> None:
        current_ident = current_thread().ident
        deadline = self._clock.monotonic() + max(0.0, timeout)
        with self._runtime.lock:
            worker_threads = list(self._runtime.worker_threads.values())
        for thread in worker_threads:
            if thread.ident == current_ident:
                continue
            if thread.is_alive():
                remaining = max(0.0, deadline - self._clock.monotonic())
                thread.join(timeout=remaining)

    def _task_language(self, task_id: str) -> str:
        try:
            return self._task_service.get_task_request(task_id).output_language
        except KeyError:
            return current_output_language()

    def run_execution(self, task_id: str) -> None:
        with output_language_context(self._task_language(task_id)):
            self._run_execution_inner(task_id)

    def _run_execution_inner(self, task_id: str) -> None:
        try:
            if self._orchestrator is None:
                raise RuntimeError("Analysis orchestrator is unavailable")
            self._orchestrator.execute(self._task_service, task_id)
        except Exception as exc:
            log_service = self._runtime.log_service
            if log_service:
                log_service.error(
                    "task_service",
                    f"task execution failed: {type(exc).__name__}: {exc}\n{traceback.format_exc()}",
                    task_id=task_id,
                )
            # `task.error` 是 API 可见的数据字段：语言中立写成，异常文本原样保留。
            self._lifecycle.fail_execution(
                task_id, f"task execution failed: {type(exc).__name__}: {exc}"
            )
            self._lifecycle.flush_events()
        finally:
            shutting_down = self._runtime.shutting_down.is_set()
            launched_task_id: str | None = None
            with self._runtime.lock:
                if self._runtime.running_task_id == task_id:
                    task = self._runtime.tasks.get(task_id)
                    if not shutting_down and task is not None:
                        if task.status not in TERMINAL_TASK_STATUSES:
                            self._lifecycle.fail_execution(
                                task_id,
                                "task execution exited without reaching a terminal state",
                            )
                        elif task.status is TaskStatus.cancelled and task.finished_at is None:
                            self._lifecycle.finish_cancelled_without_report(task_id)
                    self._runtime.running_task_id = None
                if not shutting_down and self._queue is not None:
                    launched_task_id = self._queue.reconcile_locked()
                persist_barrier = self._persistence.current_revision
            self._lifecycle.flush_events()
            self._persistence.wait_for(persist_barrier)
            if launched_task_id is not None:
                self.launch_execution(launched_task_id)
