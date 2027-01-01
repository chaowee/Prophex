"""Chat 的进程内 turn 登记与 SSE 广播。

从 `agent_loop.py` 拆出：这两件事与模型循环无关，却都需要线程锁与队列；
放在一起能让 `ChatAgentLoop` 只保留 turn 生命周期。订阅队列有界——挂起不读的
标签页不能无限吃内存；溢出时移除订阅者并投递 `ChatStreamOverflow`，SSE 生成器
发一条可恢复错误后关闭，客户端用 `after_seq` 从事件日志重放。
"""

from __future__ import annotations

import asyncio
import contextlib
import queue
import threading
from collections import deque
from dataclasses import dataclass, field

from prophex_gateway.models.chat import ChatSseEvent
from prophex_gateway.services.chat.live_stream import ChatLiveAttempt
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock


class ChatTurnActiveError(RuntimeError):
    """同一会话已有进行中的 turn（HTTP 409 `turn_active` 的来源）。"""


class ChatShuttingDownError(RuntimeError):
    """网关已进入停机回收态，不再接收新的对话回合或 SSE 订阅。"""


@dataclass
class RunningTurn:
    turn_id: str
    workspace_symbol: str | None = None
    workspace_timeframe: str | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    #: 本 turn 的活跃正文；重连基线从这里取，turn 结束随登记表一起丢。
    live: ChatLiveAttempt = field(init=False)

    def __post_init__(self) -> None:
        self.live = ChatLiveAttempt(turn_id=self.turn_id)


class ChatTurnRegistry:
    """进程内 active turn 表：同一会话同一时刻至多一个（设计 §4.2）。

    进程重启即空表——崩溃留下的 open turn 由 `store.close_interrupted_turns` 收口，
    两件事合起来才是"最多一个 active turn"的完整语义。"""

    def __init__(self, *, clock: Clock = SYSTEM_CLOCK) -> None:
        self._lock = threading.Lock()
        self._clock = clock
        self._turns: dict[str, RunningTurn] = {}
        self._shutting_down = False

    def register(self, session_id: str, turn: RunningTurn) -> None:
        with self._lock:
            if self._shutting_down:
                raise ChatShuttingDownError("chat turn registry is shutting down")
            if session_id in self._turns:
                raise ChatTurnActiveError(self._turns[session_id].turn_id)
            self._turns[session_id] = turn

    def unregister(self, session_id: str, turn_id: str) -> None:
        with self._lock:
            running = self._turns.get(session_id)
            if running is not None and running.turn_id == turn_id:
                del self._turns[session_id]

    def get(self, session_id: str) -> RunningTurn | None:
        with self._lock:
            return self._turns.get(session_id)

    def is_active(self, session_id: str) -> bool:
        return self.get(session_id) is not None

    def cancel(self, session_id: str) -> bool:
        """置停止旗标；没有进行中的 turn 返回 False。轮询点见 `_run_turn`。"""
        running = self.get(session_id)
        if running is None:
            return False
        running.cancel_event.set()
        return True

    def request_shutdown(self) -> list[threading.Thread]:
        """进入停机态：拒绝新 turn 并向全部活跃 turn 广播取消信号。"""
        with self._lock:
            self._shutting_down = True
            turns = list(self._turns.values())
        threads: list[threading.Thread] = []
        for running in turns:
            running.cancel_event.set()
            if running.thread is not None:
                threads.append(running.thread)
        return threads

    def cancel_all(self) -> list[threading.Thread]:
        """置全部进行中 turn 的停止旗标并返回其工作线程快照，供网关停机统一回收。"""
        return self.request_shutdown()

    def join_all(self, timeout: float = 2.0) -> None:
        current = threading.current_thread().ident
        deadline = self._clock.monotonic() + max(0.0, timeout)
        for thread in self.cancel_all():
            if thread.ident != current and thread.is_alive():
                remaining = max(0.0, deadline - self._clock.monotonic())
                thread.join(timeout=remaining)


@dataclass(frozen=True)
class ChatSseItem:
    """一条广播：落库事件带 `seq`（续传去重），delta 不带。"""

    seq: int | None
    event: ChatSseEvent


class ChatStreamOverflow:
    """订阅队列溢出：连接已被移出广播表，流应发一条可恢复错误后关闭。

    客户端用最后见到的 seq 重连（`after_seq`）重放漏掉的落库事件；这里丢的是
    **队列中的副本**，不是事件日志。"""


ChatSubscriberItem = ChatSseItem | None | ChatStreamOverflow


class ChatSubscriberQueue:
    """基于 `Condition + deque` 的有界线程安全订阅队列，支持原生 `asyncio` 唤醒。"""

    def __init__(self, maxsize: int = 0, *, clock: Clock = SYSTEM_CLOCK) -> None:
        self.maxsize = max(0, maxsize)
        self._clock = clock
        self._items: deque[ChatSubscriberItem] = deque()
        self._cond = threading.Condition()
        self._async_waiter: tuple[asyncio.AbstractEventLoop, asyncio.Event] | None = None

    def qsize(self) -> int:
        with self._cond:
            return len(self._items)

    def empty(self) -> bool:
        with self._cond:
            return not self._items

    def put_nowait(self, item: ChatSubscriberItem) -> None:
        self.put(item, block=False)

    def put(
        self,
        item: ChatSubscriberItem,
        block: bool = True,
        timeout: float | None = None,
    ) -> None:
        deadline = (
            None if (not block or timeout is None) else self._clock.monotonic() + max(0.0, timeout)
        )
        with self._cond:
            while self.maxsize > 0 and len(self._items) >= self.maxsize:
                if not block:
                    raise queue.Full
                if deadline is None:
                    self._cond.wait()
                else:
                    remaining = deadline - self._clock.monotonic()
                    if remaining <= 0:
                        raise queue.Full
                    self._cond.wait(timeout=remaining)
            self._items.append(item)
            self._cond.notify_all()
            waiter = self._async_waiter
        if waiter is not None:
            loop, signal = waiter
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(signal.set)

    def get_nowait(self) -> ChatSubscriberItem:
        with self._cond:
            if not self._items:
                raise queue.Empty
            item = self._items.popleft()
            self._cond.notify_all()
            return item

    def get(self, block: bool = True, timeout: float | None = None) -> ChatSubscriberItem:
        if not block:
            return self.get_nowait()
        deadline = None if timeout is None else self._clock.monotonic() + max(0.0, timeout)
        with self._cond:
            while not self._items:
                if deadline is None:
                    self._cond.wait()
                else:
                    remaining = deadline - self._clock.monotonic()
                    if remaining <= 0:
                        raise queue.Empty
                    self._cond.wait(timeout=remaining)
            item = self._items.popleft()
            self._cond.notify_all()
            return item

    async def async_get(self, timeout: float) -> ChatSubscriberItem:
        deadline = self._clock.monotonic() + max(0.0, timeout)
        while True:
            signal = asyncio.Event()
            loop = asyncio.get_running_loop()
            with self._cond:
                if self._items:
                    item = self._items.popleft()
                    self._cond.notify_all()
                    return item
                remaining = deadline - self._clock.monotonic()
                if remaining <= 0:
                    raise queue.Empty
                self._async_waiter = (loop, signal)
            try:
                await asyncio.wait_for(signal.wait(), timeout=remaining)
            except TimeoutError as exc:
                raise queue.Empty from exc
            finally:
                with self._cond:
                    if self._async_waiter is not None and self._async_waiter[1] is signal:
                        self._async_waiter = None


class ChatEventBroker:
    """内存广播：turn 线程 publish，每个 SSE 连接一个有界订阅队列。

    队列有界：挂起不读的标签页不能无限吃内存。溢出时移除订阅者、丢弃最旧的一条
    队列副本、投递 `ChatStreamOverflow`，SSE 生成器发 `stream_overflow` 后关闭；
    客户端按 `after_seq` 重连，落库事件从日志重放。**不阻塞 turn 线程**——慢消费者
    不能拖住模型生成。"""

    def __init__(self, *, max_queue_size: int = 1024, clock: Clock = SYSTEM_CLOCK) -> None:
        if max_queue_size < 1:
            raise ValueError("max_queue_size must be positive")
        self._max_queue_size = max_queue_size
        self._clock = clock
        self._lock = threading.Lock()
        self._subscribers: dict[str, list[ChatSubscriberQueue]] = {}
        self._closed = False

    def publish(self, session_id: str, item: ChatSseItem) -> None:
        with self._lock:
            if self._closed:
                return
            subscribers = list(self._subscribers.get(session_id, ()))
        for subscriber in subscribers:
            try:
                subscriber.put_nowait(item)
            except queue.Full:
                self._drop_overflowed(session_id, subscriber)

    def subscribe(self, session_id: str) -> ChatSubscriberQueue:
        subscriber = ChatSubscriberQueue(maxsize=self._max_queue_size, clock=self._clock)
        with self._lock:
            if self._closed:
                raise ChatShuttingDownError("chat event broker is closed")
            self._subscribers.setdefault(session_id, []).append(subscriber)
        return subscriber

    def unsubscribe(self, session_id: str, subscriber: ChatSubscriberQueue) -> None:
        with self._lock:
            self._remove_locked(session_id, subscriber)
        # 唤醒可能还阻塞在 get 上的读取者；收到 None 应结束本轮等待。
        self._put_wakeup(subscriber)

    def close_all(self) -> None:
        """停机时关闭广播器、清空全部会话订阅者并逐个投递 None 唤醒哨兵，释放所有活跃 SSE 流。"""
        with self._lock:
            self._closed = True
            all_queues = [q for queues in self._subscribers.values() for q in queues]
            self._subscribers.clear()
        for subscriber in all_queues:
            self._put_wakeup(subscriber)

    def _drop_overflowed(self, session_id: str, subscriber: ChatSubscriberQueue) -> None:
        with self._lock:
            self._remove_locked(session_id, subscriber)
        # 队列满时腾一格放溢出哨兵；丢的是队列里的旧副本，重连会从日志补回。
        with contextlib.suppress(queue.Empty):
            subscriber.get_nowait()
        with contextlib.suppress(queue.Full):
            subscriber.put_nowait(ChatStreamOverflow())

    def _remove_locked(self, session_id: str, subscriber: ChatSubscriberQueue) -> None:
        listeners = self._subscribers.get(session_id, [])
        if subscriber in listeners:
            listeners.remove(subscriber)
        if not listeners:
            self._subscribers.pop(session_id, None)

    @staticmethod
    def _put_wakeup(subscriber: ChatSubscriberQueue) -> None:
        try:
            subscriber.put_nowait(None)
        except queue.Full:
            with contextlib.suppress(queue.Empty):
                subscriber.get_nowait()
            with contextlib.suppress(queue.Full):
                subscriber.put_nowait(None)
