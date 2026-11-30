r"""状态文件的收权，以及被旧式收权锁住的文件的就地自愈。

状态目录（`PROPHEX_STATE_DIR`）里放的是**明文 token、加密密钥与业务库**，只该由本账户读写。
Windows 的 ACL 不由 `os.chmod` 控制（它只切只读属性），所以收权必须显式走 `icacls`。

两条不同层次的收权，各自的前提不同：

- `restrict_to_owner` 管**一份文件**：写完立刻收成本账户 modify。前提只是"这份文件刚由本进程
  建出来"（属主因此必是本账户），所以在任何部署下都做得到——这是控制文件（含明文 token）的落点。
- `harden_state_dir` 管**整个目录**：收成之后子项（含临时文件）都继承同一格权限，以后新增的
  状态文件不会漏。它多一个前提：**写 DACL 需要属主身份**。实测仓库树下这份状态目录的属主是
  `BUILTIN\Administrators`（整棵树由提权进程创建），非提权进程对它 `icacls` 直接"拒绝访问"；
  所以它只在"这个目录刚由我们建出来"时调用，不硬撑（撑不动就只会每启动一次刷一条没人能处置的告警）。

权限一律取 **modify 而不是只读**：写路径下一轮要 `os.replace` 覆盖同一个文件，而覆盖需要对该
文件**有删除权**。"每次启动都要重写"的 `local-control.json` 一旦被收成只读，下一次启动就倒在
`WinError 5`——而那时网关与 Web 都已经起来了，启动器却报"Startup failed."。
`ensure_owner_can_replace` 就是给那一类已经存在的文件收尾的：把所有者那一格换成 modify，
**不**用 `/reset`（那会退回继承来的那套 = 别的账户也能读），也不给任何别的账户。

收权失败只告警、不拦启动：本机单用户，一个可用的运行时比一条更严的 ACL 重要；但"没收紧成功"
必须留痕（连 icacls 自己的输出一起——一个光秃秃的退出码没法排查），否则它一直是悄悄松着的。
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

logger = logging.getLogger(__name__)

#: 所有者那一格的权限：modify（读 + 写 + 删）。写路径要覆盖文件，而覆盖需要删除权——
#: 这一格取 `R`（只读）正是上面那次事故的成因。
_WINDOWS_OWNER_MODIFY = "M"

#: 目录上的继承旗标：`(OI)` 对象继承、`(CI)` 容器继承，右端是给继承者的权限。
_WINDOWS_DIRECTORY_INHERITANCE = f"(OI)(CI){_WINDOWS_OWNER_MODIFY}"


def restrict_to_owner(path: Path) -> None:
    """把一份文件收成本账户读写；别的账户一个都不给。"""
    if sys.platform != "win32":
        _chmod(path, 0o600, subject="file")
        return
    _apply_acl(
        path,
        "/inheritance:r",
        "/grant:r",
        f"{_owner_trustee()}:{_WINDOWS_OWNER_MODIFY}",
        subject=path.name,
    )


def harden_state_dir(state_dir: Path) -> None:
    """把状态目录收成本账户专用（子项按继承跟上）；目录不存在时什么都不做。

    调用方只在**自己刚把这个目录建出来**时调它——写 DACL 要属主身份，别处建好的目录不一定
    是本账户的（见模块文档）。
    """
    if not state_dir.exists():
        return
    if sys.platform != "win32":
        _chmod(state_dir, 0o700, subject="state directory")
        return
    _apply_acl(
        state_dir,
        "/inheritance:r",
        "/grant:r",
        f"{_owner_trustee()}:{_WINDOWS_DIRECTORY_INHERITANCE}",
        subject="state directory",
    )


def ensure_owner_can_replace(path: Path) -> bool:
    """把所有者那一格换成 modify，好让 `os.replace` 能覆盖（或 `unlink` 能删掉）这个文件。

    返回 True 表示真的修过了、值得把那次写/删重试一次。
    """
    if sys.platform != "win32" or not path.exists():
        return False
    if not _apply_acl(
        path, "/grant:r", f"{_owner_trustee()}:{_WINDOWS_OWNER_MODIFY}", subject=path.name
    ):
        return False
    logger.warning(
        "Restored owner modify rights on %s: it was left read-only by an earlier per-file "
        "tightening, which blocks os.replace and unlink.",
        path,
    )
    return True


def _chmod(path: Path, mode: int, *, subject: str) -> None:
    """Unix 上的同一件事：文件 0600 / 目录 0700。"""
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


def _current_process_user_sid() -> str | None:
    """查询当前进程令牌的精确用户 SID（`S-1-5-...`），消除机器名与用户名同名或域账户歧义。"""
    if sys.platform != "win32":
        return None
    token = wintypes.HANDLE()
    kernel32 = ctypes.windll.kernel32
    advapi32 = ctypes.windll.advapi32
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, ctypes.byref(token)):
        return None
    try:
        needed = wintypes.DWORD(0)
        advapi32.GetTokenInformation(token, 1, None, 0, ctypes.byref(needed))
        if needed.value == 0:
            return None
        buf = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(token, 1, buf, needed.value, ctypes.byref(needed)):
            return None
        sid_ptr = ctypes.c_void_p.from_buffer(buf).value
        if not sid_ptr:
            return None
        str_ptr = wintypes.LPWSTR()
        if not advapi32.ConvertSidToStringSidW(ctypes.c_void_p(sid_ptr), ctypes.byref(str_ptr)):
            return None
        try:
            return str_ptr.value or None
        finally:
            kernel32.LocalFree(str_ptr)
    finally:
        kernel32.CloseHandle(token)


def _owner_trustee() -> str:
    """传给 `icacls /grant:r` 的受托人标识：优先用 `*S-1-...` SID，失败回退账户名。"""
    sid = _current_process_user_sid()
    if sid:
        return f"*{sid}"
    return _owner_account()


def _owner_account() -> str:
    """当前账户名，用于 ACL 授权；`USERNAME` 缺失时退回 `os.getlogin`。

    取不到时返回空串，调用方的 `icacls` 会因此报错并留下告警——比在这里编一个账户名好。
    """
    account = os.environ.get("USERNAME")
    if account:
        return account
    try:
        return os.getlogin()
    except OSError:
        return ""


def _apply_acl(target: Path, *args: str, subject: str) -> bool:
    """跑一次 `icacls`；失败把它的原话一并写进告警并返回 False。

    原话**走 stderr**（实测：`Access is denied.` / `The system cannot find the path specified.`
    都在那里，stdout 只有一句"处理了 0 个文件"）——所以两个流都要取，只留退出码是没法排查的。
    也刻意不取 `text=True`：Windows 上它按 ANSI 代码页解码 icacls 的本地化输出，实测会直接抛
    UnicodeDecodeError。所以自己按 UTF-8 宽松解。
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
            stream.decode("utf-8", "replace").strip()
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
