r"""状态文件的属主收权，以及权限受阻文件的就地自愈。

状态目录（`PROPHEX_STATE_DIR`）里放的是**明文 token、加密密钥与业务库**，只该由本账户读写。
Windows 的 ACL 不由 `os.chmod` 控制（它只切只读属性），所以收权必须显式走 `icacls`。

两条收权入口的职责边界：

- `restrict_to_owner` 管**单份敏感文件**（`.token`、`encryption.key` 等）：写完立刻收成本账户
  modify，并切断目录继承。受托人优先取当前进程令牌的精确用户 SID（`*S-1-5-...`），消除
  「计算机名与用户名同名」、中文机器名与域账户等名称解析歧义。
- `ensure_owner_can_replace` 负责**就地自愈**：当文件因只读或异常 ACL 导致当前属主无法
  读取、覆盖（`os.replace` 需要删除权）或删除时，利用 NTFS 属主天然保有的 `WRITE_DAC`
  权限，将当前账户恢复为 modify，**不**用 `/reset`（那会退回继承权限而向其他账户敞口）。

权限一律取 **modify 而不是只读**；收权失败只告警、不拦启动，并连同 `icacls` 输出一并留痕。
"""

from __future__ import annotations

import ctypes
import functools
import logging
import os
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

#: 所有者那一格的权限：modify（读 + 写 + 删）。覆盖文件需要删除权，因此不可取只读 `R`。
_WINDOWS_OWNER_MODIFY = "M"

#: OpenProcessToken 访问掩码：TOKEN_QUERY。
_TOKEN_QUERY = 0x0008

#: GetTokenInformation 信息类别：TokenUser。
_TOKEN_USER = 1


def restrict_to_owner(path: Path) -> None:
    """把一份文件收成本账户读写；别的账户一个都不给。"""
    if sys.platform != "win32":
        _chmod(path, 0o600, subject="file")
        return
    trustee = _owner_trustee()
    if not trustee:
        logger.warning(
            "Could not resolve owner trustee for %s; skipping icacls to avoid stripping permissions.",
            path,
        )
        return
    _apply_acl(
        path,
        "/inheritance:r",
        "/grant:r",
        f"{trustee}:{_WINDOWS_OWNER_MODIFY}",
        subject=path.name,
    )


def ensure_owner_can_replace(path: Path) -> bool:
    """把所有者那一格恢复为 modify，让当前账户能读取、覆盖或删除该文件。

    返回 True 表示确实完成修复、值得重试一次读/写/删操作。
    """
    if sys.platform != "win32" or not path.exists():
        return False
    trustee = _owner_trustee()
    if not trustee:
        logger.warning(
            "Could not resolve owner trustee for %s; cannot restore owner modify rights.",
            path,
        )
        return False
    if not _apply_acl(path, "/grant:r", f"{trustee}:{_WINDOWS_OWNER_MODIFY}", subject=path.name):
        return False
    logger.warning(
        "Restored owner modify rights on %s so the current account can read, replace, or delete it.",
        path,
    )
    return True


def _chmod(path: Path, mode: int, *, subject: str) -> None:
    """Unix 上的同一件事：文件 0600。"""
    try:
        os.chmod(path, mode)
    except OSError as exc:
        logger.warning(
            "Could not chmod the %s %s to %s (it may stay readable by other accounts): %s",
            subject,
            path,
            oct(mode),
            exc,
        )


@functools.lru_cache(maxsize=1)
def _win32_sid_apis() -> tuple[Any, Any]:
    """返回独立绑定的 kernel32 / advapi32 实例并显式声明 64 位安全的参数与返回类型。"""
    if sys.platform != "win32":
        raise RuntimeError("_win32_sid_apis is only available on Windows")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi32.OpenProcessToken.restype = wintypes.BOOL
    advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    advapi32.ConvertSidToStringSidW.argtypes = [
        wintypes.LPVOID,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
    return kernel32, advapi32


def _current_process_user_sid() -> str | None:
    """查询当前进程令牌的精确用户 SID（`S-1-5-...`），消除机器名与用户名同名或域账户歧义。"""
    if sys.platform != "win32":
        return None
    kernel32, advapi32 = _win32_sid_apis()
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(
        kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)
    ):
        logger.debug("OpenProcessToken failed with Win32 error %s", ctypes.get_last_error())
        return None
    try:
        needed = wintypes.DWORD(0)
        advapi32.GetTokenInformation(token, _TOKEN_USER, None, 0, ctypes.byref(needed))
        if needed.value == 0:
            logger.debug(
                "GetTokenInformation(size) failed with Win32 error %s",
                ctypes.get_last_error(),
            )
            return None
        buf = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(
            token, _TOKEN_USER, buf, needed.value, ctypes.byref(needed)
        ):
            logger.debug(
                "GetTokenInformation(data) failed with Win32 error %s",
                ctypes.get_last_error(),
            )
            return None
        sid_ptr = ctypes.c_void_p.from_buffer(buf).value
        if not sid_ptr:
            return None
        str_ptr = ctypes.c_void_p()
        if not advapi32.ConvertSidToStringSidW(sid_ptr, ctypes.byref(str_ptr)):
            logger.debug(
                "ConvertSidToStringSidW failed with Win32 error %s",
                ctypes.get_last_error(),
            )
            return None
        try:
            if not str_ptr.value:
                return None
            return ctypes.wstring_at(str_ptr.value) or None
        finally:
            if str_ptr.value:
                kernel32.LocalFree(str_ptr)
    finally:
        kernel32.CloseHandle(token)


def _owner_trustee() -> str:
    """传给 `icacls /grant:r` 的受托人标识：优先用 `*S-1-...` SID，失败回退带域前缀账户名。"""
    sid = _current_process_user_sid()
    if sid:
        return f"*{sid}"
    return _owner_account()


def _owner_account() -> str:
    """当前账户的限定名（`DOMAIN\\USERNAME` 或 `COMPUTERNAME\\USERNAME`），用于 SID 不可用时的兜底。

    带域/计算机名前缀可避免「计算机名与用户名同名」时 `icacls` 将裸用户名误解析为机器域 SID。
    取不到时返回空串，调用方会跳过收权并留痕告警。
    """
    account = (os.environ.get("USERNAME") or "").strip()
    if not account:
        try:
            account = os.getlogin().strip()
        except OSError:
            return ""
    if not account:
        return ""
    if "\\" in account or "@" in account:
        return account
    domain = (os.environ.get("USERDOMAIN") or os.environ.get("COMPUTERNAME") or "").strip()
    if domain:
        return f"{domain}\\{account}"
    return account


def _decode_icacls_stream(raw: bytes) -> str:
    """解码 `icacls` 字节流：优先 UTF-8，回退 Windows 系统代码页（`mbcs`）避免中文输出乱码。"""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        fallback = "mbcs" if sys.platform == "win32" else "utf-8"
        return raw.decode(fallback, "replace")


def _apply_acl(target: Path, *args: str, subject: str) -> bool:
    """跑一次 `icacls`；失败把它的原话一并写进告警并返回 False。

    原话**走 stderr**（实测：`Access is denied.` / `The system cannot find the path specified.`
    都在那里，stdout 只有一句"处理了 0 个文件"）——所以两个流都要取，只留退出码是没法排查的。
    """
    try:
        completed = subprocess.run(
            ["icacls", str(target), *args],
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        logger.warning(
            "Could not run icacls on the %s (it may stay readable by other accounts): %s",
            subject,
            exc,
        )
        return False
    if completed.returncode != 0:
        detail = "\n".join(
            _decode_icacls_stream(stream).strip()
            for stream in (completed.stderr, completed.stdout)
            if stream.strip()
        )
        logger.warning(
            "icacls exited %s on the %s (it may stay readable by other accounts): %s",
            completed.returncode,
            subject,
            detail.replace("\r\n", " / "),
        )
        return False
    return True
