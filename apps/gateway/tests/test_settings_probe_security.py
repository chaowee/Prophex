from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from prophex_gateway.app import create_app
from prophex_gateway.config import AppSettings
from prophex_gateway.models.settings import DeepSeekModelSettings, SettingsUpdateRequest
from prophex_gateway.services.infra.provider_catalog import normalize_base_url
from prophex_gateway.services.infra.provider_registry_service import ProviderCheckResult
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.settings.settings_payload import model_invocation_signature
from prophex_gateway.services.settings.settings_service import (
    BaseUrlChangedRequiresKeyError,
    SettingsService,
)


def _load_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> AppSettings:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "probe-security-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    return AppSettings.load()


def test_normalize_base_url_rejects_empty_host_http_url() -> None:
    with pytest.raises(ValueError, match="base_url_must_use_https_in_non_loopback"):
        normalize_base_url("http:///v1")


def test_changing_base_url_without_supplying_new_api_key_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_settings = _load_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    service = SettingsService(storage, app_settings)
    service.initialize()

    initial = service.get()
    save_key_payload = initial.model_dump(mode="json")
    save_key_payload["model"]["api_key"] = "sk-secret-bound-to-deepseek"
    service.update(SettingsUpdateRequest.model_validate(save_key_payload))

    attempt_payload = service.get().model_dump(mode="json")
    attempt_payload["model"]["base_url"] = "https://other-endpoint.example/v1"
    attempt_payload["model"]["api_key"] = None
    with pytest.raises(BaseUrlChangedRequiresKeyError):
        service.update(SettingsUpdateRequest.model_validate(attempt_payload))

    preserved_key = service.get_model().api_key
    assert service.get_model().base_url == "https://api.deepseek.com"
    assert preserved_key is not None
    assert preserved_key.get_secret_value() == "sk-secret-bound-to-deepseek"

    valid_change = service.get().model_dump(mode="json")
    valid_change["model"]["base_url"] = "https://other-endpoint.example/v1"
    valid_change["model"]["api_key"] = "sk-fresh-endpoint-key"
    service.update(SettingsUpdateRequest.model_validate(valid_change))
    fresh_key = service.get_model().api_key
    assert service.get_model().base_url == "https://other-endpoint.example/v1"
    assert fresh_key is not None
    assert fresh_key.get_secret_value() == "sk-fresh-endpoint-key"
    storage.close()


def test_record_model_probe_cas_does_not_overwrite_concurrent_settings_or_resurrect_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_settings = _load_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    service = SettingsService(storage, app_settings)
    service.initialize()

    payload = service.get().model_dump(mode="json")
    payload["model"]["api_key"] = "sk-initial"
    service.update(SettingsUpdateRequest.model_validate(payload))

    stale_model = service.get_model()
    stale_signature = model_invocation_signature(stale_model)

    service.clear_model_key()
    next_payload = service.get().model_dump(mode="json")
    next_payload["model"]["thinking_level"] = "off"
    service.update(SettingsUpdateRequest.model_validate(next_payload))

    after_stale_probe = service.record_model_probe(
        stale_signature,
        runtime_status="connected",
        available_models=["deepseek-flash", "deepseek-v4-pro"],
        last_checked_at=datetime.now(UTC),
    )
    assert stale_model.api_key is not None
    assert after_stale_probe.api_key is None
    assert after_stale_probe.thinking_level == "off"
    assert after_stale_probe.runtime_status == "pending"
    storage.close()


def test_candidate_probe_and_graceful_shutdown_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _load_settings(monkeypatch, tmp_path)
    headers = {"X-Prophex-Token": "probe-security-token"}
    shutdown_triggered: list[bool] = []

    app = create_app()

    with TestClient(app, base_url="http://127.0.0.1:18432") as client:
        runtime = cast(Any, client.app).state.runtime
        runtime.set_server_exit_trigger(lambda: shutdown_triggered.append(True))
        seen_models: list[DeepSeekModelSettings] = []

        def fake_test_connection(
            model: DeepSeekModelSettings, **_kwargs: object
        ) -> ProviderCheckResult:
            seen_models.append(model)
            return ProviderCheckResult(
                runtime_status="connected",
                available_models=["deepseek-flash", "deepseek-v4-pro"],
            )

        monkeypatch.setattr(
            runtime.provider_registry_service, "test_connection", fake_test_connection
        )

        probe_resp = client.post(
            "/api/v1/settings/model/test",
            headers=headers,
            json={
                "base_url": "https://candidate.example/v1",
                "api_key": "sk-ephemeral",
                "model": "deepseek-v4-pro",
            },
        )
        assert probe_resp.status_code == 200
        assert len(seen_models) == 1
        assert seen_models[0].base_url == "https://candidate.example/v1"
        assert seen_models[0].api_key == SecretStr("sk-ephemeral")

        stored_after_probe = client.get("/api/v1/settings", headers=headers).json()["data"]["model"]
        assert stored_after_probe["base_url"] == "https://api.deepseek.com"
        assert stored_after_probe["api_key_present"] is False

        unauth_stop = client.post("/api/v1/system/shutdown")
        assert unauth_stop.status_code == 401
        assert shutdown_triggered == []

        auth_stop = client.post("/api/v1/system/shutdown", headers=headers)
        assert auth_stop.status_code == 200
        assert auth_stop.json() == {"ok": True, "accepted": True}
        assert shutdown_triggered == [True]
