"""诊断脱敏、设置重置与非阻塞探测、任务取消阶段守卫与事件落盘顺序契约测试。"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock
from zipfile import ZipFile

import httpx
import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from prophex_gateway.api.routers.settings import clear_model_key, reset_settings, update_settings
from prophex_gateway.api.routers.tasks import create_task as create_task_route
from prophex_gateway.config import AppSettings
from prophex_gateway.models.settings import DeepSeekModelSettings, SettingsUpdateRequest
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.services.infra.event_bus import EventBus
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import TaskEventStorage
from prophex_gateway.services.infra.provider_registry_service import (
    PROBE_TIMEOUT,
    DeepSeekProviderClient,
)
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.system.diagnostics_export_service import DiagnosticsExportService
from prophex_gateway.services.system.readiness_service import ReadinessService
from prophex_gateway.services.task.task_service import TaskService


def _setup_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[AppSettings, LogService, SQLiteStorage, SettingsService]:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "hardening-contract-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    app_settings = AppSettings.load()
    log_service = LogService(app_settings.paths.log_file)
    log_service.initialize()
    storage = SQLiteStorage(app_settings.paths.database_file, log_service=log_service)
    storage.initialize()
    settings_service = SettingsService(storage, app_settings, log_service=log_service)
    settings_service.initialize()
    return app_settings, log_service, storage, settings_service


def test_diagnostics_export_redacts_unicode_paths_tokens_proxies_and_ipv6(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_settings, log_service, storage, settings_service = _setup_services(tmp_path, monkeypatch)
    try:
        current = settings_service.get()
        settings_service.update(
            SettingsUpdateRequest(
                model=DeepSeekModelSettings(
                    api_key=SecretStr("sk-super-secret-value"),
                    base_url="https:// custom.example.com:8443/v1?api_key=leak_me&token=tok_leak".replace(
                        " ", "user:pass@"
                    ),
                ),
                system=current.system,
                workflow_defaults=current.workflow_defaults,
                trading_profile=current.trading_profile,
                chat_model=current.chat_model,
            )
        )
        # LogService 以 ensure_ascii=True 写入中文路径（磁盘上是 \u5f20\u4e09），并含非字符串标量上下文。
        log_service.warning(
            "gateway.test",
            r"Failed opening C:\Users\张三\AppData\Local\Prophex\prophex.db during /api/v1/tasks "
            "via proxy=http://alice:proxysecret@192.168.1.50:7890 from 2001:db8::1 "
            "Authorization: Bearer jwt-secret-123 X-Prophex-Token=local-tok-999 sk-inlinekey12345",
            restart_count=2,
            healthy=False,
            win_path="C:/Users/张三/secret/file.txt",
            ignored_none=None,
        )
        stdout_path = app_settings.paths.state_dir / "gateway-stdout.log"
        stdout_path.write_text(
            "Uvicorn listening on fe80::1 and D:\\Prophex\\serve.py?token=stdout_secret\n",
            encoding="utf-8",
        )

        entries = log_service.list_recent(limit=5)
        latest = entries[-1]
        assert latest.context["restart_count"] == "2"
        assert latest.context["healthy"] == "False"
        assert "ignored_none" not in latest.context

        exporter = DiagnosticsExportService(app_settings, settings_service, log_service)
        exported = exporter.export_bundle(
            started_at=datetime(2026, 11, 26, 13, 11, 20, tzinfo=timezone.utc),
            migration_state=storage.get_migration_state(),
        )

        with ZipFile(exported.file_path) as archive:
            log_text = archive.read("gateway.log").decode("utf-8")
            stdout_text = archive.read("gateway-stdout.log").decode("utf-8")
            settings_payload = json.loads(archive.read("settings.json").decode("utf-8"))

        for secret in (
            "张三",
            "proxysecret",
            "192.168.1.50",
            "2001:db8::1",
            "jwt-secret-123",
            "local-tok-999",
            "sk-inlinekey12345",
        ):
            assert secret not in log_text, f"{secret} leaked into gateway.log"
        # 路径后的业务文本与路由不得被贪婪正则吞掉。
        assert "during /api/v1/tasks" in log_text
        assert "fe80::1" not in stdout_text
        assert "stdout_secret" not in stdout_text
        assert settings_payload["model"]["base_url"] == "https://custom.example.com:8443"
        assert "leak_me" not in json.dumps(settings_payload)
        assert "tok_leak" not in json.dumps(settings_payload)
    finally:
        log_service.close()
        storage.close()


def test_provider_probes_use_short_probe_timeout_and_empty_models_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "probe-timeout-token")
    recorded_timeouts: list[object] = []

    def transport_handler(request: httpx.Request) -> httpx.Response:
        recorded_timeouts.append(request.extensions.get("timeout"))
        return httpx.Response(402, json={"error": "insufficient_balance"}, request=request)

    registry = DeepSeekProviderClient(
        AppSettings.load(),
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(transport_handler)),
    )
    try:
        result = registry.test_connection(DeepSeekModelSettings(api_key=SecretStr("sk-test")))
        assert result.runtime_status == "failed"
        assert result.error_message == "http_402"
        assert result.available_models == []
        assert recorded_timeouts
        timeout_ext = cast(dict[str, float], recorded_timeouts[0])
        assert timeout_ext["read"] == PROBE_TIMEOUT.read
        assert timeout_ext["connect"] == PROBE_TIMEOUT.connect
    finally:
        registry.shutdown()


def test_reset_clears_key_even_when_env_deepseek_key_is_present(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-from-environment")
    monkeypatch.setenv("PROPHEX_DEEPSEEK_API_KEY", "sk-from-prophex-env")
    app_settings, log_service, storage, settings_service = _setup_services(tmp_path, monkeypatch)
    try:
        # 首启空库从环境变量引导密钥
        assert settings_service.get().model.api_key_present is True

        reset_data = settings_service.reset()
        assert reset_data.model.api_key_present is False
        assert reset_data.model.runtime_status == "pending"
        assert settings_service.get_model().api_key is None

        # 重启后库里已是非空设置行，不得再从环境变量偷偷塞回密钥
        restarted = SettingsService(storage, app_settings, log_service=log_service)
        restarted.initialize()
        assert restarted.get().model.api_key_present is False
    finally:
        log_service.close()
        storage.close()


def test_non_model_settings_put_and_clear_key_do_not_trigger_network_probes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_settings, log_service, storage, settings_service = _setup_services(tmp_path, monkeypatch)
    try:
        provider: Any = Mock()
        market: Any = Mock()
        readiness = ReadinessService(app_settings, settings_service, provider, market, log_service)
        runtime = SimpleNamespace(
            settings=app_settings,
            settings_service=cast(Any, settings_service),
            readiness_service=cast(Any, readiness),
            provider_registry_service=SimpleNamespace(update_request_timeout=lambda _v: None),
            analysis_orchestrator_service=SimpleNamespace(set_global_timeout=lambda _v: None),
            task_service=SimpleNamespace(update_queue_timeout=lambda _v: None),
        )

        # 仅修改语言与单笔风险（未改模型调用签名）：不得触发 Binance 或 DeepSeek 网络探测
        current = settings_service.get()
        payload = SettingsUpdateRequest(
            model=current.model,
            system=current.system.model_copy(update={"language": "en-US"}),
            workflow_defaults=current.workflow_defaults,
            trading_profile=current.trading_profile.model_copy(
                update={"risk_per_trade_percent": "2.5"}
            ),
            chat_model=current.chat_model,
        )
        saved = update_settings(
            payload=payload,
            settings_service=cast(Any, settings_service),
            readiness_service=cast(Any, readiness),
            provider_registry_service=cast(Any, runtime.provider_registry_service),
            analysis_orchestrator_service=cast(Any, runtime.analysis_orchestrator_service),
            task_service=cast(Any, runtime.task_service),
            language="en-US",
        )
        assert saved.data.system.language == "en-US"
        provider.list_models.assert_not_called()
        market.refresh_readiness.assert_not_called()

        # 清除密钥与重置设置：立即更新内存就绪态为未配置，不触发外部网络探测
        cleared = clear_model_key(
            settings_service=cast(Any, settings_service),
            readiness_service=cast(Any, readiness),
            language="zh-CN",
        )
        assert cleared.runtime.runtime_status == "pending"
        assert cleared.runtime.error_message is None
        provider.list_models.assert_not_called()
        market.refresh_readiness.assert_not_called()

        after_reset = reset_settings(
            settings_service=cast(Any, settings_service),
            readiness_service=cast(Any, readiness),
            provider_registry_service=cast(Any, runtime.provider_registry_service),
            analysis_orchestrator_service=cast(Any, runtime.analysis_orchestrator_service),
            task_service=cast(Any, runtime.task_service),
        )
        assert after_reset.data.model.api_key_present is False
        provider.list_models.assert_not_called()
        market.refresh_readiness.assert_not_called()
    finally:
        log_service.close()
        storage.close()


def test_create_task_preserves_specific_analysis_blocker_detail() -> None:
    task_service = Mock()
    task_service.find_active_task_for_symbol.return_value = None
    readiness = SimpleNamespace(
        analysis_blocker=lambda _lang: (
            "deepseek_model_not_ready",
            "DeepSeek 连接不可用（http_402）。",
        )
    )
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
            readiness_service=cast(Any, readiness),
            language="zh-CN",
        )

    detail = cast(dict[str, Any], exc_info.value.detail)
    assert exc_info.value.status_code == 409
    assert detail["error"] == "deepseek_model_not_ready"
    assert "http_402" in detail["message"]


def test_cancelled_task_ignores_late_stage_events_and_event_bus_writes_storage_first() -> None:
    failing_storage = Mock(spec=TaskEventStorage)
    failing_storage.list_runtime_task_events.return_value = []
    failing_storage.append_runtime_task_event.side_effect = sqlite3.OperationalError("disk full")
    bus_with_failing_storage = EventBus(storage=failing_storage)
    with pytest.raises(sqlite3.OperationalError):
        bus_with_failing_storage.append("task_1", "session_1", "stage_started", {"step": 1})
    assert bus_with_failing_storage.get_events_after_seq("task_1", 0) == []
    assert bus_with_failing_storage.stats()["total_events"] == 0

    bus = EventBus()
    service = TaskService(bus, monitor_interval_seconds=60)
    try:
        created = service.create_task(
            TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=[]))
        )
        service.cancel_task(created.task_id)
        events_before = len(bus.get_events_after_seq(created.task_id, 0))

        service.record_stage_event(
            created.task_id,
            "Technical",
            "stage_completed",
            {"persona": "Technical"},
            completed_stages=1,
            total_stages=3,
        )

        task = service.get_task(created.task_id)
        assert task.active_stage == "cancelling"
        assert len(bus.get_events_after_seq(created.task_id, 0)) == events_before
    finally:
        service.shutdown()


def test_task_service_tracks_concurrent_wave_active_labels() -> None:
    bus = EventBus()
    service = TaskService(bus, monitor_interval_seconds=60)
    try:
        created = service.create_task(
            TaskCreateRequest(
                symbol="ETHUSDT",
                workflow=WorkflowConfig(core_steps=["technical", "sentiment"]),
            )
        )
        service.record_stage_event(
            created.task_id,
            "technical",
            "stage_started",
            {"stage_id": "technical"},
            total_stages=6,
            current_index=3,
            current_label="technical",
        )
        service.record_stage_event(
            created.task_id,
            "sentiment",
            "stage_started",
            {"stage_id": "sentiment"},
            total_stages=6,
            current_index=4,
            current_label="sentiment",
            concurrent=True,
        )
        mid = service.get_task(created.task_id)
        assert mid.stage_progress.active_labels == ["technical", "sentiment"]

        service.record_stage_event(
            created.task_id,
            "technical",
            "stage_completed",
            {"stage_id": "technical"},
            completed_stages=3,
            total_stages=6,
            current_index=3,
            current_label="technical",
        )
        after_first = service.get_task(created.task_id)
        assert after_first.stage_progress.active_labels == ["sentiment"]
        assert after_first.stage_progress.current_label == "sentiment"

        service.complete_execution(created.task_id, "rpt_eth_1")
        done = service.get_task(created.task_id)
        assert done.stage_progress.active_labels == []
    finally:
        service.shutdown()
