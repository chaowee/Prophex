"""网关进程的常驻看护。

`local:start` 返回后，唯一活着的职责方就是这条 supervisor：spawn serve 子进程、守住
它的退出——非终局退出按退避重启（上限与任务层 `MAX_RESTART_COUNT = 3` 对齐），并把
local-control.json 的 gateway 字段更新到最新一代。`local:stop` 会**先**终止 supervisor
再终止网关（launcher 先死的顺序），所以重启循环不会与手动停止竞争；重启额度耗尽时
删掉 control 文件退出，下一次 start 从干净状态开始。网关**挂起**（活着但不健康）不在
看护范围内——那不是"进程死了"，交给用户 stop/start。

supervisor 与启动它的控制台共享控制台（关掉 Start Prophex 窗口仍会连带停掉整个运行
时），但自成进程组：stop 对网关进程组发的 CTRL_BREAK 不会误伤它。
"""

from __future__ import annotations

import argparse
import contextlib
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO, Protocol

import prophex_gateway.local_runtime_core as local_runtime_core
from prophex_gateway.config import AppSettings

#: 网关重启上限：与任务层 `task_state.MAX_RESTART_COUNT` 同值——进程层与任务层
#: 都按"重启三次还在死就是结构性故障"处理，两个数字不该各说各话。
MAX_GATEWAY_RESTARTS = 3
#: 退避节拍：连续崩溃之间的等待，逐次翻倍到 8s 封顶。
RESTART_BACKOFF_SECONDS = (2.0, 4.0, 8.0)
#: spawn 后等服务真身现身（discovery.pid）的窗口；与默认启动等待上限对齐。
SERVER_PID_WAIT_SECONDS = 60.0
SERVER_PID_POLL_SECONDS = 0.25
#: 稳定运行超过该时长后退出视为独立新故障，重置连续重启计数。
STABLE_UPTIME_RESET_SECONDS = 60.0

_DiscoverySnapshot = tuple[int | None, int | None, str | None]


class _ChildProcess(Protocol):
    """supervisor 眼里的网关子进程：测试注入假实现，生产是 `subprocess.Popen`。"""

    pid: int

    def poll(self) -> int | None: ...

    def wait(self) -> int: ...


def _gateway_command(settings: AppSettings) -> list[str]:
    return [
        sys.executable,
        "-m",
        "prophex_gateway.serve",
        "--host",
        settings.host,
        "--port",
        str(settings.port),
    ]


class GatewaySupervisor:
    def __init__(
        self,
        *,
        settings: AppSettings,
        serve_web: bool,
        stdout: IO[str],
        paths: local_runtime_core.LocalPaths,
        spawn: Callable[[AppSettings], _ChildProcess],
        wait_after_failure: Callable[[float], None] = time.sleep,
        await_server_pid: Callable[[int], int] | None = None,
    ) -> None:
        self._settings = settings
        self._serve_web = serve_web
        self._stdout = stdout
        self._paths = paths
        self._spawn = spawn
        self._wait_after_failure = wait_after_failure
        # Windows 的 venv python 是「启动器 + 真身」两层：Popen.pid 是启动器，真正写
        # discovery.json 的服务进程是它的子进程；单层解释器下服务进程即 Popen.pid 本身。
        # 可注入解析器供单元测试覆盖；默认按 spawn 前后的 discovery 快照与子进程存活态解析。
        self._await_server_pid = await_server_pid
        self._last_gateway_pid: int | None = None

    def run(self, *, should_stop: Callable[[], bool] | None = None) -> int:
        """看护循环：spawn → 记录归属 → 等退出 → 退避重启；额度耗尽放弃（退出码 1）。

        `should_stop` 是测试/将来的外部停止钩子：在重启决策点询问，返回 True 即正常收工。
        """
        restarts = 0
        while True:
            prev_discovery = self._discovery_snapshot()
            child = self._spawn(self._settings)
            server_pid = (
                self._await_server_pid(child.pid)
                if self._await_server_pid is not None
                else self._await_server_pid_from_discovery(child, prev_discovery)
            )
            self._record_child(server_pid, process_group_pid=child.pid)
            ready_at = time.monotonic() if child.poll() is None else None
            exit_code = child.wait()
            if ready_at is not None and time.monotonic() - ready_at >= STABLE_UPTIME_RESET_SECONDS:
                restarts = 0
            self._log(f"gateway exited (pid={child.pid} code={exit_code})")
            if exit_code == 0:
                local_runtime_core._unlink_if_exists(self._control_file())
                return 0
            if restarts >= MAX_GATEWAY_RESTARTS:
                self._log(
                    f"restart limit of {MAX_GATEWAY_RESTARTS} reached; giving up and removing "
                    f"{local_runtime_core.CONTROL_FILE_NAME}"
                )
                local_runtime_core._unlink_if_exists(self._control_file())
                return 1
            if should_stop is not None and should_stop():
                return 0
            delay = RESTART_BACKOFF_SECONDS[min(restarts, len(RESTART_BACKOFF_SECONDS) - 1)]
            self._log(
                f"restarting gateway in {delay:g}s (restart {restarts + 1}/{MAX_GATEWAY_RESTARTS})"
            )
            self._wait_after_failure(delay)
            restarts += 1

    def _record_child(self, gateway_pid: int, *, process_group_pid: int | None = None) -> None:
        """把网关真身 pid 与进程组 leader pid 写进 control 文件（不含明文 token，令牌只住 .token）。"""
        self._last_gateway_pid = gateway_pid
        group_pid = process_group_pid or gateway_pid
        control = {
            "gateway_pid": gateway_pid,
            "gateway_process_marker": local_runtime_core._process_start_marker(gateway_pid),
            "gateway_process_group_pid": group_pid,
            "gateway_launcher_pid": os.getpid(),
            "gateway_launcher_process_marker": local_runtime_core._process_start_marker(
                os.getpid()
            ),
            "web_mode": "gateway" if self._serve_web else "disabled",
            "ui_url": local_runtime_core._base_url(self._settings.host, self._settings.port),
            "gateway_port": self._settings.port,
            "base_url": local_runtime_core._base_url(self._settings.host, self._settings.port),
            "state_dir": str(self._settings.paths.state_dir),
            "discovery_file": str(self._settings.paths.discovery_file),
            "managed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        local_runtime_core._write_json(self._control_file(), control)

    def _control_file(self) -> Path:
        return self._settings.paths.state_dir / local_runtime_core.CONTROL_FILE_NAME

    def _await_server_pid_from_discovery(
        self, child: _ChildProcess, prev_discovery: _DiscoverySnapshot
    ) -> int:
        """轮询 discovery.json 等新一代服务进程就位（服务在启动末尾原子写入 pid 与身份标记）。

        同时支持两层 venv 启动器（服务 pid 异于 child.pid）与直连解释器（服务 pid 等于
        child.pid）：只要 discovery 快照相对 spawn 前发生了刷新且目标进程存活即采信；
        子进程若在写出 discovery 前已退出，立即返回 child.pid 推进退避计数，不空等超时窗口。
        """
        deadline = time.monotonic() + SERVER_PID_WAIT_SECONDS
        prev_pid, prev_marker, prev_started_at = prev_discovery
        while True:
            pid, marker, started_at = self._discovery_snapshot()
            if (
                pid is not None
                and (pid, marker, started_at) != (prev_pid, prev_marker, prev_started_at)
                and (
                    pid != self._last_gateway_pid
                    or (marker is not None and marker != prev_marker)
                    or (started_at is not None and started_at != prev_started_at)
                )
                and local_runtime_core._process_exists(pid)
            ):
                return pid
            if child.poll() is not None:
                return child.pid
            if time.monotonic() >= deadline:
                return child.pid
            time.sleep(SERVER_PID_POLL_SECONDS)

    def _discovery_snapshot(self) -> _DiscoverySnapshot:
        try:
            discovery = local_runtime_core._read_json(self._settings.paths.discovery_file)
        except OSError:
            return (None, None, None)
        if not isinstance(discovery, dict):
            return (None, None, None)
        try:
            pid = int(discovery.get("pid") or 0) or None
        except (TypeError, ValueError):
            pid = None
        raw_marker = discovery.get("process_marker")
        marker = int(raw_marker) if isinstance(raw_marker, int) else None
        raw_started_at = discovery.get("started_at")
        started_at = str(raw_started_at) if isinstance(raw_started_at, str) else None
        return (pid, marker, started_at)

    def _log(self, message: str) -> None:
        with contextlib.suppress(OSError, ValueError):
            self._stdout.write(f"[supervisor] {message}\n")
            self._stdout.flush()


def _spawn_gateway_process(
    settings: AppSettings,
    paths: local_runtime_core.LocalPaths,
    *,
    serve_web: bool,
    stdout: IO[str],
) -> _ChildProcess:
    settings.paths.state_dir.mkdir(parents=True, exist_ok=True)
    # 子进程 stdout 接在 supervisor 主循环打开的同一个轮转句柄上（copytruncate 对继承 fd 安全），
    # 避免每次拉起子进程都重复启动后台轮转线程。
    return subprocess.Popen(
        _gateway_command(settings),
        cwd=paths.repo_root,
        env=local_runtime_core._gateway_env(settings, paths, serve_web=serve_web),
        stdin=subprocess.DEVNULL,
        stdout=stdout,
        stderr=subprocess.STDOUT,
        close_fds=True,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="prophex-gateway-supervisor", description="Keep a Prophex Gateway process alive"
    )
    parser.parse_args(argv)
    settings = AppSettings.load()
    # serve_web 由启动方经 `_gateway_env` 写进 env：supervisor 与它的子进程保持同一决定。
    serve_web = os.getenv("PROPHEX_SERVE_WEB", "0") == "1"
    handler = local_runtime_core._open_rotating_log(settings.paths.state_dir / "gateway-stdout.log")
    stream = handler.stream
    if stream is None:
        handler.close()
        raise RuntimeError("rotating log stream unavailable for the supervisor")
    paths = local_runtime_core._local_paths()
    try:
        supervisor = GatewaySupervisor(
            settings=settings,
            serve_web=serve_web,
            stdout=stream,
            paths=paths,
            spawn=lambda app_settings: _spawn_gateway_process(
                app_settings, paths, serve_web=serve_web, stdout=stream
            ),
        )
        return supervisor.run()
    finally:
        handler.close()


if __name__ == "__main__":
    raise SystemExit(main())
