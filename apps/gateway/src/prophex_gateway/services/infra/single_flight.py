"""按 key 合并并发调用的单飞闸门。

同一 key 同一时刻只有一个属主（leader）执行取数，其余调用方（followers）等待同一次在途
结果。闸门只负责属主选举、等待、结果/异常/取消标记与释放；缓存读写、异常含义与等待超时
由调用方决定，避免把每个站点的策略塞进一个万能回调。

- `acquire(key, resolve=..., share_existing=...)` 在闸门锁内先跑 `resolve`（返回非 None 即
  直接给出结果、不建 flight），再按 key 选择 leader 或 follower。
- follower 用 `flight.wait(timeout=..., should_stop=...)` 等属主完成；返回 `COMPLETED` 后读
  `flight.result` / `flight.error` / `flight.cancelled`（或用 `raise_if_error()` 传播异常）。
- leader 在 `finally` 里调用 `gate.release(claim)`：移除登记并唤醒等待方。属主也可以把
  `share_existing=False` 当独立执行（不加入、不顶替已有 flight），强制刷新类调用用它。
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Generic, TypeVar, overload

T = TypeVar("T")


class WaitOutcome(str, Enum):
    """等待方等一次 flight 的结果。"""

    COMPLETED = "completed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


class SingleFlight(Generic[T]):
    """一次在途操作的共享结果槽：属主写结果/异常/取消标记，等待方等它完成。"""

    def __init__(self) -> None:
        self._done = threading.Event()
        self._result: T | None = None
        self._has_result = False
        self._error: BaseException | None = None
        self._cancelled = False

    @property
    def done(self) -> bool:
        return self._done.is_set()

    @property
    def has_result(self) -> bool:
        return self._has_result

    @property
    def result(self) -> T | None:
        return self._result

    @property
    def error(self) -> BaseException | None:
        return self._error

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def set_result(self, result: T) -> None:
        self._result = result
        self._has_result = True

    def set_error(self, error: BaseException) -> None:
        self._error = error

    def cancel(self) -> None:
        self._cancelled = True

    def raise_if_error(self) -> None:
        if self._error is not None:
            raise self._error

    def wait(
        self,
        timeout: float | None = None,
        *,
        should_stop: Callable[[], bool] | None = None,
        poll_interval: float = 0.1,
    ) -> WaitOutcome:
        """等属主完成。

        无 `should_stop` 时最多等 `timeout`（None = 无限）。有 `should_stop` 时先等满
        `timeout`；超时后问一次 `should_stop`，真则 `CANCELLED`，否则 `TIMED_OUT`（调用方
        可在自己的循环里重试，等待间隔即取消检查间隔）。`timeout=None` 且带 `should_stop`
        时按 `poll_interval` 轮询。
        """
        if timeout is None and should_stop is None:
            return WaitOutcome.COMPLETED if self._done.wait() else WaitOutcome.TIMED_OUT
        if should_stop is None:
            return WaitOutcome.COMPLETED if self._done.wait(timeout) else WaitOutcome.TIMED_OUT
        if timeout is None:
            while not self._done.wait(poll_interval):
                if should_stop():
                    return WaitOutcome.CANCELLED
            return WaitOutcome.COMPLETED
        if self._done.wait(timeout):
            return WaitOutcome.COMPLETED
        if should_stop():
            return WaitOutcome.CANCELLED
        return WaitOutcome.TIMED_OUT

    def _complete(self) -> None:
        self._done.set()


@dataclass(frozen=True)
class ResolvedValue(Generic[T]):
    """闸门锁内的预检已经答出结果，没有创建或加入 flight。"""

    value: T


@dataclass(frozen=True)
class FlightClaim(Generic[T]):
    """一次单飞占位：`leader` 负责执行并在 finally 里 `release`，其余等待同一 flight。"""

    key: str
    flight: SingleFlight[T]
    leader: bool


class SingleFlightGate(Generic[T]):
    """按 key 登记在途 flight 的单飞闸门。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._flights: dict[str, SingleFlight[T]] = {}

    @overload
    def acquire(
        self,
        key: str,
        *,
        share_existing: bool = True,
    ) -> FlightClaim[T]: ...

    @overload
    def acquire(
        self,
        key: str,
        *,
        resolve: Callable[[], T | None],
        share_existing: bool = True,
    ) -> FlightClaim[T] | ResolvedValue[T]: ...

    def acquire(
        self,
        key: str,
        *,
        resolve: Callable[[], T | None] | None = None,
        share_existing: bool = True,
    ) -> FlightClaim[T] | ResolvedValue[T]:
        """取得 key 的属主或等待资格。

        `resolve` 在闸门锁内调用：返回非 None 即视为已经可答，直接返回 `ResolvedValue`，
        不建 flight（缓存复查与"这次不需要刷新"的前置判断都靠它把判断与登记放进同一临界区）。
        `share_existing=False` 时若已有在途 flight，本次不加入也不顶替，拿一个独立 flight 当
        leader 执行（它不进字典，`release` 也不会动原有登记）；没有在途 flight 时仍正常登记。
        """
        with self._lock:
            if resolve is not None:
                resolved = resolve()
                if resolved is not None:
                    return ResolvedValue(resolved)
            existing = self._flights.get(key)
            if existing is not None:
                if share_existing:
                    return FlightClaim(key=key, flight=existing, leader=False)
                return FlightClaim(key=key, flight=SingleFlight(), leader=True)
            flight: SingleFlight[T] = SingleFlight()
            self._flights[key] = flight
            return FlightClaim(key=key, flight=flight, leader=True)

    def release(self, claim: FlightClaim[T]) -> None:
        """属主收工：若自己仍是该 key 的登记则移除，并唤醒等待方。"""
        with self._lock:
            if self._flights.get(claim.key) is claim.flight:
                del self._flights[claim.key]
        claim.flight._complete()

    def clear(self) -> None:
        """丢弃全部登记（停机清理）；已在飞的 flight 与等待方仍由属主释放。"""
        with self._lock:
            self._flights.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._flights)
