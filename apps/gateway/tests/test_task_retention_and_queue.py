"""任务保留期与队列：超时取消、过期清理、FIFO 提升与完成节流读数。

从 `test_task_lifecycle_state.py` 拆出：这些用例围绕"任务在队列/保留期里的生命周期"，
与状态机转换、崩溃恢复分开住，两个文件各自留在行数预算内。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

from prophex_gateway.models.tasks import TaskCreateRequest, TaskStatus, WorkflowConfig
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.task.task_service import TaskService


class FakeClock:
    """Deterministic clock that replaces time.sleep in lifecycle tests."""

    def __init__(self) -> None:
        self._now = datetime.now(timezone.utc)

    def __call__(self) -> datetime:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += timedelta(seconds=seconds)


def test_queued_task_is_auto_cancelled_after_queue_timeout() -> None:
    clock = FakeClock()
    service = TaskService(
        EventBus(), monitor_interval_seconds=60, queue_timeout_seconds=0.05, now=clock
    )
    service.set_orchestrator(Mock())
    try:
        # 第一个任务直接 running，占住单运行槽位
        service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        # 第二个任务排队
        queued = service.create_task(
            TaskCreateRequest(symbol="ETHUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        assert service.get_task(queued.task_id).status is TaskStatus.queued

        clock.advance(1.0)  # 超过 queue_timeout_seconds（留足余量避免 real-time 抖动）
        service.check_queue_timeout()

        cancelled = service.get_task(queued.task_id)
        assert cancelled.status is TaskStatus.cancelled, (
            "queued task should be cancelled after queue timeout"
        )
        assert cancelled.finished_at is not None, "cancelled task should have finished_at set"
    finally:
        service.shutdown()


def test_tasks_expire_from_memory_and_storage_after_retention(tmp_path: Path) -> None:
    clock = FakeClock()
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    service = TaskService(
        EventBus(storage),
        monitor_interval_seconds=60,
        storage=storage,
        max_task_retention_seconds=0.05,
        now=clock,
    )
    try:
        response = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        task_id = response.task_id
        service.record_workflow_started(task_id, total_stages=1)
        service.complete_execution(task_id, "rpt_retention")
        assert service.get_task(task_id).status is TaskStatus.completed, (
            "task should complete before retention test"
        )

        # 超过保留期后清理：保留期清理由监控线程周期触发；这里直接调公开入口把它跑出来
        clock.advance(1.0)
        service.expire_old_tasks()

        with pytest.raises(KeyError):
            service.get_task(task_id)
        assert storage.list_runtime_tasks() == [], "expired task should be deleted from storage"
    finally:
        service.shutdown()
        storage.close()


def test_completion_interval_seconds_property_reports_configured_value() -> None:
    # DR-5 改名见证：orchestrator_workflow 用这个值做阶段间节流基数的下限；
    # 属性名必须是 completion_interval_seconds（与构造参数同名透传），
    # 否则 orchestrator 侧与协议声明会同时失配。
    service = TaskService(EventBus(), monitor_interval_seconds=60)
    try:
        assert service.completion_interval_seconds == 0.30, (
            "default completion interval should match __init__ default (0.30)"
        )
    finally:
        service.shutdown()

    service = TaskService(
        EventBus(), monitor_interval_seconds=60, completion_interval_seconds=0.125
    )
    try:
        assert service.completion_interval_seconds == 0.125, (
            "custom completion interval should be reported back verbatim"
        )
    finally:
        service.shutdown()


def test_queued_task_promotes_in_fifo_order_when_slot_frees() -> None:
    service = TaskService(EventBus(), monitor_interval_seconds=60)
    service.set_orchestrator(Mock())
    try:
        first = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        # 占用运行槽位
        service.record_workflow_started(first.task_id, total_stages=1)
        queued = service.create_task(
            TaskCreateRequest(symbol="ETHUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        assert service.get_task(queued.task_id).status is TaskStatus.queued
        assert service.get_task(queued.task_id).queue_position == 1

        # 完成第一个任务，FIFO 提升排队的任务
        service.complete_execution(first.task_id, "rpt_first")
        assert service.get_task(queued.task_id).status is TaskStatus.running
        assert service.get_task(queued.task_id).queue_position == 0
    finally:
        service.shutdown()
