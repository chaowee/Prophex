from __future__ import annotations

import contextlib
import ctypes
import functools
import json
import os
import socket
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any, Final

from prophex_gateway.config import resolve_stop_wait_seconds
from prophex_gateway.local_runtime_permissions import ensure_owner_can_replace


def _can_bind_port(host: str, port: int) -> bool:
    """实际试绑一次端口：Windows WinNAT / Hyper-V 保留端口没人监听，
    但 `bind()` 会报 `WinError 10013`——只有能真绑上的端口才算可用。
    """
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    probe = socket.socket(family, socket.SOCK_STREAM)
    try:
        probe.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        probe.close()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(payload, ensure_ascii=True, indent=2)
    # 原子写入：先写临时文件，再 os.replace 覆盖（Windows 上 os.replace 是原子的）
    fd, tmp_path = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        try:
            os.replace(tmp_path, path)
        except PermissionError:
            # 覆盖需要对目标有删除权；目标被只读收权挡住时就地恢复属主 modify 权限再重试一次。
            if not ensure_owner_can_replace(path):
                raise
            os.replace(tmp_path, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp_path)
        raise


_ERROR_ACCESS_DENIED: Final = 5
"""Win32 `ERROR_ACCESS_DENIED`——进程活着，只是当前账户开不了它的句柄。"""

_PROCESS_QUERY_LIMITED_INFORMATION: Final = 0x1000


@functools.lru_cache(maxsize=1)
def _win32_process_kernel32() -> Any:
    """返回独立绑定的 kernel32 并声明 64 位安全的进程探测签名与 `use_last_error=True`。"""
    if sys.platform != "win32":
        raise RuntimeError("_win32_process_kernel32 is only available on Windows")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong),
    ]
    kernel32.GetProcessTimes.restype = wintypes.BOOL
    return kernel32


def _open_process_says_alive(handle_opened: bool, last_error: int) -> bool:
    """`OpenProcess` 的两种失败有相反的含义，分开判才不会把活着的进程说成已退。

    拿到句柄当然是活着；拿不到时只有 `ERROR_ACCESS_DENIED`（别的账户/更高完整性级别）还算活着。
    其余错误码（如 `ERROR_INVALID_PARAMETER`）按不在处理。
    """
    return handle_opened or last_error == _ERROR_ACCESS_DENIED


def _process_exists(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    if sys.platform == "win32":
        kernel32 = _win32_process_kernel32()
        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        # `get_last_error` 必须在 `CloseHandle` 之前读：后者会改写线程最后错误码。
        last_error = ctypes.get_last_error()
        if handle:
            kernel32.CloseHandle(handle)
        return _open_process_says_alive(bool(handle), last_error)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _process_start_marker(pid: int | None) -> int | None:
    """Return a PID-reuse-resistant creation marker when the platform exposes one."""
    if not pid or pid <= 0 or not _process_exists(pid):
        return None
    if sys.platform != "win32":
        return None
    kernel32 = _win32_process_kernel32()
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return None
    creation = ctypes.c_ulonglong()
    exit_time = ctypes.c_ulonglong()
    kernel_time = ctypes.c_ulonglong()
    user_time = ctypes.c_ulonglong()
    try:
        if not kernel32.GetProcessTimes(
            handle,
            ctypes.byref(creation),
            ctypes.byref(exit_time),
            ctypes.byref(kernel_time),
            ctypes.byref(user_time),
        ):
            return None
        return int(creation.value)
    finally:
        kernel32.CloseHandle(handle)


def _wait_for_process_exit(pid: int | None, timeout_seconds: float | None = None) -> bool:
    if timeout_seconds is None:
        timeout_seconds = resolve_stop_wait_seconds()
    if not pid or pid <= 0:
        return True
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if not _process_exists(pid):
            return True
        time.sleep(0.1)
    return not _process_exists(pid)


def _unlink_if_exists(path: Path) -> bool:
    try:
        path.unlink(missing_ok=True)
        return not path.exists()
    except OSError as exc:
        if not isinstance(exc, PermissionError):
            return False
        if not ensure_owner_can_replace(path):
            return False
        try:
            path.unlink(missing_ok=True)
        except OSError:
            return False
        return not path.exists()


def _write_lock_file(lock_path: Path, payload: str) -> None:
    """O_EXCL 独占创建互斥文件；已存在即抛 FileExistsError，接管与否由调用方判定。"""
    fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        os.write(fd, payload.encode("utf-8"))
    finally:
        os.close(fd)


def gateway_lock_path(state_dir: Path) -> Path:
    return state_dir / "gateway.lock"


class GatewayLockError(RuntimeError):
    """同一 state 目录已有存活网关，或锁文件读不出来（拒绝假设 stale）。"""


def acquire_gateway_lock(state_dir: Path) -> Path:
    """取得网关运行锁（持有到 shutdown）；已有存活持有者 → GatewayLockError。

    锁内容 "<pid> <creation-marker>"：marker 防 PID 复用——存活进程的 marker 与文件不符
    说明原持有者已死、pid 被无关进程复用，接管合法。非 Windows 拿不到 marker（记 0），
    退化为只按 pid 存活判定。崩溃残留的锁由这条接管路径消化，不需要人工清理。
    同进程的重复取得是共享引用（测试里一个进程可能装配多个 runtime 实例）；
    锁防的是跨进程双写，不是进程内的多实例。
    """
    lock_path = gateway_lock_path(state_dir)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    payload = f"{os.getpid()} {_process_start_marker(os.getpid()) or 0}"
    for _ in range(2):
        # 目录占位等"无法创建"与"已存在"同判：落进持有者检查，最后按拒绝处理。
        with contextlib.suppress(FileExistsError, PermissionError):
            _write_lock_file(lock_path, payload)
            return lock_path
        try:
            tokens = lock_path.read_text(encoding="utf-8").strip().split()
            holder_pid = int(tokens[0])
            holder_marker = int(tokens[1]) if len(tokens) > 1 else 0
        except (ValueError, IndexError, OSError):
            # 读不出锁 ≠ 持有者已死；此时接管等于双网关并跑，宁可拒绝。
            raise GatewayLockError(
                f"gateway.lock exists at {lock_path} but cannot be read; "
                "refusing to assume it is stale"
            ) from None
        if holder_pid == os.getpid():
            return lock_path
        if _process_exists(holder_pid):
            own_marker = _process_start_marker(holder_pid)
            if own_marker is None or holder_marker == 0 or own_marker == holder_marker:
                raise GatewayLockError(
                    "another gateway is already running for this state directory "
                    f"(pid {holder_pid})"
                )
            # marker 不匹配 = 原 holder 已死、pid 已被复用：清除后接管。
        _unlink_if_exists(lock_path)
    raise GatewayLockError(
        f"gateway.lock at {lock_path} could not be acquired after retry; a concurrent start is likely"
    )


def release_gateway_lock(lock_path: Path) -> None:
    _unlink_if_exists(lock_path)
