from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, MutableMapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import SecretStr
from starlette.types import Message, Receive, Scope, Send

from prophex_gateway.api.routers.market import get_symbol_chart
from prophex_gateway.api.routers.settings import reset_settings, update_settings
from prophex_gateway.api.routers.system import diagnostics_export, system_logs, system_migrations
from prophex_gateway.app import MaxBodySizeMiddleware, _sanitize_validation_input
from prophex_gateway.config import AppSettings
from prophex_gateway.models.settings import DeepSeekModelSettings, SettingsUpdateRequest
from prophex_gateway.services.infra.log_service import LogService, LogServiceHandler
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.system.diagnostics_export_service import DiagnosticsExportService


def _offline_runtime(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "single-deepseek-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    app_settings = AppSettings.load()
    log_service = LogService(app_settings.paths.log_file)
    log_service.initialize()
    storage = SQLiteStorage(app_settings.paths.database_file, log_service=log_service)
    storage.initialize()
    settings_service = SettingsService(storage, app_settings, log_service=log_service)
    settings_service.initialize()
    diagnostics_service = SimpleNamespace(migration_state=storage.get_migration_state())
    return SimpleNamespace(
        settings=app_settings,
        started_at=storage.get_migration_state().applied_at,
        log_service=log_service,
        settings_service=settings_service,
        diagnostics_service=diagnostics_service,
        diagnostics_export_service=DiagnosticsExportService(
            app_settings, settings_service, log_service
        ),
    )


def test_system_tools_and_diagnostics_export_are_single_model_safe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = _offline_runtime(tmp_path, monkeypatch)
    current = runtime.settings_service.get()
    runtime.settings_service.update(
        SettingsUpdateRequest(
            model=DeepSeekModelSettings(api_key=SecretStr("deepseek-secret-value")),
            system=current.system,
            workflow_defaults=current.workflow_defaults,
            trading_profile=current.trading_profile,
            chat_model=current.chat_model,
        )
    )

    logs = system_logs(limit=50, log_service=runtime.log_service)
    migrations = system_migrations(
        diagnostics_service=runtime.diagnostics_service,
        settings_service=runtime.settings_service,
        language="zh-CN",
    )
    exported = diagnostics_export(
        diagnostics_service=runtime.diagnostics_service,
        diagnostics_export_service=runtime.diagnostics_export_service,
        started_at=runtime.started_at,
        language="zh-CN",
    )

    assert logs.total >= 1
    assert migrations.data.status == "up_to_date"
    with ZipFile(exported.file_path) as archive:
        settings_json = archive.read("settings.json").decode("utf-8")
        system_info = archive.read("system_info.txt").decode("utf-8")
    exported_settings = json.loads(settings_json)
    assert exported_settings["model"]["api_key"] is None
    assert "deepseek-secret-value" not in settings_json
    assert "provider_configs" not in settings_json
    assert "model_slots" not in settings_json
    assert str(runtime.settings.paths.state_dir) not in system_info
    assert "state_dir=local_state_directory" in system_info
    assert f"database_file={runtime.settings.paths.database_file.name}" in system_info


def test_log_service_keeps_extra_structured_context(tmp_path: Path) -> None:
    """白名单之外的诊断字段（column/field/reason）必须原样落进 `context`。

    坏行告警的价值全在这三个字段上；`SystemLogEntry` 曾是 `extra="forbid"`，日志层
    只保留五个顶层字段，于是它们被静默丢掉——日志说"读不出来"，却不说哪里、为什么。
    """
    log_service = LogService(tmp_path / "gateway.log")
    log_service.initialize()
    log_service.warning(
        "gateway.tasks",
        "Skipped persisted runtime task that failed model validation",
        task_id="task_bad",
        column="request_json",
        field="workflow.debate_rounds",
        reason="Input should be greater than or equal to 1",
    )

    entries = log_service.list_recent(limit=1)
    assert len(entries) == 1
    assert entries[0].task_id == "task_bad"
    assert entries[0].context == {
        "column": "request_json",
        "field": "workflow.debate_rounds",
        "reason": "Input should be greater than or equal to 1",
    }


def test_log_service_drops_debug_entries_by_default(tmp_path: Path) -> None:
    """例行重试/探针走 DEBUG：默认 INFO 门槛下它们不落盘，不占诊断页的最后 50 条。"""
    log_service = LogService(tmp_path / "gateway.log")
    log_service.initialize()
    log_service.debug("gateway.market_store", "probe failed")

    assert log_service.list_recent(limit=10) == []


def test_log_service_reads_only_the_tail_of_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """尾部回读必须与"整份读取后取最后 N 行"等价，含块边界切开多字节字符的情形。"""
    monkeypatch.setattr("prophex_gateway.services.infra.log_service._TAIL_CHUNK_BYTES", 64)
    log_service = LogService(tmp_path / "gateway.log")
    log_service.initialize()
    for index in range(40):
        log_service.info("gateway.tests", f"第 {index} 条诊断", symbol="BTCUSDT")

    entries = log_service.list_recent(limit=3)

    assert [entry.message for entry in entries] == ["第 37 条诊断", "第 38 条诊断", "第 39 条诊断"]
    assert all(entry.symbol == "BTCUSDT" for entry in entries)


def test_log_handler_drops_known_asyncio_teardown_noise(tmp_path: Path) -> None:
    """Windows Proactor 的已知连接收尾噪音不该进 gateway.log。"""
    log_service = LogService(tmp_path / "gateway.log")
    log_service.initialize()
    handler = LogServiceHandler(log_service)
    record = logging.LogRecord(
        "asyncio",
        logging.ERROR,
        __file__,
        1,
        "Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)",
        None,
        None,
    )

    handler.emit(record)

    assert log_service.list_recent(limit=10) == []


def test_log_service_persists_its_own_malformed_line_warning(tmp_path: Path) -> None:
    log_path = tmp_path / "gateway.log"
    log_service = LogService(log_path)
    log_service.initialize()
    log_service.close()
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write("{not-valid-json}\n")

    assert log_service.list_recent(limit=10) == []
    entries = log_service.list_recent(limit=10)

    assert any(
        entry.source == "prophex_gateway.services.infra.log_service"
        and entry.message == "Skipping malformed log entry"
        for entry in entries
    )


def test_log_service_persists_rotation_failure_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log_service = LogService(tmp_path / "gateway.log", max_bytes=1, max_backup_count=1)
    log_service.initialize()
    log_service.info("gateway.tests", "first line")

    def fail_replace(self: Path, target: Path) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", fail_replace)
    log_service.info("gateway.tests", "second line")

    entries = log_service.list_recent(limit=10)
    assert any(
        entry.source == "prophex_gateway.services.infra.log_service"
        and entry.message == "Log rotation failed"
        and entry.context.get("error") == "disk full"
        for entry in entries
    )


def test_log_handler_keeps_records_from_the_log_service_module(tmp_path: Path) -> None:
    log_service = LogService(tmp_path / "gateway.log")
    log_service.initialize()
    handler = LogServiceHandler(log_service)
    record = logging.LogRecord(
        "prophex_gateway.services.infra.log_service",
        logging.WARNING,
        __file__,
        1,
        "external warning",
        None,
        None,
    )

    handler.emit(record)

    entries = log_service.list_recent(limit=10)
    assert any(entry.message == "external warning" for entry in entries)


def test_settings_update_applies_all_runtime_timeouts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = _offline_runtime(tmp_path, monkeypatch)
    timeout_updates: dict[str, float | int] = {}
    runtime.provider_registry_service = SimpleNamespace(
        update_request_timeout=lambda value: timeout_updates.__setitem__("provider", value),
    )
    runtime.analysis_orchestrator_service = SimpleNamespace(
        set_global_timeout=lambda value: timeout_updates.__setitem__("analysis", value),
    )
    runtime.task_service = SimpleNamespace(
        update_queue_timeout=lambda value: timeout_updates.__setitem__("queue", value),
    )
    runtime.readiness_service = None

    payload = SettingsUpdateRequest.model_validate(runtime.settings_service.get().model_dump())
    payload.workflow_defaults.provider_request_timeout_seconds = 45
    payload.workflow_defaults.analysis_global_timeout_seconds = 180
    payload.workflow_defaults.queue_timeout_seconds = 90

    response = update_settings(
        payload=payload,
        settings_service=runtime.settings_service,
        readiness_service=None,
        provider_registry_service=cast(Any, runtime.provider_registry_service),
        analysis_orchestrator_service=cast(Any, runtime.analysis_orchestrator_service),
        task_service=cast(Any, runtime.task_service),
        language="zh-CN",
    )

    assert response.data.workflow_defaults.provider_request_timeout_seconds == 45
    assert timeout_updates == {"provider": 45.0, "analysis": 180, "queue": 90}

    reset_response = reset_settings(
        settings_service=runtime.settings_service,
        readiness_service=None,
        provider_registry_service=cast(Any, runtime.provider_registry_service),
        analysis_orchestrator_service=cast(Any, runtime.analysis_orchestrator_service),
        task_service=cast(Any, runtime.task_service),
    )

    assert reset_response.data.workflow_defaults.provider_request_timeout_seconds == 1800
    assert timeout_updates == {"provider": 1800.0, "analysis": 7200, "queue": 60}


def _run_body_limiter(
    content_length: bytes, body: bytes, *, max_bytes: int = 4
) -> tuple[list[bytes], list[MutableMapping[str, Any]]]:
    received_bodies: list[bytes] = []
    sent: list[MutableMapping[str, Any]] = []
    messages = [{"type": "http.request", "body": body, "more_body": False}]

    async def downstream(_scope: object, receive: Receive, send: Send) -> None:
        received_bodies.append((await receive())["body"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok", "more_body": False})

    async def receive() -> Message:
        return messages.pop(0)

    async def send(message: Message) -> None:
        sent.append(message)

    middleware = MaxBodySizeMiddleware(downstream, max_bytes=max_bytes)
    asyncio.run(
        middleware(
            {"type": "http", "method": "POST", "headers": [(b"content-length", content_length)]},
            receive,
            send,
        )
    )
    return received_bodies, sent


def test_max_body_size_checks_actual_body_even_when_content_length_is_small() -> None:
    received_bodies, sent = _run_body_limiter(b"0", b"oversized")

    assert received_bodies == []
    assert sent[0]["status"] == 413


def test_max_body_size_rejects_negative_content_length() -> None:
    received_bodies, sent = _run_body_limiter(b"-1", b"ok")

    assert received_bodies == []
    assert sent[0]["status"] == 400


def test_max_body_size_replays_a_valid_write_body() -> None:
    received_bodies, sent = _run_body_limiter(b"2", b"ok")

    assert received_bodies == [b"ok"]
    assert sent[0]["status"] == 200


def test_max_body_size_delegates_receive_after_replaying_the_body() -> None:
    """回放 body 后必须等真实 receive；合成 disconnect 会让 StreamingResponse 立即取消。"""
    gate = asyncio.Event()
    sent: list[Message] = []

    async def run() -> None:
        first = True

        async def receive() -> Message:
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": b"ok", "more_body": False}
            await gate.wait()
            return {"type": "http.disconnect"}

        async def downstream(_scope: Scope, receive: Receive, send: Send) -> None:
            assert (await receive())["body"] == b"ok"

            async def read_next() -> Message:
                return await receive()

            pending: asyncio.Task[Message] = asyncio.create_task(read_next())
            await asyncio.sleep(0.05)
            assert not pending.done(), "middleware synthesized a disconnect after the cached body"
            gate.set()
            assert (await pending)["type"] == "http.disconnect"
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"", "more_body": False})

        async def send(message: Message) -> None:
            sent.append(message)

        middleware = MaxBodySizeMiddleware(downstream, max_bytes=1024)
        await asyncio.wait_for(
            middleware(
                {
                    "type": "http",
                    "method": "POST",
                    "headers": [(b"content-length", b"2")],
                },
                receive,
                send,
            ),
            timeout=2,
        )

    asyncio.run(run())
    assert sent[0]["status"] == 200


def test_max_body_size_does_not_cancel_a_streaming_response() -> None:
    """POST 的 SSE 通过 body 缓存中间件后仍要完整发出，而不是被伪造断连截断。"""
    gate = asyncio.Event()
    sent: list[Message] = []

    async def events() -> AsyncIterator[bytes]:
        yield b"data: one\n\n"
        await asyncio.sleep(0)
        yield b"data: two\n\n"
        await asyncio.sleep(0)
        yield b"data: three\n\n"

    async def run() -> None:
        first = True

        async def receive() -> Message:
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": b"ok", "more_body": False}
            await gate.wait()
            return {"type": "http.disconnect"}

        async def downstream(scope: Scope, receive: Receive, send: Send) -> None:
            await StreamingResponse(events(), media_type="text/event-stream")(scope, receive, send)

        async def send(message: Message) -> None:
            sent.append(message)

        middleware = MaxBodySizeMiddleware(downstream, max_bytes=1024)
        await asyncio.wait_for(
            middleware(
                {
                    "type": "http",
                    "method": "POST",
                    "headers": [(b"content-length", b"2")],
                },
                receive,
                send,
            ),
            timeout=2,
        )

    asyncio.run(run())
    body = b"".join(
        cast(bytes, message.get("body", b""))
        for message in sent
        if message["type"] == "http.response.body"
    )
    assert b"data: one" in body
    assert b"data: three" in body


def test_market_route_rejects_an_invalid_symbol_before_requesting_live_data() -> None:
    market_service = Mock()

    with pytest.raises(HTTPException) as exc_info:
        get_symbol_chart("btc/usdt", market_service=market_service)

    error = exc_info.value
    assert getattr(error, "status_code", None) == 422
    assert getattr(error, "detail", {}).get("error") == "invalid_symbol"
    market_service.get_chart_window.assert_not_called()


def test_validation_input_redacts_sensitive_fields_and_bounds_long_values() -> None:
    sanitized = _sanitize_validation_input(
        {
            "api_key": "deepseek-secret-value",
            "nested": {"access_token": "local-token-value", "safe": "visible"},
            "max_tokens": "16384",
            "notes": "x" * 513,
        }
    )

    assert sanitized["api_key"] == "[redacted]"
    assert sanitized["nested"]["access_token"] == "[redacted]"
    assert sanitized["nested"]["safe"] == "visible"
    assert sanitized["max_tokens"] == "16384"
    assert sanitized["notes"].endswith("...[truncated]")


def test_watchlist_capacity_is_enforced_inside_the_storage_write_operation(tmp_path: Path) -> None:
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()

    for index in range(50):
        assert storage.upsert_watchlist_symbol(f"ASSET{index}", max_entries=50)

    assert not storage.upsert_watchlist_symbol("OVERFLOW", max_entries=50)
    assert storage.upsert_watchlist_symbol("ASSET0", max_entries=50)
    assert len(storage.list_watchlist_rows()) == 50
    storage.close()
