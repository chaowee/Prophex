"""协作可取消的后台并发等待原语：切片轮询取消旗标并统一清理线程池。"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import FIRST_COMPLETED, Future, wait
from typing import TypeVar

from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock

T = TypeVar("T")

_DEFAULT_POLL_INTERVAL_SECONDS = 0.2


class CancellableWaitCancelled(RuntimeError):
    """等待后台并发任务或休眠期间收到协作取消信号。"""


def _is_cancelled(cancel_check: Callable[[], bool] | None) -> bool:
    return cancel_check is not None and cancel_check()


def wait_future_cancellable(
    future: Future[T],
    *,
    cancel_check: Callable[[], bool] | None = None,
    deadline: float | None = None,
    poll_interval: float = _DEFAULT_POLL_INTERVAL_SECONDS,
    clock: Clock = SYSTEM_CLOCK,
) -> T:
    """按时间片等待单个 Future，取消信号就绪时立刻取消并返回。"""
    step = max(0.01, poll_interval)
    while True:
        if future.done():
            return future.result()
        if _is_cancelled(cancel_check):
            future.cancel()
            raise CancellableWaitCancelled("cancelled")
        timeout = step
        if deadline is not None:
            remaining = deadline - clock.monotonic()
            if remaining <= 0:
                future.cancel()
                raise TimeoutError("future timed out")
            timeout = min(timeout, remaining)
        try:
            return future.result(timeout=timeout)
        except TimeoutError:
            if deadline is not None and clock.monotonic() >= deadline:
                future.cancel()
                raise


def iter_completed_cancellable(
    futures: Iterable[Future[T]],
    *,
    cancel_check: Callable[[], bool] | None = None,
    deadline: float | None = None,
    poll_interval: float = _DEFAULT_POLL_INTERVAL_SECONDS,
    clock: Clock = SYSTEM_CLOCK,
) -> Iterator[Future[T]]:
    """按完成顺序迭代多个 Future，切片轮询取消旗标与总截止时间。"""
    pending: set[Future[T]] = set(futures)
    step = max(0.01, poll_interval)
    while pending:
        if _is_cancelled(cancel_check):
            for fut in pending:
                fut.cancel()
            raise CancellableWaitCancelled("cancelled")
        timeout = step
        if deadline is not None:
            remaining = deadline - clock.monotonic()
            if remaining <= 0:
                for fut in pending:
                    fut.cancel()
                raise TimeoutError("futures timed out")
            timeout = min(timeout, remaining)
        done, pending = wait(pending, timeout=timeout, return_when=FIRST_COMPLETED)
        for fut in done:
            if _is_cancelled(cancel_check):
                for rest in pending:
                    rest.cancel()
                raise CancellableWaitCancelled("cancelled")
            yield fut


def sleep_cancellable(
    seconds: float,
    *,
    cancel_check: Callable[[], bool] | None = None,
    poll_interval: float = 0.1,
    sleep_fn: Callable[[float], None] | None = None,
    clock: Clock = SYSTEM_CLOCK,
) -> bool:
    """可协作取消的等待：取消返回 True，正常等满返回 False。"""
    if seconds <= 0:
        return _is_cancelled(cancel_check)
    if _is_cancelled(cancel_check):
        return True
    if sleep_fn is not None:
        # 注入自定义 sleep_fn（如单元测试假时钟）时直接切片调用，避免卡住无真时钟推进。
        remaining = seconds
        step = max(0.01, poll_interval)
        while remaining > 0:
            if _is_cancelled(cancel_check):
                return True
            chunk = min(step, remaining)
            sleep_fn(chunk)
            remaining -= chunk
        return _is_cancelled(cancel_check)
    deadline = clock.monotonic() + seconds
    step = max(0.01, poll_interval)
    while True:
        if _is_cancelled(cancel_check):
            return True
        remaining = deadline - clock.monotonic()
        if remaining <= 0:
            return False
        clock.sleep(min(step, remaining))
