"""DeepSeek 连通性状态必须来自最近一次真实探测，而不是存下来的标志位。

背景：侧栏曾把一个月前的成功探测当作当前可用性（`runtime_status == "connected"`
且 `last_checked_at` 非空即判 ok），导致"未配置/已失效"的密钥仍显示为「DeepSeek 可用」，
且分析准入同样被该陈旧标志位放行。这些用例锁定修复后的语义。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from pydantic import SecretStr

from prophex_gateway.config import AppSettings
from prophex_gateway.models.settings import DeepSeekModelSettings, SettingsUpdateRequest
from prophex_gateway.models.system import DiagnosticCheck
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.provider_registry_service import (
    ProviderCheckResult,
    ProviderRegistryError,
)
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.settings.settings_service import SettingsService
from prophex_gateway.services.system.readiness_service import ReadinessService

_STALE_CHECKED_AT = datetime(2026, 8, 13, 8, 58, 21, tzinfo=timezone.utc)


def _save_model(settings_service: SettingsService, model: DeepSeekModelSettings) -> None:
    current = settings_service.get()
    settings_service.update(
        SettingsUpdateRequest(
            model=model,
            system=current.system,
            workflow_defaults=current.workflow_defaults,
            trading_profile=current.trading_profile,
            chat_model=current.chat_model,
        )
    )


def _build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    api_key: SecretStr | None = None,
    # provider/market 是 Mock：Any 让 mypy 不解析其运行时属性
    # （.assert_not_called / .side_effect 等只存在于运行时）。
) -> tuple[ReadinessService, SettingsService, Any]:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "readiness-probe-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    app_settings = AppSettings.load()
    log_service = LogService(app_settings.paths.log_file)
    log_service.initialize()
    storage = SQLiteStorage(app_settings.paths.database_file, log_service=log_service)
    storage.initialize()
    settings_service = SettingsService(storage, app_settings, log_service=log_service)
    settings_service.initialize()
    if api_key is not None:
        _save_model(settings_service, DeepSeekModelSettings(api_key=api_key))

    # 显式 Any：Mock 的 .assert_not_called / .side_effect 等是运行时属性，
    # 静态类型系统无法表达；此处用 Any 让 mypy 不解析 Mock 属性。
    provider: Any = Mock()
    market: Any = Mock()
    market.analysis_ready.return_value = True
    service = ReadinessService(app_settings, settings_service, provider, market, log_service)
    return service, settings_service, provider


def _model_check(service: ReadinessService) -> DiagnosticCheck:
    return next(check for check in service.build_checks() if check.check_id == "deepseek_model")


def test_missing_key_is_attention_not_failure_without_calling_the_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, settings_service, provider = _build(tmp_path, monkeypatch)

    result = service.probe_model_connectivity()

    provider.list_models.assert_not_called()
    assert result.runtime_status == "failed"
    assert result.error_message == "api_key_missing"
    # 未配置不算故障：诊断给 attention/待配置，而不是 fail。
    check = _model_check(service)
    assert check.status == "attention"
    assert "缺少 API 密钥" in check.detail
    # 前端靠结构化 reason 认这一档，不再匹配上面那句中文原文（措辞一改就会静默失效）。
    assert check.reason == "api_key_missing"
    # 设置页同样显示「待配置」。
    assert settings_service.get_model().runtime_status == "pending"


def test_unprobed_state_is_attention_not_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, _settings_service, _provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-test")
    )

    check = _model_check(service)

    assert check.status == "attention"
    assert "尚未完成探测" in check.detail


def test_successful_probe_reports_ok_and_persists_connected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, settings_service, provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-test")
    )
    provider.list_models.return_value = ["deepseek-v4-flash"]

    result = service.probe_model_connectivity()

    assert result.runtime_status == "connected"
    check = _model_check(service)
    assert check.status == "ok"
    assert "连接正常" in check.detail
    # 文案不再声称"真实调用探测"——监测走的是零 token 的 GET /models。
    assert "真实调用" not in check.detail
    assert settings_service.get_model().runtime_status == "connected"


def test_probe_failure_reports_the_provider_error_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """已配置但探测失败是真故障，保持 fail（另一半）。"""
    service, settings_service, provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-test")
    )
    provider.list_models.side_effect = ProviderRegistryError("http_401")

    result = service.probe_model_connectivity()

    assert result.error_message == "http_401"
    check = _model_check(service)
    assert check.status == "fail"
    assert "http_401" in check.detail
    assert settings_service.get_model().runtime_status == "failed"


def test_stale_connected_flag_cannot_override_a_failing_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """回归：一个月的成功探测曾让状态一直显示为可用，且放行分析准入。"""
    service, settings_service, provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-test")
    )
    _save_model(
        settings_service,
        DeepSeekModelSettings(
            api_key=SecretStr("sk-test"),
            runtime_status="connected",
            last_checked_at=_STALE_CHECKED_AT,
        ),
    )
    provider.list_models.side_effect = ProviderRegistryError("network_error")

    service.probe_model_connectivity()

    check = _model_check(service)
    assert check.status == "fail", "陈旧标志位不得把失败的探测结果盖成 ok"
    assert settings_service.get_model().runtime_status == "failed"
    blocker = service.analysis_blocker()
    assert blocker is not None and blocker[0] == "deepseek_model_not_ready"


def test_analysis_blocker_clears_when_probe_and_market_are_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, _settings_service, provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-test")
    )
    provider.list_models.return_value = ["deepseek-v4-flash"]

    service.probe_model_connectivity()

    assert service.analysis_blocker() is None


def test_analysis_blocker_blocks_until_first_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, _settings_service, _provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-test")
    )

    blocker = service.analysis_blocker()

    assert blocker is not None
    assert blocker[0] == "deepseek_model_not_ready"


def test_analysis_blocker_blocks_on_a_stale_connected_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """密钥即使曾经成功，只要此刻连不上就不能启动分析。"""
    service, settings_service, provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-test")
    )
    _save_model(
        settings_service,
        DeepSeekModelSettings(
            api_key=SecretStr("sk-test"),
            runtime_status="connected",
            last_checked_at=_STALE_CHECKED_AT,
        ),
    )
    provider.list_models.side_effect = ProviderRegistryError("request_timeout")

    service.probe_model_connectivity()

    blocker = service.analysis_blocker()
    assert blocker is not None
    assert "request_timeout" in blocker[1]


def test_probe_is_not_persisted_when_the_status_is_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """心跳每 30s 探测一次，状态未变时不应反复写库。"""
    service, settings_service, provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-test")
    )
    provider.list_models.return_value = ["deepseek-v4-flash"]
    service.probe_model_connectivity()
    before = settings_service.get_model().last_checked_at

    service.probe_model_connectivity()

    assert settings_service.get_model().last_checked_at == before


def test_a_changed_model_list_is_persisted_even_when_the_status_is_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`/models` 是可用性权威：清单变了就必须落盘，不能只在状态/错误码变化时才更新。"""
    service, settings_service, provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-test")
    )
    provider.list_models.return_value = ["deepseek-flash"]
    service.probe_model_connectivity()
    assert settings_service.get_model().available_models == ["deepseek-flash"]

    provider.list_models.return_value = ["deepseek-v4-pro"]
    service.probe_model_connectivity()

    model = settings_service.get_model()
    assert model.runtime_status == "connected"
    assert model.available_models == ["deepseek-v4-pro"]


def test_an_empty_catalogue_does_not_overwrite_the_previous_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, settings_service, provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-test")
    )
    provider.list_models.return_value = ["deepseek-flash"]
    service.refresh_model_models()
    assert settings_service.get_model().available_models == ["deepseek-flash"]

    provider.list_models.return_value = []
    refreshed = service.refresh_model_models()

    assert refreshed.available_models == ["deepseek-flash"], "空清单不能把上次成功清单清掉"
    assert refreshed.error_message == "model_list_empty"


def test_stale_timestamp_alone_does_not_expire_a_live_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """反向约束：探测成功就是成功——本设计不做有效期，不因时间流逝而自行降级。"""
    service, settings_service, provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-test")
    )
    _save_model(
        settings_service,
        DeepSeekModelSettings(
            api_key=SecretStr("sk-test"),
            runtime_status="connected",
            last_checked_at=datetime.now(timezone.utc) - timedelta(days=30),
        ),
    )
    provider.list_models.return_value = ["deepseek-v4-flash"]

    service.probe_model_connectivity()

    assert _model_check(service).status == "ok"


def test_inference_failure_stays_sticky_across_models_heartbeat_until_cleared(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, settings_service, provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-insufficient-balance")
    )
    provider.test_connection.return_value = ProviderCheckResult("failed", [], "http_402")
    provider.list_models.return_value = ["deepseek-flash"]

    probed = service.probe_model()
    assert probed.runtime_status == "failed"
    assert probed.error_message == "http_402"

    # 30s 心跳的 GET /models 返回 200，不得把同一签名的推理失败冲回 connected。
    beat = service.probe_model_connectivity()
    assert beat.runtime_status == "failed"
    assert beat.error_message == "http_402"
    assert settings_service.get_model().runtime_status == "failed"
    assert _model_check(service).status == "fail"
    blocker = service.analysis_blocker()
    assert blocker is not None and "http_402" in blocker[1]

    # 充值后重新执行真实连接测试通过，粘滞失败解除。
    provider.test_connection.return_value = ProviderCheckResult(
        "connected", ["deepseek-flash"], None
    )
    recovered = service.probe_model()
    assert recovered.runtime_status == "connected"
    assert service.probe_model_connectivity().runtime_status == "connected"


def test_catalogue_with_zero_supported_models_fails_without_fabricating_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, settings_service, provider = _build(
        tmp_path, monkeypatch, api_key=SecretStr("sk-wrong-upstream")
    )
    provider.list_models.return_value = ["gpt-4o", "claude-sonnet"]

    refreshed = service.refresh_model_models()
    assert refreshed.runtime_status == "failed"
    assert refreshed.available_models == []
    assert refreshed.error_message == "no_supported_models"
    assert settings_service.available_models() == []
    assert settings_service.model_available("deepseek-flash") is False
