"""受控周期后台守护线程原语：带锁幂等启停、self-join 防护与超时保引用纪律。

供行情快照刷新、自选衍生品预热、模型就绪节拍与任务队列巡检共用。
"""

from __future__ import annotations

import threading
from collections.abc import Callable


class PeriodicWorker:
    """管理单条命名后台守护线程的受控启停生命周期。"""

    def __init__(
        self,
        *,
        name: str,
        target: Callable[[], None],
        stop_event: threading.Event | None = None,
    ) -> None:
        self._name = name
        self._target = target
        self._stop_event = stop_event or threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    @property
    def stop_event(self) -> threading.Event:
        return self._stop_event

    @property
    def thread(self) -> threading.Thread | None:
        with self._lock:
            return self._thread

    def start(self) -> None:
        """幂等启动后台线程；若旧线程仍存活则不重复拉起。"""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            thread = threading.Thread(target=self._target, name=self._name, daemon=True)
            self._thread = thread
            thread.start()

    def stop(self, *, timeout: float = 2.0) -> None:
        """发出停止信号并在非自线程上限时等待；超时仍存活时不清空引用，防止双线并行。"""
        self._stop_event.set()
        with self._lock:
            thread = self._thread
        if thread is None:
            return
        if thread.ident != threading.current_thread().ident and thread.is_alive():
            thread.join(timeout=timeout)
        with self._lock:
            if self._thread is thread and not thread.is_alive():
                self._thread = None
