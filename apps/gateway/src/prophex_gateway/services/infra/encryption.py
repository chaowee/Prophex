from __future__ import annotations

import base64
import binascii
import contextlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from prophex_gateway.local_runtime_permissions import ensure_owner_can_replace, restrict_to_owner
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import StorageBackend

ENCRYPTED_KEY_PREFIX = "enc:v1:"
_AES_GCM_NONCE_BYTES = 12
_AES_GCM_TAG_BYTES = 16


def _decode_aes_gcm_parts(parts: list[str]) -> tuple[bytes, bytes, bytes] | None:
    if len(parts) != 3 or any(not part or part != part.strip() for part in parts):
        return None
    try:
        nonce = base64.b64decode(parts[0], validate=True)
        tag = base64.b64decode(parts[1], validate=True)
        ciphertext = base64.b64decode(parts[2], validate=True)
    except (binascii.Error, ValueError):
        # binascii.Error 是 ValueError 子类，显式列出以表明预期来源为 base64 解码失败
        return None
    if len(nonce) != _AES_GCM_NONCE_BYTES or len(tag) != _AES_GCM_TAG_BYTES or len(ciphertext) < 1:
        return None
    return nonce, tag, ciphertext


def is_encrypted_format(value: str) -> bool:
    body = value.removeprefix(ENCRYPTED_KEY_PREFIX)
    return _decode_aes_gcm_parts(body.split(":")) is not None


def encrypt_api_key(encryption_key: bytes, plaintext: str) -> str:
    nonce = os.urandom(_AES_GCM_NONCE_BYTES)
    aesgcm = AESGCM(encryption_key)
    combined = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), None)
    ciphertext = combined[:-_AES_GCM_TAG_BYTES]
    tag = combined[-_AES_GCM_TAG_BYTES:]
    nonce_b64 = base64.b64encode(nonce).decode()
    tag_b64 = base64.b64encode(tag).decode()
    ct_b64 = base64.b64encode(ciphertext).decode()
    return f"{ENCRYPTED_KEY_PREFIX}{nonce_b64}:{tag_b64}:{ct_b64}"


def decrypt_api_key(encryption_key: bytes, value: str, log_service: LogService | None) -> str:
    if not is_encrypted_format(value):
        return value
    try:
        body = value.removeprefix(ENCRYPTED_KEY_PREFIX)
        nonce_b64, tag_b64, ct_b64 = body.split(":", 2)
        nonce = base64.b64decode(nonce_b64, validate=True)
        tag = base64.b64decode(tag_b64, validate=True)
        ciphertext = base64.b64decode(ct_b64, validate=True)
        aesgcm = AESGCM(encryption_key)
        return aesgcm.decrypt(nonce, ciphertext + tag, None).decode("utf-8")
    except (ValueError, KeyError) as exc:
        # ValueError/KeyError 代表格式或 UTF-8 解码错误，记录告警后返回空串，绝不把坏密文当明文使用。
        if log_service is not None:
            log_service.warning(
                "gateway.settings",
                f"API key decryption failed (format error): {exc}",
            )
        return ""
    except InvalidTag as exc:
        # InvalidTag 说明密钥不匹配或密文损坏，同样返回空串。
        if log_service is not None:
            log_service.warning(
                "gateway.settings",
                f"API key decryption failed (crypto error): {exc}",
            )
        return ""


def has_stored_deepseek_api_key(
    storage: StorageBackend,
    settings_key: str,
    log_service: LogService | None,
) -> bool:
    """存储中是否存在已配置的 API key（用于区分"首次启动"与"key 文件被误删"）。

    注意：Pydantic SecretStr 在 model_dump(mode='json') 时会输出掩码 '**********'，
    故存储中的 api_key 字段可能是掩码值而非真实加密串。但掩码值的存在同样表明
    用户曾配置过 API key，丢失 encryption.key 会导致无法解密。
    因此本函数检测任何非空字符串 api_key（不限于加密格式）。
    """
    try:
        payload = storage.get_settings_payload(settings_key)
    except (sqlite3.Error, OSError, RuntimeError) as exc:
        if log_service is not None:
            log_service.error(
                "gateway.settings",
                f"Failed to check stored encrypted API keys: {exc}",
            )
        raise RuntimeError(
            "Cannot verify whether encrypted API keys exist in storage. "
            "Refusing to generate new encryption key to prevent data loss."
        ) from exc
    if not payload:
        return False
    try:
        raw = json.loads(payload)
    except (json.JSONDecodeError, TypeError) as exc:
        # 有内容但读不出形状 ≠ "没有存过密钥"：答 `False` 会让上层新生成一把加密钥，
        # 于是那份旧密文永久解不开——上面 `sqlite3.Error` 那一支拒绝的正是这件事。
        raise RuntimeError(
            "Cannot parse the stored settings payload. "
            "Refusing to generate new encryption key to prevent data loss."
        ) from exc
    if not isinstance(raw, dict):
        raise RuntimeError(
            "Stored settings payload is not an object. "
            "Refusing to generate new encryption key to prevent data loss."
        )
    model = raw.get("model")
    if isinstance(model, dict):
        api_key = model.get("api_key")
        return isinstance(api_key, str) and bool(api_key)
    return False


def _decode_encryption_key(value: str, source: str) -> bytes:
    try:
        key = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise RuntimeError(f"{source} must be valid base64 for a 32-byte key.") from exc
    if len(key) != 32:
        raise RuntimeError(f"{source} must be a valid base64-encoded 32-byte key.")
    return key


def _read_key_file_text(key_file: Path) -> str:
    """读取 encryption.key；遇权限受阻时先恢复属主 modify 权限再单次重试，避免无损密钥被误判损坏。"""
    try:
        return key_file.read_text(encoding="utf-8")
    except PermissionError:
        if not ensure_owner_can_replace(key_file):
            raise
        return key_file.read_text(encoding="utf-8")


def load_encryption_key(state_dir: Path) -> bytes | None:
    """读**当前**生效的加密钥：env 优先，其次 `<state_dir>/encryption.key`；都没有 → None。

    key 文件是外部事实（用户可能整目录恢复备份），所以加解密**每次操作现读**、不在
    进程内缓存——缓存的钥与磁盘漂移后，进程会拿旧钥继续加密落库，重启后密文不可解。
    env 是启动期事实（进程内不变），同走一条链保持单一优先级口径。
    """
    env_key = os.getenv("PROPHEX_ENCRYPTION_KEY")
    if env_key is not None and env_key != "":
        return _decode_encryption_key(env_key.strip(), "PROPHEX_ENCRYPTION_KEY")

    key_file = state_dir / "encryption.key"
    if key_file.exists():
        try:
            key_b64 = _read_key_file_text(key_file).strip()
        except UnicodeDecodeError as exc:
            raise RuntimeError(
                f"encryption.key file at {key_file} could not be read as valid UTF-8."
            ) from exc
        except OSError as exc:
            raise RuntimeError(f"Failed to read encryption.key file at {key_file}: {exc}") from exc
        if not key_b64:
            raise RuntimeError(f"encryption.key file at {key_file} is empty.")
        return _decode_encryption_key(key_b64, f"encryption.key file at {key_file}")
    return None


def resolve_encryption_key(
    state_dir: Path,
    storage: StorageBackend,
    settings_key: str,
    log_service: LogService | None,
) -> bytes:
    """启动期的钥保证：现读失败时 dev 首启生成 / production fail-fast（防静默数据丢失）。

    运行期加解密不走这里——走 `load_encryption_key` 随用随读。
    """
    loaded = load_encryption_key(state_dir)
    if loaded is not None:
        return loaded

    # 原实现随机生成新密钥并写入文件，导致旧密文不可解密（静默数据丢失）。
    # 改为 fail-fast：无 env/key file 时不生成新密钥，抛 RuntimeError 提示用户。
    # 加密功能不向明文降级：无密钥时读写加密配置都会失败，而非静默回落。
    if os.environ.get("PROPHEX_ENV", "development") == "development":
        # 仅当存储中不存在已加密的 API key 时，才允许生成新密钥（首次启动场景）。
        # 若存储中存在已加密的 API key 但 key 文件缺失，说明 key 被误删：
        # fail-fast 防止静默生成新 key 导致旧密文无法解密（API key 静默丢失）。
        if has_stored_deepseek_api_key(storage, settings_key, log_service):
            raise RuntimeError(
                "encryption.key not found and PROPHEX_ENCRYPTION_KEY not set. "
                "Restore the encryption.key file or set PROPHEX_ENCRYPTION_KEY to the previous 32-byte key. "
                "If you intentionally want to discard the old key, export/back up your settings first, "
                "then remove the stored encrypted configuration before starting fresh."
            )
        # 开发环境：生成新密钥并写入文件（首次启动无密钥属正常场景）
        key = os.urandom(32)
        key_file = state_dir / "encryption.key"
        key_file.parent.mkdir(parents=True, exist_ok=True)
        # 原子写：先写同目录临时文件再 os.replace，避免半写空文件落盘后把 key 判成缺失。
        fd, tmp_path = tempfile.mkstemp(dir=key_file.parent, prefix=".tmp-", suffix=".key")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(base64.b64encode(key).decode())
            os.replace(tmp_path, key_file)
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(tmp_path)
            raise
        # 收成本账户读写（Unix 0600；Windows 走 icacls，授权是 modify 而不是只读——与 `.token` 同一记调用）。
        restrict_to_owner(key_file)
        return key
    raise RuntimeError(
        "PROPHEX_ENCRYPTION_KEY not set and no encryption.key file found. "
        "Set PROPHEX_ENCRYPTION_KEY or restore the encryption.key file to decrypt existing API keys."
    )
