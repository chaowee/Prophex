"""网关看护循环：非终局退出按退避重启、上限耗尽放弃并清掉 control、逐代刷新归属。

控制台语义（关窗口即停、stop 先杀 launcher）由 local_control/stop 侧保证，这里只钉
supervisor 自己的循环判据。注入假子进程，不起真网关。
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from pathlib import Path

import pytest

from prophex_gateway.config import AppSettings
from prophex_gateway.local_runtime_core import (
    CONTROL_FILE_NAME,
    LocalPaths,
    _read_json,
)
from prophex_gateway.local_runtime_supervisor import (
    GatewaySupervisor,
    _ChildProcess,
)
from prophex_gateway.local_runtime_supervisor import (
    main as supervisor_main,
)


class _FakeChild(_ChildProcess):
    def __init__(self, pid: int, exit_code: int, *, alive_until_wait: bool = False) -> None:
        self.pid = pid
        self._exit_code = exit_code
        self._exited = not alive_until_wait

    def poll(self) -> int | None:
        return self._exit_code if self._exited else None

    def wait(self) -> int:
        self._exited = True
        return self._exit_code


def _settings_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AppSettings:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "supervisor-test-token")
    return AppSettings.load()


def _local_paths_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> LocalPaths:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    from prophex_gateway.local_runtime_core import _local_paths

    return _local_paths()


def _supervisor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    pids: Sequence[int],
    *,
    sleeps: list[float],
) -> tuple[GatewaySupervisor, list[int]]:
    """按 pid 清单造子进程工厂；pids 耗尽即抛错（循环越界 = 用例自身的编排错误）。"""
    spawn_calls: list[int] = []
    pid_queue = list(pids)

    def spawn(_settings: AppSettings) -> _FakeChild:
        if not pid_queue:
            raise AssertionError("supervisor spawned more children than the test provided")
        pid = pid_queue.pop(0)
        spawn_calls.append(pid)
        return _FakeChild(pid, exit_code=1)

    supervisor = GatewaySupervisor(
        settings=_settings_for(tmp_path, monkeypatch),
        serve_web=True,
        stdout=io.StringIO(),
        paths=_local_paths_for(tmp_path, monkeypatch),
        spawn=spawn,
        wait_after_failure=sleeps.append,
        # 恒等解析：测试里没有 discovery 可轮询，control 记的就是注入的子进程 pid。
        await_server_pid=lambda launcher_pid: launcher_pid,
    )
    return supervisor, spawn_calls


def _control_path(tmp_path: Path) -> Path:
    return tmp_path / "state" / CONTROL_FILE_NAME


def test_restarts_with_backoff_and_refreshes_the_recorded_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeps: list[float] = []
    supervisor, spawn_calls = _supervisor(tmp_path, monkeypatch, pids=[101, 202], sleeps=sleeps)

    # 第二个进程退出后喊停：两代网关、一次退避。
    def should_stop() -> bool:
        return len(spawn_calls) >= 2

    assert supervisor.run(should_stop=should_stop) == 0

    assert spawn_calls == [101, 202]
    assert sleeps == [2.0], "第一次失败后的退避是 2s"
    control = _read_json(_control_path(tmp_path))
    assert control is not None
    assert "token" not in control, "control 文件不得携带明文会话令牌"
    assert control["gateway_pid"] == 202, "control 记录的必须是最新一代网关"
    assert control["gateway_launcher_pid"] != 0, "launcher 字段是 supervisor 自己"


def test_clean_zero_exit_code_stops_supervisor_without_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeps: list[float] = []
    spawn_calls: list[int] = []

    def spawn(_settings: AppSettings) -> _FakeChild:
        spawn_calls.append(301)
        return _FakeChild(301, exit_code=0)

    supervisor = GatewaySupervisor(
        settings=_settings_for(tmp_path, monkeypatch),
        serve_web=True,
        stdout=io.StringIO(),
        paths=_local_paths_for(tmp_path, monkeypatch),
        spawn=spawn,
        wait_after_failure=sleeps.append,
        await_server_pid=lambda launcher_pid: launcher_pid,
    )

    assert supervisor.run() == 0
    assert spawn_calls == [301]
    assert sleeps == []
    assert _read_json(_control_path(tmp_path)) is None


def test_gives_up_and_removes_the_control_file_after_the_restart_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeps: list[float] = []
    supervisor, spawn_calls = _supervisor(
        tmp_path, monkeypatch, pids=[11, 12, 13, 14], sleeps=sleeps
    )

    assert supervisor.run() == 1

    assert spawn_calls == [11, 12, 13, 14], "三次重启额度对应四个子进程：第四个死后不再拉起"
    assert sleeps == [2.0, 4.0, 8.0]
    assert _read_json(_control_path(tmp_path)) is None, (
        "放弃时删掉 control——下一次 start 从干净状态开始"
    )


def test_supervisor_takes_its_serve_web_decision_from_the_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """serve_web 的决定来自 env（启动方经 `_gateway_env` 写入）：supervisor 与子进程保持一致。"""
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_SERVE_WEB", "1")
    captured: dict[str, object] = {}

    class _Handler:
        stream = io.StringIO()

        def close(self) -> None:
            pass

    class _RecordingSupervisor:
        def __init__(self, *, serve_web: bool, **_rest: object) -> None:
            captured["serve_web"] = serve_web

        def run(self) -> int:
            return 0

    monkeypatch.setattr(
        "prophex_gateway.local_runtime_supervisor.local_runtime_core._open_rotating_log",
        lambda _log_path: _Handler(),
    )
    monkeypatch.setattr(
        "prophex_gateway.local_runtime_supervisor.GatewaySupervisor", _RecordingSupervisor
    )

    assert supervisor_main([]) == 0
    assert captured["serve_web"] is True


def test_instant_crash_before_discovery_returns_without_blind_sleep_and_stops_at_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeps: list[float] = []
    poll_sleeps: list[float] = []
    spawn_calls: list[int] = []
    pids = [501, 502, 503, 504]

    def spawn(_settings: AppSettings) -> _FakeChild:
        pid = pids.pop(0)
        spawn_calls.append(pid)
        return _FakeChild(pid, exit_code=1, alive_until_wait=False)

    monkeypatch.setattr("prophex_gateway.local_runtime_supervisor.time.sleep", poll_sleeps.append)
    supervisor = GatewaySupervisor(
        settings=_settings_for(tmp_path, monkeypatch),
        serve_web=True,
        stdout=io.StringIO(),
        paths=_local_paths_for(tmp_path, monkeypatch),
        spawn=spawn,
        wait_after_failure=sleeps.append,
    )

    assert supervisor.run() == 1
    assert spawn_calls == [501, 502, 503, 504]
    assert poll_sleeps == [], "已退出的子进程不得进入 discovery 轮询盲睡"
    assert sleeps == [2.0, 4.0, 8.0]
    assert _read_json(_control_path(tmp_path)) is None


def test_direct_interpreter_discovery_matching_child_pid_is_accepted_without_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from prophex_gateway.local_runtime_core import _write_json

    poll_sleeps: list[float] = []
    settings = _settings_for(tmp_path, monkeypatch)
    paths = _local_paths_for(tmp_path, monkeypatch)

    def spawn(_settings: AppSettings) -> _FakeChild:
        _write_json(
            settings.paths.discovery_file,
            {"pid": 777, "process_marker": 9001, "started_at": "2026-11-26T00:00:00Z"},
        )
        return _FakeChild(777, exit_code=0, alive_until_wait=True)

    monkeypatch.setattr(
        "prophex_gateway.local_runtime_supervisor.local_runtime_core._process_exists",
        lambda pid: pid == 777,
    )
    monkeypatch.setattr("prophex_gateway.local_runtime_supervisor.time.sleep", poll_sleeps.append)
    supervisor = GatewaySupervisor(
        settings=settings,
        serve_web=True,
        stdout=io.StringIO(),
        paths=paths,
        spawn=spawn,
    )

    assert supervisor.run() == 0
    assert poll_sleeps == []


def test_startup_delay_before_crash_never_resets_restart_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeps: list[float] = []
    spawn_calls: list[int] = []
    pids = [601, 602, 603, 604]
    fake_clock = [0.0]

    monkeypatch.setattr(
        "prophex_gateway.local_runtime_supervisor.time.monotonic", lambda: fake_clock[0]
    )

    def spawn(_settings: AppSettings) -> _FakeChild:
        pid = pids.pop(0)
        spawn_calls.append(pid)
        return _FakeChild(pid, exit_code=1, alive_until_wait=False)

    def slow_await_pid(launcher_pid: int) -> int:
        fake_clock[0] += 65.0
        return launcher_pid

    supervisor = GatewaySupervisor(
        settings=_settings_for(tmp_path, monkeypatch),
        serve_web=True,
        stdout=io.StringIO(),
        paths=_local_paths_for(tmp_path, monkeypatch),
        spawn=spawn,
        wait_after_failure=sleeps.append,
        await_server_pid=slow_await_pid,
    )

    assert supervisor.run() == 1
    assert spawn_calls == [601, 602, 603, 604]
    assert sleeps == [2.0, 4.0, 8.0]
