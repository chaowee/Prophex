from __future__ import annotations

import os
import subprocess
import sys

import prophex_gateway.local_runtime_core as local_runtime_core
from prophex_gateway.config import AppSettings


def launch_supervisor(
    settings: AppSettings, paths: local_runtime_core.LocalPaths, *, serve_web: bool
) -> int:
    """Spawn the resident gateway supervisor; return its pid.

    supervisor 与本进程共享控制台——关掉 Start Prophex 窗口仍然连带停掉整个运行时；
    自成进程组，stop 对网关进程组发的 CTRL_BREAK 不会误伤它。gateway-stdout.log 由
    supervisor 自己再开轮转句柄（copytruncate 对继承 fd 安全），它把 serve 子进程的
    stdout 接到同一个文件。
    """
    settings.paths.state_dir.mkdir(parents=True, exist_ok=True)
    log_path = settings.paths.state_dir / "gateway-stdout.log"
    handler = local_runtime_core._open_rotating_log(log_path)
    try:
        command = [
            sys.executable,
            "-m",
            "prophex_gateway.local_runtime_supervisor",
        ]
        process = subprocess.Popen(
            command,
            cwd=paths.repo_root,
            env=local_runtime_core._gateway_env(settings, paths, serve_web=serve_web),
            stdin=subprocess.DEVNULL,
            stdout=handler.stream,
            stderr=subprocess.STDOUT,
            close_fds=True,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
        )
    finally:
        handler.close()
    return process.pid
