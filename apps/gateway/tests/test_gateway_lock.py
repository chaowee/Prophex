"""网关运行锁：同一 state 目录同时只允许一个网关；崩溃残留按"持锁者已死"接管。

marker 的存在是为了把"pid 复用"从死锁里区分出来：存活进程的 creation-time 与文件
不符 = 原持有者已死。这条只在 Windows 上成立（marker 是 GetProcessTimes 的产物），
非 Windows 退化成按 pid 存活判定，是已声明的平台边界而不是缺陷。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from prophex_gateway.local_runtime_core import (
    GatewayLockError,
    _process_start_marker,
    _write_lock_file,
    acquire_gateway_lock,
    gateway_lock_path,
    release_gateway_lock,
)


def _dead_pid() -> int:
    """拿一个确定已退出的 pid：跑完一个子进程，退出后它的 pid 就是死锁持有者。"""
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def test_acquire_refuses_while_the_holder_is_alive(tmp_path: Path) -> None:
    child = subprocess.Popen(
        [sys.executable, "-c", "import sys; sys.stdin.read()"],
        stdin=subprocess.PIPE,
    )
    try:
        lock = gateway_lock_path(tmp_path)
        marker = _process_start_marker(child.pid) or 0
        _write_lock_file(lock, f"{child.pid} {marker}")

        with pytest.raises(GatewayLockError, match=str(child.pid)):
            acquire_gateway_lock(tmp_path)
    finally:
        if child.stdin is not None:
            child.stdin.close()
        child.kill()
        child.wait()


def test_acquire_takes_over_a_dead_holders_lock(tmp_path: Path) -> None:
    lock = gateway_lock_path(tmp_path)
    _write_lock_file(lock, f"{_dead_pid()} 12345")

    acquired = acquire_gateway_lock(tmp_path)

    assert acquired == lock
    release_gateway_lock(lock)
    # 释放后可再次取得：shutdown 语义。
    assert acquire_gateway_lock(tmp_path) == lock


@pytest.mark.skipif(os.name != "nt", reason="creation marker 只在 Windows 上存在")
def test_acquire_takes_over_when_the_pid_was_reused_with_a_different_marker(tmp_path: Path) -> None:
    lock = gateway_lock_path(tmp_path)
    own_marker = _process_start_marker(os.getpid()) or 0
    _write_lock_file(lock, f"{os.getpid()} {own_marker + 12345}")

    assert acquire_gateway_lock(tmp_path) == lock


def test_an_unreadable_lock_is_refused_and_not_cleared(tmp_path: Path) -> None:
    # 用同名目录制造"读不出来"：O_EXCL/创建报错，读内容报 OSError。
    lock = gateway_lock_path(tmp_path)
    lock.mkdir()

    with pytest.raises(GatewayLockError, match="cannot be read"):
        acquire_gateway_lock(tmp_path)

    assert lock.is_dir(), "拒绝接管时不得清掉锁——清了等于放第二个网关进来"


def test_serve_reports_a_held_lock_as_exit_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """serve 对运行锁拒绝不打 traceback：把原因说清楚、以退出码 2 结束。"""
    from prophex_gateway import serve

    def _raise_lock_error(_settings: object = None) -> object:
        raise GatewayLockError(
            "another gateway is already running for this state directory (pid 42)"
        )

    monkeypatch.setattr(serve, "_can_bind_port", lambda _host, _port: True)
    monkeypatch.setattr(serve, "create_app", _raise_lock_error)

    assert serve.main(["--port", "18499"]) == 2
    assert "already running" in capsys.readouterr().err
