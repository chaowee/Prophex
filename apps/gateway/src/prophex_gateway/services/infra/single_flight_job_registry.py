"""内存态单飞后台作业注册表：单飞锁、活跃发现、终态留存与停机回收。

供 `ResearchService`、`SyncJobService` 与 `MarketDownloadService` 共享同一套线程安全的作业槽位机制：
- 全局单飞：存在非终态作业时拒绝并发新建，返回当前活跃快照供调用方接管；
- 活跃发现：`/active` 查询始终返回当前未终结槽位，终结后自动释放活跃指针但保留近期终态记录；
- 停机回收：`request_shutdown()` 拒收新任务并广播取消信号，`join()` 按共享截止时间等待回收。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from threading import Lock
from typing import Generic, Protocol, TypeVar

from prophex_gateway.services.infra.background_slot import (
    BackgroundTaskGroup,
    BackgroundTaskSlot,
)
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock


class RegistrySlot(Protocol):
    started_at: datetime
    worker: BackgroundTaskSlot


TSlot = TypeVar("TSlot", bound=RegistrySlot)
TSnapshot = TypeVar("TSnapshot")


class SingleFlightConflictError(RuntimeError, Generic[TSnapshot]):
    """注册表已有运行中作业，携带当前活跃快照供调用方翻译为 409 并接管。"""

    def __init__(self, active_snapshot: TSnapshot) -> None:
        self.active_snapshot = active_snapshot
        super().__init__("single-flight job already active")


class SingleFlightShuttingDownError(RuntimeError):
    """注册表已进入停机回收态，不再接收新的后台作业。"""


class SingleFlightJobRegistry(Generic[TSlot, TSnapshot]):
    """线程安全的单飞后台作业槽位管理器。"""

    def __init__(
        self,
        *,
        snapshot: Callable[[TSlot], TSnapshot],
        is_terminal: Callable[[TSlot], bool],
        max_retained: int = 40,
        prune_batch: int = 10,
        clock: Clock = SYSTEM_CLOCK,
    ) -> None:
        self._snapshot = snapshot
        self._is_terminal = is_terminal
        self._max_retained = max_retained
        self._prune_batch = prune_batch
        self._lock = Lock()
        self._slots: dict[str, TSlot] = {}
        self._active_id: str | None = None
        self._shutting_down = False
        self._task_group = BackgroundTaskGroup(clock=clock)

    @property
    def lock(self) -> Lock:
        return self._lock

    @property
    def shutting_down(self) -> bool:
        return self._shutting_down

    def reserve(self, slot_id: str, slot: TSlot) -> TSnapshot:
        """在单飞锁内登记新槽位；已有非终态作业时抛冲突，停机态抛拒收。"""
        with self._lock:
            if self._shutting_down:
                raise SingleFlightShuttingDownError("job registry is shutting down")
            if self._active_id is not None:
                existing = self._slots.get(self._active_id)
                if existing is not None and not self._is_terminal(existing):
                    raise SingleFlightConflictError(self._snapshot(existing))
                self._active_id = None

            self._prune_old_locked()
            self._slots[slot_id] = slot
            self._active_id = slot_id
            return self._snapshot(slot)

    def start_worker(
        self,
        slot_id: str,
        slot: TSlot,
        target: Callable[[], None],
        *,
        name: str | None = None,
        on_start_failed: Callable[[TSlot, Exception], None] | None = None,
    ) -> None:
        """在锁内校验停机与取消态后启动工作线程；启动失败时释放活跃槽位并回调失败落账。"""
        with self._lock:
            if self._shutting_down or slot.worker.cancelled:
                if self._active_id == slot_id:
                    self._active_id = None
                err = SingleFlightShuttingDownError("job registry is shutting down")
                if on_start_failed is not None:
                    on_start_failed(slot, err)
                raise err
            try:
                self._task_group.start(slot.worker, target, name=name)
            except Exception as exc:
                if self._active_id == slot_id:
                    self._active_id = None
                if on_start_failed is not None:
                    on_start_failed(slot, exc)
                raise

    def release_active_locked(self, slot_id: str) -> None:
        if self._active_id == slot_id:
            self._active_id = None

    def release_active(self, slot_id: str) -> None:
        with self._lock:
            self.release_active_locked(slot_id)

    def get(self, slot_id: str) -> TSnapshot:
        with self._lock:
            slot = self._slots.get(slot_id)
            if slot is None:
                raise KeyError(slot_id)
            return self._snapshot(slot)

    def get_slot_locked(self, slot_id: str) -> TSlot | None:
        return self._slots.get(slot_id)

    def active(self) -> TSnapshot | None:
        with self._lock:
            slot = self.active_slot_locked()
            return self._snapshot(slot) if slot is not None else None

    def active_slot_locked(self) -> TSlot | None:
        if self._active_id is None:
            return None
        slot = self._slots.get(self._active_id)
        if slot is None or self._is_terminal(slot):
            self._active_id = None
            return None
        return slot

    def snapshot_locked(self, slot: TSlot) -> TSnapshot:
        return self._snapshot(slot)

    def request_shutdown(self, *, on_cancel: Callable[[TSlot], None] | None = None) -> None:
        with self._lock:
            self._shutting_down = True
            for slot in self._slots.values():
                if not self._is_terminal(slot):
                    slot.worker.cancel()
                    if on_cancel is not None:
                        on_cancel(slot)
            self._active_id = None

    def join(self, *, timeout: float = 2.0) -> None:
        self._task_group.join(timeout=timeout)

    def _prune_old_locked(self) -> None:
        if len(self._slots) < self._max_retained:
            return
        terminal = [
            (slot_id, item) for slot_id, item in self._slots.items() if self._is_terminal(item)
        ]
        terminal.sort(key=lambda pair: pair[1].started_at)
        for slot_id, _ in terminal[: self._prune_batch]:
            self._slots.pop(slot_id, None)
