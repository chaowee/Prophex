"""共享并发原语：单飞闸门的等待/取消/结果/异常与后台任务槽的启动/取消/回收。"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from functools import partial

import pytest

from prophex_gateway.services.infra.background_slot import BackgroundTaskGroup, BackgroundTaskSlot
from prophex_gateway.services.infra.single_flight import (
    ResolvedValue,
    SingleFlightGate,
    WaitOutcome,
)


def test_single_flight_gate_shares_result_error_and_cancellation() -> None:
    gate = SingleFlightGate[int]()
    leader = gate.acquire("key")
    follower = gate.acquire("key")

    assert leader.leader is True
    assert follower.leader is False
    assert follower.flight is leader.flight
    assert len(gate) == 1

    assert follower.flight.wait(timeout=0.01) is WaitOutcome.TIMED_OUT
    assert follower.flight.wait(timeout=0.01, should_stop=lambda: True) is WaitOutcome.CANCELLED

    leader.flight.set_result(7)
    gate.release(leader)
    assert len(gate) == 0
    assert follower.flight.wait(timeout=1.0) is WaitOutcome.COMPLETED
    assert follower.flight.result == 7
    assert follower.flight.has_result is True
    assert follower.flight.cancelled is False
    follower.flight.raise_if_error()

    error = ValueError("boom")
    second_leader = gate.acquire("key")
    assert second_leader.leader is True
    second_follower = gate.acquire("key")
    second_leader.flight.set_error(error)
    gate.release(second_leader)
    assert second_follower.flight.wait(timeout=1.0) is WaitOutcome.COMPLETED
    assert second_follower.flight.error is error
    with pytest.raises(ValueError, match="boom"):
        second_follower.flight.raise_if_error()


def test_single_flight_gate_release_only_removes_its_own_flight() -> None:
    gate = SingleFlightGate[int]()
    leader = gate.acquire("key")
    # 强制刷新类调用不加入已有在途，也不顶替登记：独立 flight 释放后原 flight 仍在。
    bypass = gate.acquire("key", share_existing=False)
    assert bypass.leader is True
    assert bypass.flight is not leader.flight
    assert len(gate) == 1
    gate.release(bypass)
    assert len(gate) == 1
    still_follower = gate.acquire("key")
    assert still_follower.flight is leader.flight
    gate.release(leader)
    assert len(gate) == 0

    standalone = gate.acquire("missing", share_existing=False)
    assert standalone.leader is True
    assert len(gate) == 1
    gate.release(standalone)
    assert len(gate) == 0


def test_single_flight_gate_resolve_returns_before_creating_a_flight() -> None:
    gate = SingleFlightGate[bool]()
    resolved = gate.acquire("key", resolve=lambda: False)
    assert isinstance(resolved, ResolvedValue)
    assert resolved.value is False
    assert len(gate) == 0

    missed = gate.acquire("key", resolve=lambda: None)
    assert not isinstance(missed, ResolvedValue)
    assert missed.leader is True
    assert len(gate) == 1
    gate.release(missed)


def test_single_flight_gate_clear_does_not_wake_waiters_before_leader_release() -> None:
    gate = SingleFlightGate[int]()
    leader = gate.acquire("key")
    follower = gate.acquire("key")
    gate.clear()
    assert len(gate) == 0
    assert follower.flight.wait(timeout=0.01) is WaitOutcome.TIMED_OUT
    leader.flight.set_result(1)
    gate.release(leader)
    assert follower.flight.wait(timeout=1.0) is WaitOutcome.COMPLETED
    assert follower.flight.result == 1


def test_background_task_slot_starts_cancels_and_joins() -> None:
    slot = BackgroundTaskSlot()
    started = threading.Event()
    exited = threading.Event()

    def work() -> None:
        started.set()
        assert slot.cancel_event.wait(timeout=2.0)
        exited.set()

    thread = slot.start(work, name="test-background-worker")
    assert started.wait(timeout=2.0)
    assert thread is slot.thread
    assert thread is not None and thread.name == "test-background-worker"
    assert thread.daemon is True
    assert slot.cancelled is False
    slot.cancel()
    assert slot.cancelled is True
    slot.join(timeout=2.0)
    assert exited.wait(timeout=2.0)
    assert thread.is_alive() is False


def test_background_task_slot_rejects_a_second_running_worker() -> None:
    slot = BackgroundTaskSlot()
    started = threading.Event()
    release = threading.Event()

    def work() -> None:
        started.set()
        assert release.wait(timeout=2.0)

    first = slot.start(work, name="first")
    assert started.wait(timeout=2.0)
    with pytest.raises(RuntimeError, match="background_task_slot_already_running"):
        slot.start(lambda: None, name="second")
    release.set()
    slot.join(timeout=2.0)
    assert first.is_alive() is False


def test_background_task_slot_clears_thread_reference_when_start_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _BrokenThread:
        def __init__(self, *args: object, **kwargs: object) -> None:
            _ = (args, kwargs)

        def is_alive(self) -> bool:
            return False

        def start(self) -> None:
            raise RuntimeError("no thread")

    monkeypatch.setattr(threading, "Thread", _BrokenThread)
    slot = BackgroundTaskSlot()
    with pytest.raises(RuntimeError, match="no thread"):
        slot.start(lambda: None, name="broken")
    assert slot.thread is None


def test_background_task_group_cancels_tracks_and_joins_active_slots() -> None:
    group = BackgroundTaskGroup()
    slots = [BackgroundTaskSlot(), BackgroundTaskSlot()]
    started = [threading.Event(), threading.Event()]
    release = threading.Event()

    def work(index: int) -> None:
        started[index].set()
        assert release.wait(timeout=2.0)

    for index, slot in enumerate(slots):
        group.start(slot, partial(work, index), name=f"group-worker-{index}")

    assert all(event.wait(timeout=2.0) for event in started)
    began = time.monotonic()
    group.join(timeout=0.02)
    assert time.monotonic() - began < 1.0

    group.cancel_all()
    assert all(slot.cancelled for slot in slots)
    release.set()
    group.join(timeout=2.0)
    assert all(slot.thread is not None and not slot.thread.is_alive() for slot in slots)

    class _StartFailingSlot(BackgroundTaskSlot):
        def start(self, target: Callable[[], None], *, name: str | None = None) -> threading.Thread:
            _ = (target, name)
            raise RuntimeError("start failed")

    failed_slot = _StartFailingSlot()
    with pytest.raises(RuntimeError, match="start failed"):
        group.start(failed_slot, lambda: None, name="failure")
    group.cancel_all()
    assert failed_slot.cancelled is False
