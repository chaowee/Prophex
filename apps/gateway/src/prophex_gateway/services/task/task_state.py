from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from threading import Event
from typing import Any, cast
from uuid import uuid4

from pydantic import ValidationError

from prophex_gateway.models.tasks import (
    Session,
    StageProgress,
    Task,
    TaskCreateRequest,
    TaskStatus,
)
from prophex_gateway.services.infra.protocols import StorageBackend

# 崩溃恢复时单任务允许的最大重启次数；超过则视为不可恢复，永久失败。
# 防止持久化任务因持续崩溃陷入无限重启循环。
MAX_RESTART_COUNT = 3

# `runtime_tasks.queue_order` 是**排序键**（`list_runtime_tasks` 按它升序取），不是计数：
# 0 = 正在跑，1..N = 排队位，这个值 = "不在队列里"（终态任务）。
# 不变量：它必须大于任何真实排队位，否则"不在队列"的行会排到真队列前面。
QUEUE_ORDER_UNKNOWN = 9999


def is_task_in_flight(task: Task) -> bool:
    return task.status in {TaskStatus.queued, TaskStatus.running} or (
        task.status is TaskStatus.cancelled and task.finished_at is None
    )


def expire_timed_out_queued_tasks_locked(service: Any, now: datetime) -> list[str]:
    """锁内调用：取消排队超时的任务，返回已取消的 task_id。

    完成回调必须在锁外由调用方触发（锁纪律：锁内收集、锁外回调）。
    从 TaskService.check_queue_timeout 迁出，沿本模块既有先例以 service 实例传参
    （同 restore_unfinished_tasks_locked）。
    """
    timeout = timedelta(seconds=service._queue_timeout_seconds)
    expired: list[str] = []
    for task_id in service._queued_task_ids:
        task = service._tasks.get(task_id)
        if task is not None and task.queued_at is not None and now - task.queued_at > timeout:
            expired.append(task_id)
    for task_id in expired:
        service._cancel_queued_task_locked(task_id, now, reason="queue_timeout")
    return expired


def parse_persisted_task(
    row: sqlite3.Row, log_service: Any | None = None
) -> tuple[Task, TaskCreateRequest] | None:
    """相容读的**唯一入口**：把老行/坏行读成模型，读不出来就返回 ``None``。

    该行被丢弃时任务就整条消失了——用户看到的是「跑着的任务重启后没了」，
    却拿不到任何线索。所以这里显式区分两种失败：

    - ``task_json`` / ``request_json`` 不是合法 JSON（``JSONDecodeError`` 或
      列本身是 NULL —— ``json.loads("None")`` 会抛 ``TypeError``）；
    - 是合法 JSON 但过不了模型校验（``ValidationError``）—— **把出错字段和原因念出来**，
      这是升级排查最需要的信息：新版本给某字段加了约束，老行就会死在这里。

    载荷本身不进日志（可能很长），只取 ``ValidationError.errors`` 里的
    ``loc`` / ``msg``，足以定位是哪一列、哪个字段、为什么。
    """
    for column, model in (("task_json", Task), ("request_json", TaskCreateRequest)):
        try:
            payload = json.loads(str(row[column]))
        except (json.JSONDecodeError, TypeError) as exc:
            if log_service is not None:
                log_service.warning(
                    "gateway.tasks",
                    "Skipped persisted runtime task with unreadable JSON",
                    task_id=str(row["task_id"]),
                    column=column,
                    reason=str(exc),
                )
            return None
        try:
            parsed = model.model_validate(payload)
        except ValidationError as exc:
            if log_service is not None:
                errors = exc.errors()
                first = errors[0] if errors else None
                loc = ""
                reason = str(exc)
                if first is not None:
                    loc = ".".join(str(part) for part in first["loc"]) or "<root>"
                    reason = str(first["msg"])
                log_service.warning(
                    "gateway.tasks",
                    "Skipped persisted runtime task that failed model validation",
                    task_id=str(row["task_id"]),
                    column=column,
                    field=loc or "<root>",
                    reason=reason,
                )
            return None
        if column == "task_json":
            task = cast(Task, parsed)
        else:
            request = cast(TaskCreateRequest, parsed)
    return task, request


def close_persisted_cancellation(
    storage: StorageBackend, row: sqlite3.Row, task: Task, request: TaskCreateRequest, now: datetime
) -> None:
    """Close a cancellation that survived process shutdown before its worker did."""
    session = Session.model_validate(json.loads(str(row["session_json"])))
    task.active_stage = None
    task.stage_progress.active_labels = []
    task.stage_progress.current_started_at = None
    task.finished_at = now
    task.updated_at = now
    session.status = TaskStatus.cancelled
    session.finished_at = now
    storage.upsert_runtime_task(
        task_id=task.task_id,
        request_json=json.dumps(request.model_dump(mode="json"), ensure_ascii=True),
        task_json=json.dumps(task.model_dump(mode="json"), ensure_ascii=True),
        session_json=json.dumps(session.model_dump(mode="json"), ensure_ascii=True),
        queue_order=QUEUE_ORDER_UNKNOWN,
    )


def restore_unfinished_tasks_locked(service: Any) -> tuple[list[str], str | None]:
    """Restore queued/running tasks from storage after a restart.

    Caller must hold ``service._lock``. Returns ``(restored_task_ids,
    launched_task_id)`` so the caller can emit restart events and launch
    execution outside the lock.
    """
    if service._storage is None:
        return [], None
    restored: list[str] = []
    for row in service._storage.list_runtime_tasks():
        # 解析函数自己负责把「哪一列哪个字段为什么读不出来」写进日志；
        # 这里不再补一条无信息的通用告警，避免同一行淹在两条日志里。
        persisted = parse_persisted_task(row, service._log_service)
        if persisted is None:
            # 坏行永远进不了内存，也就永远不会被 `_expire_old_tasks_locked` 遍历到；
            # 留着只会在每次启动重复同一条告警。`parse_persisted_task` 已经把
            # column/field/reason 写进日志，这里直接删掉这行。
            if service._storage is not None:
                service._storage.delete_runtime_task(str(row["task_id"]))
            continue
        task, request = persisted
        if task.status is TaskStatus.cancelled and task.finished_at is None:
            try:
                close_persisted_cancellation(service._storage, row, task, request, service._now())
            except (json.JSONDecodeError, TypeError, ValueError):
                if service._log_service:
                    service._log_service.warning(
                        "gateway.tasks",
                        "Skipped malformed persisted cancellation during recovery",
                        task_id=task.task_id,
                    )
            continue
        if task.status not in {TaskStatus.queued, TaskStatus.running}:
            continue
        now = service._now()
        if task.restart_count >= MAX_RESTART_COUNT:
            # 熔断：超过崩溃重启上限，诚实标记为 failed 并保留至正常过期窗口结束，
            # 避免前端轮询该 task_id 时收到 404 丢失崩溃原因。
            try:
                session = Session.model_validate(json.loads(str(row["session_json"])))
            except (json.JSONDecodeError, TypeError, ValidationError):
                session = Session(
                    session_id=f"session_{uuid4().hex[:12]}",
                    task_id=task.task_id,
                    created_at=now,
                    status=TaskStatus.queued,
                    queued_at=now,
                )
            service._tasks[task.task_id] = task
            service._sessions[task.task_id] = session
            service._task_requests[task.task_id] = request
            service._cancel_events[task.task_id] = Event()
            service._event_bus.restore_task(task.task_id)
            service.fail_execution(
                task.task_id,
                f"Task exceeded MAX_RESTART_COUNT ({MAX_RESTART_COUNT}) crash restarts",
            )
            service.emit_event(
                task.task_id,
                "workflow_failed",
                {
                    "reason": "restart_limit_exceeded",
                    "restart_count": task.restart_count,
                },
            )
            if service._log_service:
                service._log_service.warning(
                    "gateway.tasks",
                    "Task permanently failed after exceeding crash restart limit",
                    task_id=task.task_id,
                    restart_count=task.restart_count,
                )
            continue
        was_running = task.status is TaskStatus.running
        task.status = TaskStatus.queued
        task.active_stage = None
        task.stage_progress = StageProgress()
        task.updated_at = now
        task.queued_at = now
        task.started_at = None
        if was_running:
            task.restart_count += 1
        session = Session(
            session_id=f"session_{uuid4().hex[:12]}",
            task_id=task.task_id,
            created_at=now,
            status=TaskStatus.queued,
            queued_at=now,
        )
        service._tasks[task.task_id] = task
        service._sessions[task.task_id] = session
        service._task_requests[task.task_id] = request
        service._cancel_events[task.task_id] = Event()
        service._queued_task_ids.append(task.task_id)
        service._event_bus.restore_task(task.task_id)
        service._persist_task_locked(task.task_id)
        restored.append(task.task_id)
    cutoff = service._now() - timedelta(seconds=service._max_task_retention_seconds)
    service._storage.prune_expired_runtime_tasks(
        cutoff.isoformat(), terminal_queue_order=QUEUE_ORDER_UNKNOWN
    )
    launched_task_id = service._promote_next_locked(service._now())
    return restored, launched_task_id
