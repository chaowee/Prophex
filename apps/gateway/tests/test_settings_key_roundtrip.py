"""保存的 DeepSeek 密钥必须活过一次重启。

`models/settings.py` 的 `api_key` 序列化器是**响应面**的兜底：任何非 None 都写成掩码。
`SettingsService._persist` 过去把落库也走同一份 dump，于是刚加密好的密文在写盘那一刻被抹成
`"********"`——下次启动读回来是掩码，`_normalize_model` 认成"没配密钥"，用户在设置页保存的密钥
静默消失，而 `upsert_settings_payload` 那边日志写的是"Settings persisted"。

两条用例一个钉结果、一个钉机制：只钉结果的话，将来任何"顺手把掩码写回内存"的改动也能让它绿。
"""

import base64
from pathlib import Path

import pytest
from pydantic import SecretStr

from prophex_gateway.config import AppSettings
from prophex_gateway.models.settings import DeepSeekModelSettings, SettingsUpdateRequest
from prophex_gateway.services.infra.encryption import (
    decrypt_api_key,
    is_encrypted_format,
)
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.settings.settings_service import SettingsService

_SENTINEL = "sk-roundtrip-secret-0123456789"
_SENTINEL_B = "sk-roundtrip-secret-9876543210"
_ENCRYPTION_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="


def _service(storage: SQLiteStorage, app_settings: AppSettings) -> SettingsService:
    service = SettingsService(storage, app_settings, log_service=None)
    service.initialize()
    return service


def _save_model(service: SettingsService, model: DeepSeekModelSettings) -> None:
    current = service.get()
    service.update(
        SettingsUpdateRequest(
            model=model,
            system=current.system,
            workflow_defaults=current.workflow_defaults,
            trading_profile=current.trading_profile,
            chat_model=current.chat_model,
        )
    )


@pytest.fixture
def gateway_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[SQLiteStorage, AppSettings]:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", _ENCRYPTION_KEY)
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "roundtrip-local-token")
    app_settings = AppSettings.load()
    log_service = LogService(app_settings.paths.log_file)
    log_service.initialize()
    storage = SQLiteStorage(app_settings.paths.database_file, log_service=log_service)
    storage.initialize()
    return storage, app_settings


def _stored_api_key(app_settings: AppSettings) -> object:
    import json
    import sqlite3

    connection = sqlite3.connect(app_settings.paths.database_file)
    try:
        payload = connection.execute(
            "SELECT payload_json FROM settings WHERE settings_key = 'global'"
        ).fetchone()[0]
    finally:
        connection.close()
    return json.loads(payload)["model"]["api_key"]


def test_a_saved_key_survives_a_restart(gateway_state: tuple[SQLiteStorage, AppSettings]) -> None:
    storage, app_settings = gateway_state
    service = _service(storage, app_settings)
    _save_model(service, DeepSeekModelSettings(api_key=SecretStr(_SENTINEL)))
    assert service.get_model().api_key_present is True

    restarted = _service(storage, app_settings)
    model = restarted.get_model()
    assert model.api_key_present is True, "保存成功的密钥在重启后必须还在，而不是静默变成未配置"
    assert model.api_key is not None and model.api_key.get_secret_value() == _SENTINEL


def test_the_persisted_payload_holds_ciphertext_not_the_mask(
    gateway_state: tuple[SQLiteStorage, AppSettings],
) -> None:
    storage, app_settings = gateway_state
    _save_model(
        _service(storage, app_settings),
        DeepSeekModelSettings(api_key=SecretStr(_SENTINEL)),
    )

    stored = _stored_api_key(app_settings)
    assert stored != "********", "落库的那一份不能是响应面的掩码——掩码不是密文，重启后解不出来"
    assert isinstance(stored, str) and is_encrypted_format(stored)
    assert _SENTINEL not in repr(stored)


@pytest.fixture
def file_key_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[SQLiteStorage, AppSettings, Path]:
    """key 走**文件**而不是 env 的运行形态：只有文件能被运行期换掉。"""
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("PROPHEX_ENCRYPTION_KEY", raising=False)
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "roundtrip-local-token")
    app_settings = AppSettings.load()
    log_service = LogService(app_settings.paths.log_file)
    log_service.initialize()
    storage = SQLiteStorage(app_settings.paths.database_file, log_service=log_service)
    storage.initialize()
    return storage, app_settings, app_settings.paths.state_dir / "encryption.key"


def test_a_swapped_key_file_is_used_by_the_next_persist(
    file_key_state: tuple[SQLiteStorage, AppSettings, Path],
) -> None:
    """key 文件是外部事实：换掉它之后，下一次持久化必须用新钥——进程内不许缓存旧钥。"""
    storage, app_settings, key_file = file_key_state
    service = _service(storage, app_settings)
    _save_model(service, DeepSeekModelSettings(api_key=SecretStr(_SENTINEL)))
    stored_a = _stored_api_key(app_settings)
    assert isinstance(stored_a, str) and is_encrypted_format(stored_a)

    key_b = base64.b64encode(b"B" * 32).decode()
    key_file.write_text(key_b)
    _save_model(service, DeepSeekModelSettings(api_key=SecretStr(_SENTINEL_B)))

    stored_b = _stored_api_key(app_settings)
    assert isinstance(stored_b, str) and is_encrypted_format(stored_b)
    assert decrypt_api_key(base64.b64decode(key_b), stored_b, None) == _SENTINEL_B, (
        "换钥后的持久化必须用新钥加密"
    )
    restarted = _service(storage, app_settings)
    model = restarted.get_model()
    assert model.api_key is not None and model.api_key.get_secret_value() == _SENTINEL_B
