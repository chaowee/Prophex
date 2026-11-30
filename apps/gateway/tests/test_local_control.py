from __future__ import annotations

import argparse
import email.message
import logging
import os
import urllib.error
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from prophex_gateway import local_control, local_control_doctor
from prophex_gateway.local_runtime_core import (
    CONTROL_FILE_NAME,
    LocalCheck,
    _local_paths,
    _read_json,
    _write_json,
)
from prophex_gateway.local_runtime_diagnostics import (
    normalize_local_check,
    print_readiness_summary,
)
from prophex_gateway.local_runtime_ownership import ProcessProbe, cleanup_stale_runtime


def test_connection_overrides_work_before_or_after_the_command() -> None:
    parser = local_control.build_parser()

    before = parser.parse_args(["--gateway-port", "18433", "start", "--no-web"])
    after = parser.parse_args(["start", "--gateway-port", "18434", "--no-web"])

    assert before.gateway_port == 18433
    assert after.gateway_port == 18434


class _FakeProbe(ProcessProbe):
    """最小 ProcessProbe 替身：行为钩子经 __init__ 的类型化可调用注入。

    此前测试给实例方法赋 lambda 注入行为——mypy 视为「给方法赋值」（method-assign），
    且 lambda 形参名与真实签名的漂移（如 _marker vs marker）不会被静态发现。
    钩子现为带类型声明的实例属性，赋值即受检；未注入时用保守默认值。
    """

    def __init__(
        self,
        *,
        process_exists: Callable[[int | None], bool] | None = None,
        recorded_process_matches: Callable[[int, object], bool] | None = None,
        terminate_process: Callable[[int | None], bool] | None = None,
        wait_for_process_exit: Callable[[int | None], bool] | None = None,
        wait_for_port_release: Callable[..., bool] | None = None,
        is_port_open: Callable[..., bool] | None = None,
        request_graceful_shutdown: Callable[[str, str], bool] | None = None,
    ) -> None:
        self.terminated: list[int] = []
        self._process_exists = process_exists
        self._recorded_process_matches = recorded_process_matches
        self._terminate_process = terminate_process
        self._wait_for_process_exit = wait_for_process_exit
        self._wait_for_port_release = wait_for_port_release
        self._is_port_open = is_port_open
        self._request_graceful_shutdown = request_graceful_shutdown

    def process_exists(self, pid: int | None) -> bool:
        if self._process_exists is not None:
            return self._process_exists(pid)
        return False

    def terminate_process(self, pid: int | None) -> bool:
        if self._terminate_process is not None:
            return self._terminate_process(pid)
        self.terminated.append(pid or 0)
        return True

    def wait_for_process_exit(self, pid: int | None) -> bool:
        if self._wait_for_process_exit is not None:
            return self._wait_for_process_exit(pid)
        return True

    def wait_for_port_release(self, host: str, port: int, timeout: float) -> bool:
        if self._wait_for_port_release is not None:
            return self._wait_for_port_release(host, port, timeout)
        return True

    def is_port_open(self, host: str, port: int) -> bool:
        if self._is_port_open is not None:
            return self._is_port_open(host, port)
        return False

    def terminate_listening_pids(self, port: int, *, allowed_pids: set[int] | None = None) -> bool:
        return False

    def process_start_marker(self, pid: int | None) -> int | None:
        return None

    def recorded_process_matches(self, pid: int, marker: object) -> bool:
        if self._recorded_process_matches is not None:
            return self._recorded_process_matches(pid, marker)
        return False

    def request_graceful_shutdown(self, base_url: str, token: str) -> bool:
        if self._request_graceful_shutdown is not None:
            return self._request_graceful_shutdown(base_url, token)
        return False


def test_stop_retains_control_records_when_a_managed_process_remains(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    paths = _local_paths()
    paths.state_dir.mkdir(parents=True)
    _write_json(
        paths.state_dir / CONTROL_FILE_NAME,
        {"gateway_pid": 202, "web_mode": "gateway", "ui_url": "http://127.0.0.1:18432"},
    )
    _write_json(paths.discovery_file, {"pid": 202})
    probe = _FakeProbe()
    probe._recorded_process_matches = lambda pid, _marker: pid == 202
    probe._terminate_process = lambda _pid: False
    probe._wait_for_process_exit = lambda pid: pid != 202
    probe._wait_for_port_release = lambda *_args: True

    result = local_control.stop(argparse.Namespace(gateway_port=None, host=None), probe=probe)

    assert result == 1
    assert _read_json(paths.state_dir / CONTROL_FILE_NAME) is not None
    assert _read_json(paths.discovery_file) is not None


def test_stop_never_terminates_an_unverified_reused_pid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    paths = _local_paths()
    paths.state_dir.mkdir(parents=True)
    _write_json(paths.state_dir / CONTROL_FILE_NAME, {"gateway_pid": 202})
    _write_json(paths.discovery_file, {"pid": 202})
    probe = _FakeProbe()
    probe._process_exists = lambda pid: pid == 202
    probe._recorded_process_matches = lambda *_args: False
    probe._wait_for_port_release = lambda *_args: True

    result = local_control.stop(argparse.Namespace(gateway_port=None, host=None), probe=probe)

    assert result == 0
    assert probe.terminated == []
    assert _read_json(paths.state_dir / CONTROL_FILE_NAME) is None
    assert _read_json(paths.discovery_file) is None


def test_cleanup_never_terminates_an_unverified_reused_pid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    paths = _local_paths()
    paths.state_dir.mkdir(parents=True)
    _write_json(paths.state_dir / CONTROL_FILE_NAME, {"gateway_pid": 202})
    _write_json(paths.discovery_file, {"pid": 202})
    probe = _FakeProbe()
    probe._process_exists = lambda pid: pid == 202
    probe._recorded_process_matches = lambda *_args: False
    probe._wait_for_port_release = lambda *_args: True
    probe._is_port_open = lambda *_args: False

    settings = local_control._load_settings(argparse.Namespace(gateway_port=None, host=None))
    cleanup_stale_runtime(settings, probe=probe)

    assert probe.terminated == []
    assert _read_json(paths.state_dir / CONTROL_FILE_NAME) is None
    assert _read_json(paths.discovery_file) is None


def test_local_doctor_no_longer_softens_a_failing_model_check() -> None:
    """未配置在源头就是 attention，doctor 不再替 deepseek_model 软化 fail——
    「已配置但探测失败」必须以 fail 走完 doctor（退出码 1）。"""
    check = normalize_local_check(LocalCheck("deepseek_model", "fail", "probe failed"))

    assert check.status == "fail"


def test_local_doctor_still_softens_the_market_leg_failures() -> None:
    """行情腿的 fail 仍被软化——软化只作用于单列的 market_live 一格。"""
    check = normalize_local_check(LocalCheck("market_live", "fail", "down"))

    assert check.status == "attention"


def test_local_doctor_no_longer_softens_the_readiness_aggregate_name() -> None:
    """病灶的钉子：聚合名 readiness 不在软化集合里——doctor 未单列成因的
    fail 不得被这个名字吞掉（否则「诊断失败而 doctor 退出 0」会复活）。"""
    check = normalize_local_check(LocalCheck("readiness", "fail", "overall fail"))

    assert check.status == "fail"


def test_status_readiness_summary_reports_the_gateway_verbatim(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """status/start 的 readiness 行是网关原话，不再本地软化重算——
    同一轮 status 会打出 readiness=fail 与 Readiness: attention 两个结论。"""
    caplog.set_level(logging.INFO, logger="prophex_gateway.local_runtime_diagnostics")

    print_readiness_summary(
        {
            "overall_status": "fail",
            "checks": [
                {"check_id": "market_live", "status": "fail", "detail": "source down"},
                {"check_id": "deepseek_model", "status": "attention", "detail": "缺少 API 密钥"},
            ],
        }
    )

    messages = [record.getMessage() for record in caplog.records]
    assert "Readiness: fail" in messages
    assert "[fail] market_live: source down" in messages
    assert "[attention] deepseek_model: 缺少 API 密钥" in messages


def test_local_doctor_lists_every_server_check_and_propagates_a_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """端到端护栏：doctor 把服务端检查**全部单列**，任何一项 fail 都
    以自己的名字打印并把退出码带到 1——不再有聚合 readiness 行可吞成因。

    回归史：这里只单列 market_live / deepseek_model，其余检查的 fail 只活在
    聚合行里，而聚合名在软化集合中——网关诊断「失败」时 doctor 退出 0。
    """
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    settings = local_control._load_settings(argparse.Namespace(gateway_port=None, host=None))
    paths = _local_paths()
    paths.state_dir.mkdir(parents=True, exist_ok=True)
    _write_json(
        paths.discovery_file,
        # token 用本机 settings 的：让 state_directory 成为唯一的 fail，退出码钉子才成立。
        {
            "base_url": "http://127.0.0.1:1",
            "token": settings.token,
            "pid": 202,
            "port": settings.port,
        },
    )

    monkeypatch.setattr(local_control_doctor, "_is_gateway_healthy", lambda *_args: True)
    monkeypatch.setattr(local_control_doctor, "_process_exists", lambda *_args: True)
    monkeypatch.setattr(
        local_control_doctor,
        "runtime_status",
        lambda *_args: {"migration_status": "applied", "schema_version": 1, "runtime_mode": "live"},
    )
    monkeypatch.setattr(
        local_control_doctor,
        "diagnostics_summary",
        lambda *_args, **_kwargs: {
            "overall_status": "fail",
            "updated_at": None,
            "checks": [
                {"check_id": "state_directory", "status": "fail", "detail": "not writable"},
                {"check_id": "market_live", "status": "fail", "detail": "source down"},
                {"check_id": "deepseek_model", "status": "attention", "detail": "缺少 API 密钥"},
            ],
        },
    )
    caplog.set_level(logging.INFO, logger="prophex_gateway.local_control_doctor")

    result = local_control_doctor.doctor(argparse.Namespace(gateway_port=None, host=None))

    messages = [record.getMessage() for record in caplog.records]
    # 未单列成因的 fail 以自己的名字打印，且把退出码带到 1。
    assert "[fail] state_directory: not writable" in messages
    # 行情腿照旧软化；未配置的模型在源头就是 attention。
    assert "[attention] market_live: source down" in messages
    assert "[attention] deepseek_model: 缺少 API 密钥" in messages
    # 聚合行不复存在。
    assert not [message for message in messages if "readiness:" in message]
    assert result == 1


def _token_rejection(*_args: Any) -> dict[str, Any]:
    """401 拒绝（hdrs 按类型要求给真实 Message，mypy 不收 None）。"""
    raise urllib.error.HTTPError(
        "http://127.0.0.1:1", 401, "Unauthorized", email.message.Message(), None
    )


def test_local_doctor_names_a_token_rejection_instead_of_blaming_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """CLI 令牌被运行中的网关拒绝时，doctor 单列 gateway_auth fail——
    不许它顶着 sqlite_migration 的名字让人去查数据库。"""
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    settings = local_control._load_settings(argparse.Namespace(gateway_port=None, host=None))
    paths = _local_paths()
    paths.state_dir.mkdir(parents=True, exist_ok=True)
    _write_json(
        paths.discovery_file,
        # token 用本机 settings 的：让 gateway_auth 成为唯一的 fail。
        {
            "base_url": "http://127.0.0.1:1",
            "token": settings.token,
            "pid": 202,
            "port": settings.port,
        },
    )

    monkeypatch.setattr(local_control_doctor, "_is_gateway_healthy", lambda *_args: True)
    monkeypatch.setattr(local_control_doctor, "_process_exists", lambda *_args: True)
    monkeypatch.setattr(local_control_doctor, "runtime_status", _token_rejection)
    caplog.set_level(logging.INFO, logger="prophex_gateway.local_control_doctor")

    result = local_control_doctor.doctor(argparse.Namespace(gateway_port=None, host=None))

    messages = [record.getMessage() for record in caplog.records]
    assert "[fail] gateway_auth: CLI token rejected by the running gateway" in messages
    assert not [message for message in messages if "sqlite_migration: fail" in message]
    assert result == 1


def test_start_warns_when_the_reused_gateway_rejects_this_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """复用分支在 health 通过（401 也算健康）后用本机令牌真验一次——
    被拒绝时必须把「control 里记录的 token 未经验证」说出来。"""
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    settings = local_control._load_settings(argparse.Namespace(gateway_port=None, host=None))
    paths = _local_paths()
    paths.state_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        local_control, "_read_json", lambda _path: {"base_url": "http://127.0.0.1:1", "pid": 202}
    )
    monkeypatch.setattr(local_control, "_is_gateway_healthy", lambda *_args: True)
    monkeypatch.setattr(local_control, "runtime_status", _token_rejection)
    caplog.set_level(logging.WARNING, logger="prophex_gateway.local_control")

    gateway = local_control._resolve_gateway(
        argparse.Namespace(gateway_port=None, host=None, no_web=False), settings, paths
    )

    assert isinstance(gateway, local_control.GatewayInfo)
    warnings = [record.getMessage() for record in caplog.records]
    assert any("unverified" in message for message in warnings), warnings


def test_start_blocks_while_a_live_start_lock_is_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    paths = _local_paths()
    paths.state_dir.mkdir(parents=True)
    # 写入 live lock（当前进程持有），start 应因互斥返回 2
    lock_path = paths.state_dir / "start.lock"
    lock_path.write_text(f"{os.getpid()} 0\n", encoding="utf-8")

    result = local_control.start(argparse.Namespace(gateway_port=None, host=None))

    assert result == 2
    assert lock_path.exists()  # live lock 未被清除


def test_stop_clears_a_stale_start_lock_but_not_a_live_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    paths = _local_paths()
    paths.state_dir.mkdir(parents=True)
    probe = _FakeProbe()

    # stale：持有者已死 → stop 清除
    stale = paths.state_dir / "start.lock"
    stale.write_text("9999 0\n", encoding="utf-8")
    local_control.stop(argparse.Namespace(gateway_port=None, host=None), probe=probe)
    assert not stale.exists()

    # live：持有者存活 → stop 保留
    live = paths.state_dir / "start.lock"
    live.write_text(f"{os.getpid()} 0\n", encoding="utf-8")
    probe._process_exists = lambda pid: pid == os.getpid()
    local_control.stop(argparse.Namespace(gateway_port=None, host=None), probe=probe)
    assert live.exists()


def test_stop_terminates_supervisor_before_requesting_graceful_gateway_shutdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    paths = _local_paths()
    paths.state_dir.mkdir(parents=True)
    _write_json(
        paths.state_dir / CONTROL_FILE_NAME,
        {
            "gateway_pid": 202,
            "gateway_process_marker": 2222,
            "gateway_launcher_pid": 101,
            "gateway_launcher_process_marker": 1111,
            "base_url": "http://127.0.0.1:18432",
        },
    )
    _write_json(
        paths.discovery_file,
        {
            "pid": 202,
            "process_marker": 2222,
            "base_url": "http://127.0.0.1:18432",
            "port": 18432,
        },
    )
    events: list[str] = []
    alive = {101, 202}

    def terminate(pid: int | None) -> bool:
        events.append(f"terminate:{pid}")
        if pid is not None:
            alive.discard(pid)
        return True

    def wait_exit(pid: int | None) -> bool:
        events.append(f"wait:{pid}")
        return pid not in alive

    def graceful(base_url: str, _token: str) -> bool:
        events.append(f"graceful:{base_url}:launcher_alive={101 in alive}")
        alive.discard(202)
        return True

    probe = _FakeProbe(
        process_exists=lambda pid: pid in alive,
        recorded_process_matches=lambda pid, marker: (pid, marker) in {(101, 1111), (202, 2222)},
        terminate_process=terminate,
        wait_for_process_exit=wait_exit,
        wait_for_port_release=lambda *_args: True,
        request_graceful_shutdown=graceful,
    )

    assert local_control.stop(argparse.Namespace(gateway_port=None, host=None), probe=probe) == 0
    assert events == [
        "terminate:101",
        "wait:101",
        "graceful:http://127.0.0.1:18432:launcher_alive=False",
        "wait:202",
    ]
