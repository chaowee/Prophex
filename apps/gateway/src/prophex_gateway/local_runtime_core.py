from __future__ import annotations

import argparse
import contextlib
import ctypes
import importlib.util
import json
import logging
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Final, cast

from prophex_gateway.config import AppSettings, resolve_stop_wait_seconds
from prophex_gateway.local_runtime_permissions import ensure_owner_can_replace

CONTROL_FILE_NAME = "local-control.json"
# Windows 优雅关闭等待时长：先发 CTRL_BREAK_EVENT 触发 uvicorn 的 lifespan
# shutdown（runtime.shutdown 刷写 SQLite WAL、清理事件总线与在途任务），
# 超时后回退到 taskkill /T /F 强制终止。
GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS = float(
    os.getenv("PROPHEX_GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS", "10.0")
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LocalCheck:
    name: str
    status: str
    detail: str

    @property
    def failed(self) -> bool:
        return self.status == "fail"


@dataclass(frozen=True)
class LocalPaths:
    repo_root: Path
    apps_web: Path
    state_dir: Path
    discovery_file: Path
    control_file: Path


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _default_state_dir(repo_root: Path) -> Path:
    configured = os.getenv("PROPHEX_STATE_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    return (repo_root / ".runtime" / "local-state").resolve()


def _port_candidates(base_port: int, max_candidates: int | None = None) -> list[int]:
    if max_candidates is None:
        max_candidates = int(os.getenv("PROPHEX_MAX_GATEWAY_PORT_CANDIDATES", "10"))
    return [base_port + offset for offset in range(max_candidates)]


def _local_paths() -> LocalPaths:
    repo_root = _repo_root()
    state_dir = _default_state_dir(repo_root)
    return LocalPaths(
        repo_root=repo_root,
        apps_web=repo_root / "apps" / "web",
        state_dir=state_dir,
        discovery_file=state_dir / "discovery.json",
        control_file=state_dir / CONTROL_FILE_NAME,
    )


def _load_settings(args: argparse.Namespace) -> AppSettings:
    """按 CLI 参数（--gateway-port / --host）准备环境变量并加载配置。

    从 local_control 迁入：doctor / start / status 都经它落地 PROPHEX_STATE_DIR。
    """
    paths = _local_paths()
    os.environ.setdefault("PROPHEX_STATE_DIR", str(paths.state_dir))
    if getattr(args, "gateway_port", None):
        os.environ["PROPHEX_PORT"] = str(args.gateway_port)
    if getattr(args, "host", None):
        os.environ["PROPHEX_HOST"] = str(args.host)
    return AppSettings.load()


# Errors raised by local runtime HTTP probes (urllib + JSON parsing + dict access).
# HTTPError is a subclass of URLError and therefore omitted to avoid redundancy.
_RUNTIME_CALL_ERRORS = (
    OSError,
    urllib.error.URLError,
    TimeoutError,
    json.JSONDecodeError,
    KeyError,
)


def _base_url(host: str, port: int) -> str:
    return f"http://{host}:{port}"


def _is_port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.3):
            return True
    except OSError:
        return False


def _can_bind_port(host: str, port: int) -> bool:
    """实际试绑一次端口：Windows WinNAT / Hyper-V 保留端口没人监听（`_is_port_open` 为假），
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


def _is_port_available(host: str, port: int) -> bool:
    return not _is_port_open(host, port) and _can_bind_port(host, port)


def _wait_for_port_release(host: str, port: int, timeout_seconds: float) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if not _is_port_open(host, port):
            return True
        time.sleep(0.2)
    return not _is_port_open(host, port)


def _terminate_listening_pids(
    port: int,
    *,
    excluded_pids: set[int] | None = None,
    allowed_pids: set[int] | None = None,
) -> bool:
    """allowed_pids 参数限制只终止受管 PID。

    - allowed_pids 为 None 时终止所有监听端口的非排除 PID。
    - allowed_pids 非空时，仅终止既监听端口又在 allowed_pids 中的进程，
      避免误杀非 Prophex 进程。
    """
    excluded = {pid for pid in (excluded_pids or set()) if pid > 0}
    listening_pids = {
        pid for pid in _listening_pids_for_port(port) if pid > 0 and pid not in excluded
    }
    if allowed_pids is not None:
        # 仅终止受管 PID 列表中的进程，避免误杀非 Prophex 进程
        listening_pids &= allowed_pids
    stopped_any = False
    for pid in listening_pids:
        if _terminate_process(pid):
            _wait_for_process_exit(pid)
            stopped_any = True
    return stopped_any


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        logger.warning("Failed to read %s: %s", path, exc)
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        logger.warning("Corrupt JSON in %s, ignoring", path)
        return None
    # 声明契约为「对象或 None」，故对合法但非对象的 JSON（数组/标量）同样按不可用处理。
    return parsed if isinstance(parsed, dict) else None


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
            # 覆盖需要对目标**有删除权**；目标被旧式的逐文件只读收权挡住时先就地修一次再重试
            # （此刻还没有别的写者持有它，这是唯一能自愈的时机）。修不动就照原样抛。
            if not ensure_owner_can_replace(path):
                raise
            os.replace(tmp_path, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp_path)
        raise


def _http_json(url: str, token: str | None = None, timeout: float = 1.5) -> dict[str, Any]:
    headers = {"X-Prophex-Token": token} if token else {}
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return cast(dict[str, Any], json.loads(response.read().decode("utf-8")))


def _interpreter_has_module(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def _is_gateway_healthy(base_url: str, token: str | None = None) -> bool:
    try:
        health = _http_json(f"{base_url}/health", token=token, timeout=0.8)
        return health.get("ok") is True
    except urllib.error.HTTPError as exc:
        # 401/403 表示 gateway 在运行（仅 token 鉴权拒绝），不应视为"不健康"
        return exc.code in (401, 403)
    except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return False


def _request_graceful_http_shutdown(base_url: str, token: str) -> bool:
    """向本机网关发送带令牌的优雅停机请求，触发 uvicorn lifespan 正常收尾与 WAL 落盘。"""
    if not base_url or not token:
        return False
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/v1/system/shutdown",
        method="POST",
        headers={"X-Prophex-Token": token},
        data=b"",
    )
    try:
        with urllib.request.urlopen(request, timeout=2.0) as response:
            return int(response.status) == 200
    except _RUNTIME_CALL_ERRORS:
        return False


_ERROR_ACCESS_DENIED: Final = 5
"""Win32 `ERROR_ACCESS_DENIED`——进程**活着**，只是当前账户开不了它的句柄。"""


def _open_process_says_alive(handle_opened: bool, last_error: int) -> bool:
    """`OpenProcess` 的两种失败有**相反**的含义，分开判才不会把活着的子进程说成已退。

    拿到句柄当然是活着；拿不到时只有 `ERROR_ACCESS_DENIED`（别的账户/更高完整性级别）还算活着。
    其余错误码（真没了的 `ERROR_INVALID_PARAMETER` 等）按"不在"：宁可多做一次清理，
    也不要留一个没人认领的端口。
    """
    return handle_opened or last_error == _ERROR_ACCESS_DENIED


def _process_exists(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        # `GetLastError` 必须在 `CloseHandle` **之前**读：那句调用会把错误码冲掉。
        last_error = ctypes.windll.kernel32.GetLastError()
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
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
    if os.name != "nt":
        return None
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return None
    creation = ctypes.c_ulonglong()
    exit_time = ctypes.c_ulonglong()
    kernel_time = ctypes.c_ulonglong()
    user_time = ctypes.c_ulonglong()
    try:
        if not ctypes.windll.kernel32.GetProcessTimes(
            handle,
            ctypes.byref(creation),
            ctypes.byref(exit_time),
            ctypes.byref(kernel_time),
            ctypes.byref(user_time),
        ):
            return None
        return int(creation.value)
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def _terminate_process(pid: int | None) -> bool:
    if pid is None:
        return False
    if not _process_exists(pid):
        return False
    if os.name == "nt":
        # Windows 优雅关闭：子进程以 CREATE_NEW_PROCESS_GROUP 启动，其 PID 即进程组 ID，
        # 故 os.kill(pid, CTRL_BREAK_EVENT) 等价于 GenerateConsoleCtrlEvent(event, pid)，
        # 可触发 uvicorn 的 SIGBREAK 处理（handle_exit -> should_exit -> lifespan
        # shutdown -> runtime.shutdown），从而刷写 SQLite WAL 并清理在途任务。
        # 注意：该事件仅能送达与调用方共享同一控制台的目标进程；不共享时静默无效，
        # 由下方 taskkill 兜底。切勿在此分支调用 os.kill(SIGTERM)：Windows 上它会
        # 走 TerminateProcess 直接硬杀，反而绕过优雅关闭。
        with contextlib.suppress(OSError):
            os.kill(pid, signal.CTRL_BREAK_EVENT)
        if _wait_for_process_exit(pid, timeout_seconds=GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS):
            return True
        logger.warning(
            "Graceful shutdown timed out after %.1fs, force killing pid=%s",
            GRACEFUL_SHUTDOWN_TIMEOUT_SECONDS,
            pid,
        )
        try:
            completed = subprocess.run(
                ["taskkill", "/PID", str(int(pid)), "/T", "/F"],
                capture_output=True,
                # 不取 text=True：taskkill 的原话是**本地化**的（中文 Windows 上是 GBK 字节），
                # 按 UTF-8 解码会在读线程里抛 UnicodeDecodeError、往启动输出里刷一段 traceback
                # ——而这里只用得到 returncode。
                check=False,
                timeout=10,
            )
            return completed.returncode == 0 or not _process_exists(pid)
        except subprocess.TimeoutExpired:
            return not _process_exists(pid)
        except OSError:
            return False
    # Unix：SIGTERM 由 uvicorn 直接处理，调用方负责等待（_wait_for_process_exit）。
    with contextlib.suppress(OSError):
        os.kill(pid, signal.SIGTERM)
    return not _process_exists(pid)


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
        # 与覆盖同源：旧式的逐文件只读收权连删除都拒（`local_runtime_permissions` 的自愈）。
        # 这一类文件只该在从旧版本迁过来的那一轮遇到，不修就轮到调用方报一句没人看得懂的话。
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


def _read_lock_holder_pid(lock_path: Path) -> int | None:
    """互斥文件的首个 token 是持有者 pid；读不出或格式坏返回 None——那是"不知道"，不是"已死"。"""
    try:
        value = int((lock_path.read_text(encoding="utf-8").strip().split() or ["0"])[0])
    except (ValueError, OSError):
        return None
    return value or None


def gateway_lock_path(state_dir: Path) -> Path:
    return state_dir / "gateway.lock"


class GatewayLockError(RuntimeError):
    """同一 state 目录已有存活网关，或锁文件读不出来（拒绝假设 stale）。"""


def acquire_gateway_lock(state_dir: Path) -> Path:
    """取得网关运行锁（持有到 shutdown）；已有存活持有者 → GatewayLockError。

    锁内容 "<pid> <creation-marker>"：marker 防 PID 复用——存活进程的 marker 与文件不符
    说明原持有者已死、pid 被无关进程复用，接管合法。非 Windows 拿不到 marker（记 0），
    退化为只按 pid 存活判定。崩溃残留的锁由这条接管路径消化，不需要人工清理。
    同进程的重复取得是**共享引用**（测试里一个进程可能装配多个 runtime 实例）；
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


def _listening_pids_for_port(port: int) -> set[int]:
    # NOTE: This implementation is Windows-specific (netstat -ano). For a
    # cross-platform alternative consider using psutil.net_connections instead
    # of shelling out to netstat and parsing its output with regex.
    try:
        completed = subprocess.run(
            ["netstat", "-ano"],
            capture_output=True,
            # 要解析输出，所以得解码——但**不能**只写 text=True：netstat 的输出在这台机器上是
            # 英文、在别的语言包下不是，按默认编码硬解会在读线程里抛 UnicodeDecodeError，
            # 于是 stdout 静默变成 None、这段兜底一个 PID 也找不到。
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=5,
        )
    except (subprocess.TimeoutExpired, OSError):
        return set()
    if completed.returncode != 0:
        return set()

    pids: set[int] = set()
    pattern = re.compile(rf"^\s*TCP\s+\S+:{port}\s+\S+\s+LISTENING\s+(\d+)\s*$", re.IGNORECASE)
    for line in completed.stdout.splitlines():
        match = pattern.match(line)
        if not match:
            continue
        try:
            pids.add(int(match.group(1)))
        except ValueError:
            continue
    return pids


def _gateway_env(settings: AppSettings, paths: LocalPaths, *, serve_web: bool) -> dict[str, str]:
    env = os.environ.copy()
    pythonpath_entries = [str(paths.repo_root / "apps" / "gateway" / "src")]
    existing_pythonpath = env.get("PYTHONPATH")
    if existing_pythonpath:
        pythonpath_entries.append(existing_pythonpath)
    env["PYTHONPATH"] = os.pathsep.join(pythonpath_entries)
    env["PROPHEX_STATE_DIR"] = str(settings.paths.state_dir)
    env["PROPHEX_HOST"] = settings.host
    env["PROPHEX_PORT"] = str(settings.port)
    env["PROPHEX_LOCAL_TOKEN"] = settings.token
    env["PROPHEX_SERVE_WEB"] = "1" if serve_web else "0"
    env["PROPHEX_WEB_DIST"] = str(paths.apps_web / "dist")
    return env


def _open_rotating_log(log_path: Path) -> RotatingFileHandler:
    """Open a RotatingFileHandler for subprocess stdout/stderr redirection.

    Subprocess writes go directly to the underlying stream and bypass the
    handler's emit path, so the handler's own rotation never triggers.
    To keep log size bounded, rotate the existing file up-front when it has
    exceeded the cap, and start a background monitor that copytruncate-rotates
    the file every 60s during the run. Pass handler.stream to Popen and call
    handler.close when done.
    """
    max_bytes = 10 * 1024 * 1024
    backup_count = 3
    with contextlib.suppress(OSError):
        if log_path.exists() and log_path.stat().st_size >= max_bytes:
            # Mirror RotatingFileHandler.doRollover naming: file.log -> file.log.1
            # -> file.log.2 -> ... -> file.log.{backup_count} (dropped).
            for i in range(backup_count, 0, -1):
                target = log_path.parent / f"{log_path.name}.{i}"
                source = log_path.parent / f"{log_path.name}.{i - 1}" if i > 1 else log_path
                if not source.exists():
                    continue
                if target.exists():
                    target.unlink()
                source.rename(target)
    _start_log_rotation_monitor(log_path, max_bytes, backup_count)
    return RotatingFileHandler(log_path, maxBytes=max_bytes, backupCount=backup_count)


_LOG_ROTATE_LOCK = threading.Lock()
_LOG_ROTATE_MONITORS: set[str] = set()


def _rotate_log_copytruncate(log_path: Path, max_bytes: int, backup_count: int) -> None:
    """Rotate an actively-written log via copytruncate.

    The subprocess holds the log file open (inherited fd), so rename-based
    rotation fails on Windows. Instead: shift older backups up, copy the live
    file to .1, then truncate the original in place — the subprocess fd stays
    valid and resumes writing to the now-empty file.
    """
    with _LOG_ROTATE_LOCK:
        try:
            if not log_path.exists() or log_path.stat().st_size < max_bytes:
                return
        except OSError:
            return
        copied = False
        for i in range(backup_count, 0, -1):
            target = log_path.parent / f"{log_path.name}.{i}"
            if i > 1:
                source = log_path.parent / f"{log_path.name}.{i - 1}"
                if not source.exists():
                    continue
                with contextlib.suppress(OSError):
                    if target.exists():
                        target.unlink()
                    source.rename(target)
            else:
                with contextlib.suppress(OSError):
                    if target.exists():
                        target.unlink()
                    shutil.copy2(log_path, target)
                    copied = True
        if not copied:
            return
        with contextlib.suppress(OSError), open(log_path, "w"):
            return


def _start_log_rotation_monitor(log_path: Path, max_bytes: int, backup_count: int) -> None:
    """Start at most one daemon thread per log path to copytruncate-rotate every 60s."""
    key = str(log_path.resolve())
    with _LOG_ROTATE_LOCK:
        if key in _LOG_ROTATE_MONITORS:
            return
        _LOG_ROTATE_MONITORS.add(key)

    def _monitor() -> None:
        while True:
            time.sleep(60.0)
            _rotate_log_copytruncate(log_path, max_bytes, backup_count)

    threading.Thread(target=_monitor, daemon=True, name=f"log-rotate-{log_path.name}").start()
