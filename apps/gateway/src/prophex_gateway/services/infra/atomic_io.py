"""带 Windows 瞬时文件锁重试的原子文本写入原语。

配置令牌（`.token`）、加密密钥（`encryption.key`）、发现文件（`discovery.json`）与
外部战略快照（`context_bridge`）共用同一份临时文件 + `os.replace` 落盘实现。
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from collections.abc import Callable
from pathlib import Path

from prophex_gateway.local_runtime_permissions import ensure_owner_can_replace, restrict_to_owner
from prophex_gateway.services.infra.clock import SYSTEM_CLOCK, Clock

_WINDOWS_REPLACE_RETRIES = 3
_WINDOWS_REPLACE_DELAY_SECONDS = 0.05


def atomic_write_text(
    path: Path,
    content: str,
    *,
    suffix: str | None = None,
    newline: str | None = None,
    recover_owner_acl: bool = False,
    restrict_owner: bool = False,
    clock: Clock = SYSTEM_CLOCK,
    on_cleanup_error: Callable[[str, OSError], None] | None = None,
) -> None:
    """将文本先写入同目录临时文件再原子 `os.replace`，避免半写空/截断文件落盘。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_suffix = suffix if suffix is not None else path.suffix
    fd, tmp_path = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=tmp_suffix)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline=newline) as handle:
            handle.write(content)
        _replace_with_retry(
            tmp_path,
            path,
            recover_owner_acl=recover_owner_acl,
            clock=clock,
        )
    except OSError:
        try:
            os.unlink(tmp_path)
        except OSError as cleanup_exc:
            if on_cleanup_error is not None:
                on_cleanup_error(tmp_path, cleanup_exc)
        raise
    if restrict_owner:
        restrict_to_owner(path)


def _replace_with_retry(
    tmp_path: str,
    target: Path,
    *,
    recover_owner_acl: bool,
    clock: Clock,
) -> None:
    acl_recovered = False
    for attempt in range(_WINDOWS_REPLACE_RETRIES):
        try:
            os.replace(tmp_path, target)
            return
        except PermissionError:
            if recover_owner_acl and not acl_recovered:
                acl_recovered = True
                if ensure_owner_can_replace(target):
                    with contextlib.suppress(PermissionError):
                        os.replace(tmp_path, target)
                        return
            if attempt >= _WINDOWS_REPLACE_RETRIES - 1:
                raise
            clock.sleep(_WINDOWS_REPLACE_DELAY_SECONDS * (attempt + 1))
