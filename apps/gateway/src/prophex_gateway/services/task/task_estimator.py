"""排队任务耗时估算：内存历史中位数与设置里的全局超时回退。"""

from __future__ import annotations

from statistics import median

from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.task.task_runtime import RUNTIME_TASK_HISTORY_LIMIT, TaskRuntimeState

_FALLBACK_TIMEOUT_SECONDS = 600


class TaskWaitEstimator:
    """按内存历史耗时与全局超时估算排队等待；读写均在调用方持锁时发生。"""

    def __init__(
        self,
        runtime: TaskRuntimeState,
        *,
        fallback_timeout_seconds: int = _FALLBACK_TIMEOUT_SECONDS,
    ) -> None:
        self._runtime = runtime
        self._fallback_timeout_seconds = fallback_timeout_seconds
        self.settings_service: SettingsService | None = None

    def estimate_locked(self) -> int:
        if self._runtime.recent_durations:
            return max(1, int(median(self._runtime.recent_durations)))
        if self.settings_service is not None:
            return int(self.settings_service.workflow_defaults().analysis_global_timeout_seconds)
        return self._fallback_timeout_seconds

    def record_terminal_duration(self, duration_seconds: float) -> None:
        self._runtime.recent_durations.append(max(duration_seconds, 0.0))

    def seed_durations(self, seeded: list[float]) -> None:
        with self._runtime.lock:
            self._runtime.recent_durations.clear()
            self._runtime.recent_durations.extend(seeded[-RUNTIME_TASK_HISTORY_LIMIT:])
