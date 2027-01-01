from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from prophex_gateway.api.routers.tasks import create_task as create_task_route
from prophex_gateway.api.routers.tasks import get_active_task
from prophex_gateway.contracts.generated import TaskStatus
from prophex_gateway.models.tasks import (
    Session,
    Task,
    TaskCreateRequest,
    WorkflowConfig,
)
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.infra.storage_schema import GATEWAY_MIGRATIONS
from prophex_gateway.services.task.task_service import TaskAlreadyActiveError, TaskService


def _initialize_before_legacy_payload_migration(
    storage: SQLiteStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """先把库停在 v37，模拟"升级前写入的老行"，随后由完整初始化跑 v38 迁移。"""
    monkeypatch.setattr(
        SQLiteStorage,
        "_MIGRATIONS",
        tuple(m for m in GATEWAY_MIGRATIONS if m.version <= 37),
    )
    storage.initialize()
    monkeypatch.setattr(SQLiteStorage, "_MIGRATIONS", GATEWAY_MIGRATIONS)


def test_terminal_transition_uses_lifecycle_state() -> None:
    event_bus = EventBus()
    service = TaskService(event_bus, monitor_interval_seconds=60)
    try:
        response = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )

        service.record_workflow_started(response.task_id, total_stages=2)
        service.complete_execution(response.task_id, "rpt_terminal")

        task = service.get_task(response.task_id)
        assert task.status.value == "completed", "task should reach completed terminal state"
        assert service.try_enqueue() == ("accepted", None), (
            "running slot should be freed after completion"
        )
        assert [
            event["event_type"] for event in event_bus.get_events_after_seq(response.task_id, 0)
        ][-1] == "workflow_completed"
    finally:
        service.shutdown()


def test_task_service_rejects_a_second_active_task_for_the_same_symbol() -> None:
    service = TaskService(EventBus(), monitor_interval_seconds=60)
    try:
        request = TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        service.create_task(request)

        with pytest.raises(TaskAlreadyActiveError, match="task_already_active"):
            service.create_task(request)
    finally:
        service.shutdown()


def test_task_creation_race_returns_the_existing_task_reference() -> None:
    existing_task = SimpleNamespace(task_id="task_existing", status=TaskStatus.running)
    task_service = Mock()
    task_service.find_active_task_for_symbol.side_effect = [None, existing_task]
    task_service.try_enqueue.return_value = ("accepted", None)
    task_service.create_task.side_effect = TaskAlreadyActiveError("task_already_active")
    # `market_data_store=None` 必须显式给出：行情库准入对**每次**建任务都会读它
    # （它以前只拦 research 那一档，所以这个假 runtime 曾经不需要这个字段）。
    # 没接行情库时准入门按约定放行——装配不完整不该表现成"用户数据不足"。
    settings_service = SimpleNamespace(
        get_model=lambda: SimpleNamespace(model="deepseek-flash"),
        model_available=lambda _model: True,
    )
    payload = TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"]))

    with pytest.raises(HTTPException) as exc_info:
        create_task_route(
            payload,
            Mock(),
            task_service=task_service,
            report_service=Mock(),
            settings_service=cast(Any, settings_service),
            readiness_service=None,
        )

    error = exc_info.value
    assert getattr(error, "status_code", None) == 409
    assert getattr(error, "detail", {}).get("detail") == {
        "task_id": "task_existing",
        "status": "running",
    }


def test_create_task_refuses_when_the_analysis_model_is_missing_from_models() -> None:
    task_service = Mock()
    task_service.find_active_task_for_symbol.return_value = None
    settings_service = SimpleNamespace(
        get_model=lambda: SimpleNamespace(model="deepseek-v4-pro"),
        model_available=lambda _model: False,
    )
    payload = TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"]))

    with pytest.raises(HTTPException) as exc_info:
        create_task_route(
            payload,
            Mock(),
            task_service=task_service,
            report_service=Mock(),
            settings_service=cast(Any, settings_service),
            readiness_service=None,
        )

    error = exc_info.value
    assert getattr(error, "status_code", None) == 409
    assert "model_unavailable" in json.dumps(error.detail, ensure_ascii=False)
    task_service.create_task.assert_not_called()


def test_active_task_lookup_is_case_insensitive_for_workbench_recovery() -> None:
    service = TaskService(EventBus(), monitor_interval_seconds=60)
    try:
        response = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )

        envelope = get_active_task(symbol="btcusdt", task_service=service)

        assert envelope.data is not None
        assert envelope.data.task_id == response.task_id
    finally:
        service.shutdown()


@pytest.mark.parametrize("report_id", ["rpt_partial", None])
def test_cancelled_finalizers_keep_task_and_session_status_in_sync(
    report_id: str | None,
) -> None:
    service = TaskService(EventBus(), monitor_interval_seconds=60)
    try:
        response = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )

        if report_id is None:
            service.finish_cancelled_without_report(response.task_id)
        else:
            service.complete_cancelled_execution(response.task_id, report_id)

        assert service.get_task(response.task_id).status.value == "cancelled"
        assert service.queries.get_session(response.task_id).status.value == "cancelled"
    finally:
        service.shutdown()


@pytest.mark.parametrize("report_id", ["rpt_partial", None])
def test_running_cancellation_still_runs_its_terminal_finalizer(
    report_id: str | None,
) -> None:
    service = TaskService(EventBus(), monitor_interval_seconds=60)
    try:
        response = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )

        cancelling = service.cancel_task(response.task_id)
        assert cancelling.status.value == "cancelled"
        assert cancelling.finished_at is None
        assert service.find_active_task_for_symbol("BTCUSDT") is not None
        with pytest.raises(TaskAlreadyActiveError, match="task_already_active"):
            service.create_task(
                TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
            )

        if report_id is None:
            service.finish_cancelled_without_report(response.task_id)
        else:
            service.complete_cancelled_execution(response.task_id, report_id)

        task = service.get_task(response.task_id)
        session = service.queries.get_session(response.task_id)
        assert task.status.value == "cancelled"
        assert task.report_id == report_id
        assert task.finished_at is not None
        assert session.status.value == "cancelled"
        assert session.finished_at is not None
        assert service.try_enqueue() == ("accepted", None)
        assert service.find_active_task_for_symbol("BTCUSDT") is None
    finally:
        service.shutdown()


def test_a_worker_crash_after_cancellation_still_releases_the_running_slot() -> None:
    """取消之后 worker 又抛异常：取消是终态语义，fail_execution 只负责收口。

    不收口的话僵尸任务永远占着运行槽——队列全被卡到重启，而它对 API 的形状
    （cancelled + finished_at=None）又让各处的"活跃任务"判据把它当成在跑。"""
    service = TaskService(EventBus(), monitor_interval_seconds=60)
    try:
        response = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        cancelling = service.cancel_task(response.task_id)
        assert cancelling.finished_at is None

        service.fail_execution(response.task_id, "task execution failed: RuntimeError: boom")

        task = service.get_task(response.task_id)
        session = service.queries.get_session(response.task_id)
        assert task.status.value == "cancelled"
        assert task.finished_at is not None
        assert session.status.value == "cancelled"
        assert service.try_enqueue() == ("accepted", None)
        assert service.find_active_task_for_symbol("BTCUSDT") is None

        # 已收口的取消不再被二次改写（幂等）。
        service.fail_execution(response.task_id, "task execution failed: RuntimeError: again")
        again = service.get_task(response.task_id)
        assert again.status.value == "cancelled"
        assert again.finished_at == task.finished_at
        assert service.try_enqueue() == ("accepted", None)
    finally:
        service.shutdown()


def test_restart_closes_a_persisted_cancellation_instead_of_resuming_it(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    service = TaskService(EventBus(), monitor_interval_seconds=60, storage=storage)
    try:
        response = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        service.cancel_task(response.task_id)
    finally:
        service.shutdown()

    restored_service = TaskService(EventBus(), monitor_interval_seconds=60, storage=storage)
    try:
        restored_service.restore_unfinished_tasks()
        row = storage.list_runtime_tasks()[0]
        task = json.loads(str(row["task_json"]))
        session = json.loads(str(row["session_json"]))
        assert task["status"] == "cancelled"
        assert task["finished_at"] is not None
        assert session["status"] == "cancelled"
        assert session["finished_at"] is not None
        assert restored_service.find_active_task_for_symbol("BTCUSDT") is None
    finally:
        restored_service.shutdown()
        storage.close()


def _wait_for_terminal(service: TaskService, task_id: str, timeout: float = 5.0) -> Task:
    """等后台 worker 把任务推到终态。

    **有上限**：超时就失败，所以这个等待最坏是 5s、正常是毫秒级——不会把测试拖成慢测试，
    也不会用 `sleep(固定值)` 假装同步（那才是真会漂的写法）。
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        task = service.get_task(task_id)
        if task.status in {TaskStatus.failed, TaskStatus.completed, TaskStatus.cancelled}:
            return task
        time.sleep(0.01)
    raise AssertionError(f"task {task_id} did not reach a terminal state within {timeout}s")


def test_the_execution_path_reports_a_crash_as_a_crash() -> None:
    """执行路径的失败只有一层：失败态 + 原话（任务上没有机器可读的失败码）。

    这需要真的让 worker 跑起来（用完即弃的假 orchestrator 抛异常）——等待有上限（5s）
    且超时即失败，所以线程只带来毫秒级开销，不会静默变慢。
    """
    service = TaskService(EventBus(), monitor_interval_seconds=60)
    orchestrator = Mock()
    orchestrator.execute.side_effect = RuntimeError("boom")
    service.set_orchestrator(orchestrator)
    try:
        response = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        task = _wait_for_terminal(service, response.task_id)
    finally:
        service.shutdown()

    assert task.status is TaskStatus.failed
    assert "RuntimeError" in (task.error or "")


def test_restart_deletes_a_malformed_persisted_task(tmp_path: Path) -> None:
    """坏行恢复不了、也永远不会被过期清理遍历到；删前日志已带 column/field/reason。"""
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    storage.upsert_runtime_task(
        task_id="task_malformed",
        request_json="{",
        task_json="{",
        session_json="{",
        queue_order=1,
    )
    service = TaskService(EventBus(), monitor_interval_seconds=60, storage=storage)
    try:
        service.restore_unfinished_tasks()

        assert storage.list_runtime_tasks() == [], "坏行必须从 runtime_tasks 删掉"
        with pytest.raises(KeyError):
            service.get_task("task_malformed")
    finally:
        service.shutdown()
        storage.close()


def test_wait_estimate_skips_a_malformed_persisted_task(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    storage.upsert_runtime_task(
        task_id="task_malformed",
        request_json="{",
        task_json="{",
        session_json="{",
        queue_order=1,
    )
    service = TaskService(EventBus(), monitor_interval_seconds=60, storage=storage)
    try:
        assert service.estimate_wait_seconds() == 600
    finally:
        service.shutdown()
        storage.close()


# --- 片 3：读时迁移的第三道防线（丢弃坏行时**说出是哪一列哪个字段为什么**）-------


def test_restart_logs_the_unreadable_column_when_json_is_corrupt(tmp_path: Path) -> None:
    """JSON 本身就坏了（或该列为 NULL）→ 日志必须点名**是哪一列**。

    此前只有一句 "Skipped malformed persisted runtime task" 加一个 task_id：用户看到的是
    "跑着的任务重启后没了"，却没有任何线索指向磁盘上的哪一列。这里把列名钉住。
    """
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    storage.upsert_runtime_task(
        task_id="task_bad_json",
        request_json="{",
        task_json="{",
        session_json="{",
        queue_order=1,
    )
    log_service = Mock()
    service = TaskService(
        EventBus(), monitor_interval_seconds=60, storage=storage, log_service=log_service
    )
    try:
        service.restore_unfinished_tasks()

        skipped = _skipped_row_logs(log_service)
        assert skipped, "丢弃坏行必须留下告警——静默丢失正是片 3 要修的那件事"
        assert skipped[0]["task_id"] == "task_bad_json"
        assert skipped[0]["column"] == "task_json", "要能说出是哪一列读不出来"
        assert skipped[0]["reason"], "要能说出读不出来的原因"
        assert not storage.list_runtime_tasks(), "坏行必须删掉"
    finally:
        service.shutdown()
        storage.close()


def test_restart_logs_the_offending_field_when_validation_fails(tmp_path: Path) -> None:
    """**读时迁移的核心用例**：JSON 合法但过不了模型校验 → 日志给出**具体字段名**。

    模拟的就是真实场景——新版本给某字段加了约束（这里是 `debate_rounds` 收紧了取值域），
    磁盘上那条老行于是死在校验上。没有字段名，用户只能猜；有了字段名，一眼就知道
    是哪次 schema 变更把它弄死的。
    """
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    request = TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"]))
    now = datetime.now(timezone.utc)
    task = Task(
        task_id="task_bad_field",
        symbol="BTCUSDT",
        status=TaskStatus.running,
        workflow_snapshot=WorkflowConfig(core_steps=["technical"]),
        created_at=now,
        updated_at=now,
        queued_at=now,
        started_at=now,
    )
    # 合法 JSON，但 workflow.debate_rounds 越界（`ge=1`）——校验必然失败。
    # 退役键不再由读路径剔除，而是由存储初始化时的迁移改写；这里用当前契约里的坏值制造失败。
    poisoned = request.model_dump(mode="json")
    poisoned["workflow"]["debate_rounds"] = 0
    storage.upsert_runtime_task(
        task_id="task_bad_field",
        request_json=json.dumps(poisoned, ensure_ascii=True),
        task_json=json.dumps(task.model_dump(mode="json"), ensure_ascii=True),
        session_json="{}",
        queue_order=1,
    )
    log_service = Mock()
    service = TaskService(
        EventBus(), monitor_interval_seconds=60, storage=storage, log_service=log_service
    )
    try:
        service.restore_unfinished_tasks()

        skipped = _skipped_row_logs(log_service)
        assert skipped, "校验失败也必须留下告警"
        assert skipped[0]["column"] == "request_json"
        assert "debate_rounds" in str(skipped[0]["field"]), "必须点名出错字段"
        assert skipped[0]["reason"], "必须带上 pydantic 给的原因"
        assert not storage.list_runtime_tasks(), "坏行必须删掉"
    finally:
        service.shutdown()
        storage.close()


def _skipped_row_logs(log_service: Mock) -> list[dict[str, object]]:
    """取出"丢弃坏行"这一类告警的 kwargs（两条消息都是 ``Skipped persisted runtime task…``）。"""
    collected: list[dict[str, object]] = []
    for call in log_service.warning.call_args_list:
        args = call.args
        if len(args) >= 2 and str(args[1]).startswith("Skipped persisted runtime task"):
            collected.append({"task_id": args[0], "message": args[1], **call.kwargs})
    return collected


def test_a_persisted_task_carrying_the_retired_profile_key_is_restored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**升级路径的端到端防线**：库停在 v37 时写入**带着** `analysis_profile` 的行，
    升级初始化跑完 v38 迁移后，任务必须照常恢复，而不是被 `extra="forbid"` 判成坏行丢掉。

    老行若读不出来，用户升级后看到的就是"跑着的任务全没了"。
    """
    storage = SQLiteStorage(tmp_path / "prophex.db")
    _initialize_before_legacy_payload_migration(storage, monkeypatch)
    now = datetime.now(timezone.utc)
    task = Task(
        task_id="task_legacy",
        symbol="BTCUSDT",
        status=TaskStatus.running,
        workflow_snapshot=WorkflowConfig(core_steps=["technical"]),
        created_at=now,
        updated_at=now,
        queued_at=now,
        started_at=now,
        restart_count=0,
    )
    session = Session(
        session_id="session_legacy",
        task_id="task_legacy",
        created_at=now,
        status=TaskStatus.running,
        queued_at=now,
        started_at=now,
    )
    payload = _persisted_request_payload_with_retired_profile()
    storage.upsert_runtime_task(
        task_id="task_legacy",
        request_json=json.dumps(payload, ensure_ascii=True),
        # `task_json` 侧也会带这个键（`Task.workflow_snapshot` 是同一个模型）——一起钉住。
        task_json=json.dumps(
            {**task.model_dump(mode="json"), "workflow_snapshot": payload["workflow"]},
            ensure_ascii=True,
        ),
        session_json=json.dumps(session.model_dump(mode="json"), ensure_ascii=True),
        queue_order=1,
    )
    storage.initialize()
    log_service = Mock()
    service = TaskService(
        EventBus(storage), monitor_interval_seconds=60, storage=storage, log_service=log_service
    )
    try:
        service.restore_unfinished_tasks()

        assert not _skipped_row_logs(log_service), "带着退役键的行不该被当成坏行丢掉"
        restored = service.get_task("task_legacy")
        assert restored.workflow_snapshot.core_steps == ["technical", "sentiment"]
        assert not hasattr(restored.workflow_snapshot, "analysis_profile"), (
            "退役字段必须真的从模型上消失，而不是被悄悄保留"
        )
    finally:
        service.shutdown()
        storage.close()


def _persisted_request_payload_with_retired_profile() -> dict[str, object]:
    """盘上真实的样子：2C 之后写入的 `request_json` 里**带着** `analysis_profile`。"""
    return {
        "symbol": "BTCUSDT",
        "output_language": "zh-CN",
        "timeframe": "1h",
        "reference_timeframes": [],
        "workflow": {
            "core_steps": ["technical", "sentiment"],
            "role_profile_id": None,
            "debate_rounds": 1,
            "include_synthesizer": True,
            "include_evaluator": True,
            "analysis_profile": "research",
        },
    }


def test_a_persisted_task_carrying_the_retired_error_code_key_is_restored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**升级路径的端到端防线**：库停在 v37 时写入的 `task_json` 里带着 `error_code`
    → v38 迁移跑完后必须照常恢复，而不是被 `extra="forbid"` 判成坏行丢掉。

    老行若读不出来，用户升级后看到的就是"跑着的任务全没了"。
    """
    storage = SQLiteStorage(tmp_path / "prophex.db")
    _initialize_before_legacy_payload_migration(storage, monkeypatch)
    now = datetime.now(timezone.utc)
    task = Task(
        task_id="task_with_code",
        symbol="BTCUSDT",
        status=TaskStatus.running,
        workflow_snapshot=WorkflowConfig(core_steps=["technical"]),
        created_at=now,
        updated_at=now,
        queued_at=now,
        started_at=now,
        restart_count=0,
    )
    session = Session(
        session_id="session_with_code",
        task_id="task_with_code",
        created_at=now,
        status=TaskStatus.running,
        queued_at=now,
        started_at=now,
    )
    request = TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"]))
    storage.upsert_runtime_task(
        task_id="task_with_code",
        request_json=json.dumps(request.model_dump(mode="json"), ensure_ascii=True),
        task_json=json.dumps(
            {**task.model_dump(mode="json"), "error_code": "example_failure"},
            ensure_ascii=True,
        ),
        session_json=json.dumps(session.model_dump(mode="json"), ensure_ascii=True),
        queue_order=1,
    )
    storage.initialize()
    log_service = Mock()
    service = TaskService(
        EventBus(storage), monitor_interval_seconds=60, storage=storage, log_service=log_service
    )
    try:
        service.restore_unfinished_tasks()

        assert not _skipped_row_logs(log_service), "带着退役键的行不该被当成坏行丢掉"
        restored = service.get_task("task_with_code")
        assert restored.status is TaskStatus.running
        assert not hasattr(restored, "error_code"), "退役字段必须真的从模型上消失"
    finally:
        service.shutdown()
        storage.close()


def test_event_recovery_skips_malformed_rows_and_preserves_sequence(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    writer = EventBus(storage)
    writer.append("task_events", "session_events", "workflow_started")
    storage.append_runtime_task_event("task_events", 2, "{", "2026-08-05T00:00:00+00:00")

    restored = EventBus(storage)
    restored.restore_task("task_events")
    try:
        assert [
            event["event_type"] for event in restored.get_events_after_seq("task_events", 0)
        ] == ["workflow_started"]
        assert restored.append("task_events", "session_events", "workflow_progress").seq == 3
    finally:
        storage.close()


def test_event_recovery_preserves_sequence_when_every_persisted_row_is_invalid(
    tmp_path: Path,
) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    storage.append_runtime_task_event("task_only_invalid", 4, "{", "2026-08-05T00:00:00+00:00")
    restored = EventBus(storage)
    try:
        restored.restore_task("task_only_invalid")
        assert restored.append("task_only_invalid", "session_events", "workflow_progress").seq == 5
    finally:
        storage.close()


def _persist_running_task(storage: SQLiteStorage, task_id: str, restart_count: int) -> None:
    request = TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
    now = datetime.now(timezone.utc)
    task = Task(
        task_id=task_id,
        symbol="BTCUSDT",
        status=TaskStatus.running,
        workflow_snapshot=WorkflowConfig(core_steps=[]),
        created_at=now,
        updated_at=now,
        queued_at=now,
        started_at=now,
        restart_count=restart_count,
    )
    session = Session(
        session_id=f"session_{task_id}",
        task_id=task_id,
        created_at=now,
        status=TaskStatus.running,
        queued_at=now,
        started_at=now,
    )
    storage.upsert_runtime_task(
        task_id=task_id,
        request_json=json.dumps(request.model_dump(mode="json"), ensure_ascii=True),
        task_json=json.dumps(task.model_dump(mode="json"), ensure_ascii=True),
        session_json=json.dumps(session.model_dump(mode="json"), ensure_ascii=True),
        queue_order=1,
    )


def test_restart_above_limit_fails_task_permanently_and_cleans_up(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    _persist_running_task(storage, "task_over_limit", restart_count=3)
    now = datetime.now(timezone.utc)
    current = [now]
    event_bus = EventBus(storage, now=lambda: current[0])
    service = TaskService(
        event_bus,
        monitor_interval_seconds=60,
        max_task_retention_seconds=10.0,
        storage=storage,
        now=lambda: current[0],
    )
    try:
        service.restore_unfinished_tasks()

        failed = service.get_task("task_over_limit")
        assert failed.status is TaskStatus.failed
        assert "MAX_RESTART_COUNT" in (failed.error or "")
        assert service.find_active_task_for_symbol("BTCUSDT") is None, (
            "over-limit task should not be active"
        )
        assert any(
            event["event_type"] == "workflow_failed"
            and event["payload"].get("reason") == "restart_limit_exceeded"
            for event in event_bus.get_events_after_seq("task_over_limit", 0)
        )

        from datetime import timedelta

        current[0] = now + timedelta(seconds=20)
        service.queue.expire_old_tasks()
        assert storage.list_runtime_tasks() == [], (
            "expired failed task should be swept from storage after retention"
        )
        with pytest.raises(KeyError):
            service.get_task("task_over_limit")
    finally:
        service.shutdown()
        storage.close()


def test_restart_below_limit_restores_task_for_resume(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()
    _persist_running_task(storage, "task_ok", restart_count=2)
    service = TaskService(EventBus(storage), monitor_interval_seconds=60, storage=storage)
    try:
        service.restore_unfinished_tasks()

        task = service.get_task("task_ok")
        assert task.status is TaskStatus.running, "restored task should be promoted to running"
        assert task.restart_count == 3, "restart_count should increment on recovery"
        assert storage.list_runtime_tasks()[0]["task_id"] == "task_ok", (
            "restored task should persist"
        )
    finally:
        service.shutdown()
        storage.close()
