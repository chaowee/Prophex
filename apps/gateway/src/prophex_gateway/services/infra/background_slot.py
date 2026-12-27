"""可取消后台任务槽：取消旗标 + 工作线程 + 等待。

站点的任务记录仍保留自己的状态机、结果与日志；槽只收拢三件重复的线程机制：
- `start(target, name=...)` 启动一枚 daemon 工作线程，启动失败清掉引用并原样抛错；
- `cancel()` 幂等置取消旗标，worker 用 `cancelled` 或 `cancel_event.is_set` 轮询；
- `join(timeout)` 等线程退出（跳过自己），`BackgroundTaskGroup` 另负责跟踪在跑槽与共享
  超时的批量等待。
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock


class BackgroundTaskSlot:
    """单个后台任务的取消旗标与工作线程。"""

    def __init__(self) -> None:
        self._cancel_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def cancel_event(self) -> threading.Event:
        return self._cancel_event

    @property
    def cancelled(self) -> bool:
        return self._cancel_event.is_set()

    @property
    def thread(self) -> threading.Thread | None:
        return self._thread

    def cancel(self) -> None:
        self._cancel_event.set()

    def start(self, target: Callable[[], None], *, name: str | None = None) -> threading.Thread:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise RuntimeError("background_task_slot_already_running")
            thread = threading.Thread(target=target, name=name, daemon=True)
            self._thread = thread
            try:
                thread.start()
            except BaseException:
                if self._thread is thread:
                    self._thread = None
                raise
            return thread

    def join(self, timeout: float | None = None) -> None:
        thread = self._thread
        if thread is None or thread is threading.current_thread():
            return
        thread.join(timeout=timeout)


class BackgroundTaskGroup:
    """跟踪尚未退出的后台槽，供服务统一取消与按共享截止时间回收。"""

    def __init__(self, *, clock: Clock = SYSTEM_CLOCK) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._slots: set[BackgroundTaskSlot] = set()

    def start(
        self,
        slot: BackgroundTaskSlot,
        target: Callable[[], None],
        *,
        name: str | None = None,
    ) -> threading.Thread:
        with self._lock:
            self._slots.add(slot)

        def run() -> None:
            try:
                target()
            finally:
                with self._lock:
                    self._slots.discard(slot)

        try:
            return slot.start(run, name=name)
        except BaseException:
            with self._lock:
                self._slots.discard(slot)
            raise

    def cancel_all(self) -> None:
        with self._lock:
            slots = list(self._slots)
        for slot in slots:
            slot.cancel()

    def join(self, *, timeout: float = 2.0) -> None:
        with self._lock:
            slots = list(self._slots)
        deadline = self._clock.monotonic() + max(0.0, timeout)
        for slot in slots:
            slot.join(timeout=max(0.0, deadline - self._clock.monotonic()))
