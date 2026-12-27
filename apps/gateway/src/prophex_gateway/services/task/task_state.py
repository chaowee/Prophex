from __future__ import annotations

import json
import sqlite3
from typing import Any, cast

from pydantic import ValidationError

from prophex_gateway.contracts.generated import TaskStatus
from prophex_gateway.models.tasks import (
    Task,
    TaskCreateRequest,
)

# 崩溃恢复时单任务允许的最大重启次数；超过则视为不可恢复，永久失败。
# 防止持久化任务因持续崩溃陷入无限重启循环。
MAX_RESTART_COUNT = 3

# `runtime_tasks.queue_order` 是**排序键**（`list_runtime_tasks` 按它升序取），不是计数：
# 0 = 正在跑，1..N = 排队位，这个值 = "不在队列里"（终态任务）。
# 不变量：它必须大于任何真实排队位，否则"不在队列"的行会排到真队列前面。
QUEUE_ORDER_UNKNOWN = 9999

TERMINAL_TASK_STATUSES = frozenset({TaskStatus.completed, TaskStatus.failed, TaskStatus.cancelled})


def is_task_in_flight(task: Task) -> bool:
    return task.status in {TaskStatus.queued, TaskStatus.running} or (
        task.status is TaskStatus.cancelled and task.finished_at is None
    )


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
