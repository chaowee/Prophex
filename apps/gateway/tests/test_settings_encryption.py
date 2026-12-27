from __future__ import annotations

import base64
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.services.infra import encryption as encryption_module
from prophex_gateway.services.infra.encryption import (
    ENCRYPTED_KEY_PREFIX,
    decrypt_api_key,
    encrypt_api_key,
    has_stored_deepseek_api_key,
    is_encrypted_format,
    load_encryption_key,
    resolve_encryption_key,
)
from prophex_gateway.services.settings.settings_payload import (
    looks_like_masked_key,
    resolve_api_key,
)


def _key() -> bytes:
    return bytes(range(32))


def test_encrypt_then_decrypt_roundtrip() -> None:
    key = _key()
    ciphertext = encrypt_api_key(key, "sk-proj-12345")
    assert ciphertext != "sk-proj-12345", "ciphertext must not equal plaintext"
    assert decrypt_api_key(key, ciphertext, None) == "sk-proj-12345", (
        "decryption round-trip must recover original plaintext"
    )


def test_decrypt_with_wrong_key_returns_empty_string() -> None:
    ciphertext = encrypt_api_key(_key(), "sk-proj-secret")
    assert decrypt_api_key(bytes(32), ciphertext, None) == "", (
        "wrong key must return empty string, not garbage"
    )


def test_decrypt_with_malformed_format_returns_input() -> None:
    # 非加密格式（未含三段 base64）直接原样返回
    assert decrypt_api_key(_key(), "plain-secret", None) == "plain-secret"


def test_decrypt_with_invalid_base64_is_not_treated_as_encrypted() -> None:
    # 三段但含非法 base64 → is_encrypted_format 判 False → 按明文原样返回
    assert decrypt_api_key(_key(), "not-base64:!!:xx", None) == "not-base64:!!:xx"
    assert is_encrypted_format("not-base64:!!:xx") is False


def test_decrypt_logs_crypto_failure() -> None:
    log_service = Mock()
    ciphertext = encrypt_api_key(_key(), "sk-proj-secret")
    decrypt_api_key(bytes(32), ciphertext, log_service)
    log_service.warning.assert_called()


def test_is_encrypted_format_boundaries() -> None:
    import base64

    assert is_encrypted_format("abc:def:ghi") is False  # 非法 base64
    assert is_encrypted_format("abc:def") is False  # 两段
    assert is_encrypted_format("abc:def:ghi:jkl") is False  # 四段
    assert is_encrypted_format("prod:team:1234") is False  # 合法 base64 但长度非 AES-GCM
    assert decrypt_api_key(_key(), "prod:team:1234", None) == "prod:team:1234"
    key = _key()
    encrypted = encrypt_api_key(key, "sk-1")
    assert encrypted.startswith(ENCRYPTED_KEY_PREFIX)
    assert is_encrypted_format(encrypted) is True
    # 兼容历史无前缀三段密文（12B nonce + 16B tag + >=1B ct）
    legacy_unprefixed = encrypted.removeprefix(ENCRYPTED_KEY_PREFIX)
    assert is_encrypted_format(legacy_unprefixed) is True
    assert decrypt_api_key(key, legacy_unprefixed, None) == "sk-1"
    short_nonce = f"{base64.b64encode(b'short').decode()}:{base64.b64encode(b'0' * 16).decode()}:{base64.b64encode(b'x').decode()}"
    assert is_encrypted_format(short_nonce) is False
    assert is_encrypted_format(f"{ENCRYPTED_KEY_PREFIX}{short_nonce}") is False


def test_load_encryption_key_rejects_empty_or_invalid_utf8_key_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PROPHEX_ENCRYPTION_KEY", raising=False)
    key_file = tmp_path / "encryption.key"
    key_file.write_text("   \n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="empty"):
        load_encryption_key(tmp_path)

    key_file.write_bytes(b"\xff\xfe\xfd")
    with pytest.raises(RuntimeError, match="UTF-8"):
        load_encryption_key(tmp_path)


def test_load_encryption_key_reports_permission_error_honestly_instead_of_invalid_utf8(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PROPHEX_ENCRYPTION_KEY", raising=False)
    key_file = tmp_path / "encryption.key"
    key_file.write_text(base64.b64encode(_key()).decode(), encoding="utf-8")

    def deny_read(self: Path, *_args: object, **_kwargs: object) -> str:
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(Path, "read_text", deny_read)
    monkeypatch.setattr(encryption_module, "ensure_owner_can_replace", lambda _path: False)

    with pytest.raises(RuntimeError, match="Failed to read encryption.key") as exc_info:
        load_encryption_key(tmp_path)
    assert "UTF-8" not in str(exc_info.value)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 坏 ACL 自愈依赖 icacls")
def test_load_encryption_key_self_heals_locked_out_acl_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PROPHEX_ENCRYPTION_KEY", raising=False)
    key = _key()
    key_file = tmp_path / "encryption.key"
    key_file.write_text(base64.b64encode(key).decode(), encoding="utf-8")
    completed = subprocess.run(
        ["icacls", str(key_file), "/inheritance:r"], capture_output=True, check=False
    )
    assert completed.returncode == 0
    with pytest.raises(PermissionError):
        key_file.read_text(encoding="utf-8")

    assert load_encryption_key(tmp_path) == key
    assert key_file.read_text(encoding="utf-8").strip() == base64.b64encode(key).decode()


def test_has_stored_deepseek_api_key_detects_existing_key() -> None:
    storage = Mock()
    storage.get_settings_payload.return_value = '{"model": {"api_key": "encrypted-or-masked"}}'
    assert has_stored_deepseek_api_key(storage, "deepseek", None) is True


def test_has_stored_deepseek_api_key_returns_false_when_absent() -> None:
    storage = Mock()
    storage.get_settings_payload.return_value = None
    assert has_stored_deepseek_api_key(storage, "deepseek", None) is False


def test_has_stored_deepseek_api_key_refuses_on_storage_error() -> None:
    storage = Mock()
    storage.get_settings_payload.side_effect = RuntimeError("db locked")
    with pytest.raises(RuntimeError, match="Refusing to generate"):
        has_stored_deepseek_api_key(storage, "deepseek", None)


def test_resolve_encryption_key_prefers_env_var(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import base64

    key = _key()
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", base64.b64encode(key).decode())
    resolved = resolve_encryption_key(tmp_path, Mock(), "deepseek", None)
    assert resolved == key


def test_resolve_encryption_key_reads_key_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64

    # 与同文件另两条同构：不清环境变量时，先命中的是"环境变量优先"那一路，这条就不再是它自己了。
    monkeypatch.delenv("PROPHEX_ENCRYPTION_KEY", raising=False)
    key = _key()
    (tmp_path / "encryption.key").write_text(base64.b64encode(key).decode(), encoding="utf-8")
    resolved = resolve_encryption_key(tmp_path, Mock(), "deepseek", None)
    assert resolved == key


def test_resolve_encryption_key_rejects_when_stored_key_exists(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """fail-fast：已有加密 key 但 key 文件丢失 → 拒绝生成新 key。"""

    storage = Mock()
    storage.get_settings_payload.return_value = '{"model": {"api_key": "encrypted"}}'
    monkeypatch.setenv("PROPHEX_ENV", "development")
    monkeypatch.delenv("PROPHEX_ENCRYPTION_KEY", raising=False)
    with pytest.raises(RuntimeError, match="PROPHEX_ENCRYPTION_KEY"):
        resolve_encryption_key(tmp_path, storage, "deepseek", None)


def test_resolve_encryption_key_generates_new_key_on_first_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import base64

    storage = Mock()
    storage.get_settings_payload.return_value = None
    monkeypatch.setenv("PROPHEX_ENV", "development")
    monkeypatch.delenv("PROPHEX_ENCRYPTION_KEY", raising=False)
    resolved = resolve_encryption_key(tmp_path, storage, "deepseek", None)
    assert len(resolved) == 32
    key_file = tmp_path / "encryption.key"
    assert key_file.exists()
    assert base64.b64decode(key_file.read_text().strip()) == resolved


def test_resolve_encryption_key_fails_in_production_without_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:

    storage = Mock()
    storage.get_settings_payload.return_value = '{"model": {"api_key": "encrypted"}}'
    monkeypatch.setenv("PROPHEX_ENV", "production")
    monkeypatch.delenv("PROPHEX_ENCRYPTION_KEY", raising=False)
    with pytest.raises(RuntimeError, match="PROPHEX_ENCRYPTION_KEY"):
        resolve_encryption_key(tmp_path, storage, "deepseek", None)


def test_model_api_key_serializes_as_mask_not_plaintext() -> None:
    """序列化层兜底掩码，任何未脱敏出口也拿不到明文。"""
    from pydantic import SecretStr

    model = DeepSeekModelSettings(api_key=SecretStr("sk-proj-topsecret"))
    dumped = model.model_dump()
    assert dumped["api_key"] == "********"
    assert "sk-proj-topsecret" not in model.model_dump_json()


def test_masked_api_key_is_treated_as_unchanged() -> None:
    """回传掩码哨兵（如前端提交 "********"）不覆盖既有 key。"""
    from pydantic import SecretStr

    existing = DeepSeekModelSettings(api_key=SecretStr("sk-proj-current"))
    assert looks_like_masked_key("********") is True
    resolved = resolve_api_key(SecretStr("********"), existing)
    assert resolved is not None and resolved.get_secret_value() == "sk-proj-current"
