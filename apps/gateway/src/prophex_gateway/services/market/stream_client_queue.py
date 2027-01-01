"""行情推送客户端双模队列与关盘 K 线异步持久化工作队列。"""

from __future__ import annotations

import asyncio
import logging
import queue
import threading
from collections import deque
from collections.abc import Callable, Mapping

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock

logger = logging.getLogger(__name__)

StreamEvent = dict[str, object]
ClosedKlineJob = tuple[str, str, dict[str, object], Callable[[], None] | None]


def _is_replaceable_event(event: StreamEvent) -> bool:
    event_type = event.get("type")
    if event_type == "ticker":
        return True
    return event_type == "kline" and not bool(event.get("closed"))


def _point_ts(event: StreamEvent) -> object:
    point = event.get("point")
    return point.get("ts") if isinstance(point, Mapping) else None


class StreamClientQueue:
    """单客户端有界队列：同标的未消费 ticker/未关盘 tick 就地合并，溢出优先保留关盘与控制帧。"""

    def __init__(self, *, maxsize: int = 256, clock: Clock = SYSTEM_CLOCK) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be positive")
        self._maxsize = maxsize
        self._clock = clock
        self._items: deque[StreamEvent] = deque()
        self._cond = threading.Condition()
        self._closed = False
        self._async_waiter: tuple[asyncio.AbstractEventLoop, asyncio.Event] | None = None

    @property
    def closed(self) -> bool:
        with self._cond:
            return self._closed

    def close(self) -> None:
        """标记队列关闭并立即唤醒全部同步/异步等待者。"""
        with self._cond:
            self._closed = True
            self._cond.notify_all()
            waiter = self._async_waiter
        if waiter is not None:
            loop, signal = waiter
            try:
                loop.call_soon_threadsafe(signal.set)
            except RuntimeError:
                return

    def put_nowait(self, event: StreamEvent) -> None:
        with self._cond:
            if self._closed:
                return
            if not self._coalesce_locked(event):
                if len(self._items) >= self._maxsize:
                    self._evict_one_locked()
                self._items.append(event)
            self._cond.notify_all()
            waiter = self._async_waiter
        if waiter is not None:
            loop, signal = waiter
            try:
                loop.call_soon_threadsafe(signal.set)
            except RuntimeError:
                return

    def _coalesce_locked(self, event: StreamEvent) -> bool:
        event_type = event.get("type")
        if event_type == "ticker":
            symbol = event.get("symbol")
            if not symbol:
                return False
            for index, existing in enumerate(self._items):
                if existing.get("type") == "ticker" and existing.get("symbol") == symbol:
                    self._items[index] = event
                    return True
            return False
        if event_type == "kline" and not bool(event.get("closed")):
            key = (event.get("symbol"), event.get("timeframe"), _point_ts(event))
            if key[0] is None or key[1] is None or key[2] is None:
                return False
            for index, existing in enumerate(self._items):
                if (
                    existing.get("type") == "kline"
                    and not bool(existing.get("closed"))
                    and (existing.get("symbol"), existing.get("timeframe"), _point_ts(existing))
                    == key
                ):
                    self._items[index] = event
                    return True
        return False

    def _evict_one_locked(self) -> None:
        for index, existing in enumerate(self._items):
            if _is_replaceable_event(existing):
                del self._items[index]
                return
        if self._items:
            self._items.popleft()

    def clear(self) -> None:
        with self._cond:
            self._items.clear()

    def retain_matching(self, predicate: Callable[[StreamEvent], bool]) -> None:
        """仅保留满足条件的消息，避免同图改自选时冲掉尚未消费的关盘 K 线帧。"""
        with self._cond:
            self._items = deque(item for item in self._items if predicate(item))

    def get_nowait(self) -> StreamEvent:
        with self._cond:
            if not self._items:
                raise queue.Empty
            return self._items.popleft()

    def get(self, block: bool = True, timeout: float | None = None) -> StreamEvent:
        if not block:
            return self.get_nowait()
        deadline = None if timeout is None else self._clock.monotonic() + max(0.0, timeout)
        with self._cond:
            while not self._items:
                if self._closed:
                    raise queue.Empty
                if deadline is None:
                    self._cond.wait()
                else:
                    remaining = deadline - self._clock.monotonic()
                    if remaining <= 0:
                        raise queue.Empty
                    self._cond.wait(remaining)
            return self._items.popleft()

    async def wait_event(self, timeout: float = 1.0) -> StreamEvent | None:
        signal = asyncio.Event()
        loop = asyncio.get_running_loop()
        with self._cond:
            if self._items:
                return self._items.popleft()
            if self._closed:
                return None
            self._async_waiter = (loop, signal)
        try:
            await asyncio.wait_for(signal.wait(), timeout=timeout)
        except TimeoutError:
            return None
        finally:
            with self._cond:
                if self._async_waiter is not None and self._async_waiter[1] is signal:
                    self._async_waiter = None
        with self._cond:
            return self._items.popleft() if self._items else None


class KlinePersistenceQueue:
    """将 `closed=True` K 线的 SQLite 落库移出上游 WebSocket 接收线程。"""

    def __init__(
        self,
        writer: Callable[[str, str, Mapping[str, object]], None],
        *,
        maxsize: int = 512,
    ) -> None:
        self._writer = writer
        self._maxsize = max(1, maxsize)
        self._items: deque[ClosedKlineJob] = deque()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._stopping = False

    @property
    def is_running(self) -> bool:
        with self._lock:
            return not self._stopping and self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stopping = False
            self._thread = threading.Thread(
                target=self._run, name="prophex-stream-kline-writer", daemon=True
            )
            self._thread.start()

    def stop(self) -> None:
        with self._cond:
            self._stopping = True
            thread = self._thread
            self._cond.notify_all()
        if thread is None:
            return
        thread.join(timeout=5)
        with self._lock:
            if not thread.is_alive():
                self._thread = None

    def submit(
        self,
        symbol: str,
        timeframe: str,
        point: Mapping[str, object],
        *,
        after_write: Callable[[], None] | None = None,
    ) -> bool:
        """工作线程运行时异步排队并返回 True；未启动或队列已满返回 False 由调用方同步落库。"""
        with self._cond:
            alive = not self._stopping and self._thread is not None and self._thread.is_alive()
            if not alive or len(self._items) >= self._maxsize:
                return False
            self._items.append((symbol, timeframe, dict(point), after_write))
            self._cond.notify()
            return True

    def _run(self) -> None:
        while True:
            with self._cond:
                while not self._items and not self._stopping:
                    self._cond.wait()
                if not self._items and self._stopping:
                    return
                symbol, timeframe, point, after_write = self._items.popleft()
            try:
                self._writer(symbol, timeframe, point)
            except Exception as exc:
                logger.warning(
                    "Stream closed-kline persistence failed symbol=%s timeframe=%s: %s",
                    symbol,
                    timeframe,
                    exc,
                )
                continue
            if after_write is not None:
                try:
                    after_write()
                except Exception as exc:
                    logger.warning(
                        "Stream closed-kline post-write callback failed symbol=%s timeframe=%s: %s",
                        symbol,
                        timeframe,
                        exc,
                    )
