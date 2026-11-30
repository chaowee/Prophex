from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from prophex_gateway.config import AppSettings
from prophex_gateway.models.settings import SettingsUpdateRequest
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.settings.settings_service import SettingsService

_ENCRYPTION_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="


def _service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[SQLiteStorage, SettingsService]:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", _ENCRYPTION_KEY)
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "settings-atomicity-token")
    app_settings = AppSettings.load()
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    service = SettingsService(storage, app_settings)
    service.initialize()
    return storage, service


def _update_request(service: SettingsService, language: str) -> SettingsUpdateRequest:
    current = service.get()
    return SettingsUpdateRequest(
        model=current.model,
        system=current.system.model_copy(update={"language": language}),
        workflow_defaults=current.workflow_defaults,
        trading_profile=current.trading_profile,
        chat_model=current.chat_model,
    )


def test_failed_update_keeps_memory_and_disk_on_the_previous_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage, service = _service(tmp_path, monkeypatch)
    before = service.get().system.language
    stored_before = storage.get_settings_payload("global")
    try:
        monkeypatch.setattr(
            storage,
            "upsert_settings_payload",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(sqlite3.OperationalError("disk full")),
        )
        with pytest.raises(sqlite3.OperationalError):
            service.update(_update_request(service, "en-US"))

        assert service.get().system.language == before
        assert storage.get_settings_payload("global") == stored_before
    finally:
        storage.close()


def test_failed_reset_does_not_clear_the_saved_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage, service = _service(tmp_path, monkeypatch)
    before = service.get()
    try:
        monkeypatch.setattr(
            storage,
            "upsert_settings_payload",
            lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("read only")),
        )
        with pytest.raises(OSError):
            service.reset()

        assert service.get().system.language == before.system.language
        assert service.get().trading_profile == before.trading_profile
    finally:
        storage.close()


def test_reset_restores_defaults_but_keeps_the_saved_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """重置把参数全回默认，唯独语言保持当前值——界面语言不是被重置的配置，
    一次确认不该把整个界面换成另一种语言。"""
    storage, service = _service(tmp_path, monkeypatch)
    try:
        request = _update_request(service, "en-US")
        request = request.model_copy(
            update={
                "trading_profile": request.trading_profile.model_copy(
                    update={"risk_per_trade_percent": "2"}
                ),
                "workflow_defaults": request.workflow_defaults.model_copy(
                    update={"queue_timeout_seconds": 120}
                ),
            }
        )
        service.update(request)
        assert service.get().system.language == "en-US"

        service.reset()

        settings = service.get()
        assert settings.system.language == "en-US", "语言保持当前值"
        assert settings.trading_profile.risk_per_trade_percent == "5", "风险回默认"
        assert settings.workflow_defaults.queue_timeout_seconds == 60, "排队超时回默认"
    finally:
        storage.close()


def test_payload_with_known_sections_but_no_model_is_not_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", _ENCRYPTION_KEY)
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "settings-atomicity-token")
    app_settings = AppSettings.load()
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    payload = json.dumps({"system": {"language": "en-US"}}, ensure_ascii=False)
    storage.upsert_settings_payload("global", payload)
    try:
        service = SettingsService(storage, app_settings)
        service.initialize()

        assert service.get().capabilities.settings_payload_unrecoverable is True
        assert storage.get_settings_payload("global") == payload
    finally:
        storage.close()
