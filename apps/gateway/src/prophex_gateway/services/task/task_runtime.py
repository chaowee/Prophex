"""任务服务共享的内存运行态：任务/会话映射、队列、取消事件、线程与生命周期事件队列。"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from threading import Event, Lock, RLock, Thread
from typing import Any, Callable

from prophex_gateway.models.tasks import Session, Task, TaskCreateRequest
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.log_service import LogService

RUNTIME_TASK_HISTORY_LIMIT = 20


def _unbound_persist(_task_id: str) -> None:
    raise RuntimeError("task runtime persistence callback is not bound")


@dataclass
class TaskRuntimeState:
    """Mutable task state shared by lifecycle, persistence, queue and executor collaborators."""

    event_bus: EventBus
    log_service: LogService | None
    now: Callable[[], datetime] = field(default=SYSTEM_CLOCK.now)
    persist_task: Callable[[str], None] = field(default=_unbound_persist)
    lock: RLock = field(default_factory=RLock)
    tasks: dict[str, Task] = field(default_factory=dict)
    sessions: dict[str, Session] = field(default_factory=dict)
    task_requests: dict[str, TaskCreateRequest] = field(default_factory=dict)
    queued_task_ids: deque[str] = field(default_factory=deque)
    cancel_events: dict[str, Event] = field(default_factory=dict)
    worker_threads: dict[str, Thread] = field(default_factory=dict)
    stop_event: Event = field(default_factory=Event)
    shutting_down: Event = field(default_factory=Event)
    recent_durations: deque[float] = field(
        default_factory=lambda: deque(maxlen=RUNTIME_TASK_HISTORY_LIMIT)
    )
    running_task_id: str | None = None
    pending_events: list[tuple[str, str, str, dict[str, Any]]] = field(default_factory=list)
    event_flush_lock: Lock = field(default_factory=Lock)
    on_terminal_duration: Callable[[float], None] | None = None
