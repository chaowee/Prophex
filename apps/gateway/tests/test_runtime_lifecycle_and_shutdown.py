"""运行时生命周期、关停防死锁、端口回退对齐与代理边界回归测试（Wave 1）。"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

import pytest
from test_local_control import _FakeProbe

from prophex_gateway import local_control, local_control_doctor
from prophex_gateway.config import AppSettings
from prophex_gateway.local_runtime_core import (
    CONTROL_FILE_NAME,
    _local_paths,
    _read_json,
    _write_json,
    gateway_lock_path,
)
from prophex_gateway.runtime import GatewayRuntime
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.proxy import ProxyResolver, ProxyRuntime
from prophex_gateway.services.system.diagnostics_export_service import _sanitize_log_text


def test_request_server_exit_wakes_open_chat_sse_before_uvicorn_drains(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "shutdown-deadlock-test-token")
    runtime = GatewayRuntime(AppSettings.load())
    subscriber = runtime.chat_event_broker.subscribe("sess_1")
    triggered: list[bool] = []
    runtime.set_server_exit_trigger(lambda: triggered.append(True))

    async def _await_sentinel() -> object:
        return await subscriber.async_get(timeout=1.0)

    try:
        assert runtime.request_server_exit() is True
        assert triggered == [True]
        assert asyncio.run(_await_sentinel()) is None
    finally:
        runtime.shutdown()


def test_startup_failure_rolls_back_and_releases_gateway_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state_dir = tmp_path / "state"
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(state_dir))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "startup-rollback-test-token")
    runtime = GatewayRuntime(AppSettings.load())

    def _boom() -> None:
        raise RuntimeError("simulated_mid_startup_failure")

    monkeypatch.setattr(runtime, "_startup_locked", _boom)
    with pytest.raises(RuntimeError, match="simulated_mid_startup_failure"):
        runtime.startup()

    assert runtime._gateway_lock is None
    assert not gateway_lock_path(state_dir).exists()


def test_stop_and_doctor_honor_fallback_port_and_discovery_process_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "fallback-port-test-token")
    settings = local_control._load_settings(argparse.Namespace(gateway_port=None, host=None))
    paths = _local_paths()
    paths.state_dir.mkdir(parents=True, exist_ok=True)
    # 模拟 18432 被占用后回退至 18433，且 Windows venv 启动器 stub marker (111) 与真身 marker (999) 不同
    _write_json(
        paths.state_dir / CONTROL_FILE_NAME,
        {
            "gateway_pid": 505,
            "gateway_process_marker": 111,
            "gateway_port": 18433,
            "base_url": "http://127.0.0.1:18433",
        },
    )
    _write_json(
        paths.discovery_file,
        {
            "host": "127.0.0.1",
            "port": 18433,
            "base_url": "http://127.0.0.1:18433",
            "token": settings.token,
            "pid": 505,
            "process_marker": 999,
        },
    )

    monkeypatch.setattr(local_control_doctor, "_is_gateway_healthy", lambda *_args: True)
    monkeypatch.setattr(local_control_doctor, "_process_exists", lambda *_args: True)
    monkeypatch.setattr(
        local_control_doctor,
        "runtime_status",
        lambda *_args: {
            "migration_status": "applied",
            "schema_version": 26,
            "runtime_mode": "live",
        },
    )
    monkeypatch.setattr(
        local_control_doctor,
        "diagnostics_summary",
        lambda *_args, **_kwargs: {"overall_status": "ok", "updated_at": None, "checks": []},
    )
    assert local_control_doctor.doctor(argparse.Namespace(gateway_port=None, host=None)) == 0

    released_ports: list[int] = []

    def _record_release(_host: str, port: int, _timeout: float) -> bool:
        released_ports.append(port)
        return True

    probe = _FakeProbe(
        process_exists=lambda pid: pid == 505,
        recorded_process_matches=lambda pid, marker: pid == 505 and marker == 999,
        wait_for_port_release=_record_release,
    )
    assert local_control.stop(argparse.Namespace(gateway_port=None, host=None), probe=probe) == 0
    assert probe.terminated == [505]
    assert released_ports == [18433]
    assert _read_json(paths.discovery_file) is None


def test_find_available_port_skips_unopened_but_unbindable_winnat_port(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("prophex_gateway.local_runtime_core._is_port_open", lambda *_a: False)
    monkeypatch.setattr(
        "prophex_gateway.local_runtime_core._can_bind_port",
        lambda _host, port: port != 18432,
    )
    chosen = local_control._find_available_gateway_port("127.0.0.1", 18432, 5)
    assert chosen == 18433


def test_proxy_resolver_degrades_socks5_safely_and_bypasses_loopback_and_no_proxy() -> None:
    socks_runtime = ProxyRuntime(ProxyResolver(lambda: {"all": "socks5://127.0.0.1:10808"}))
    plan = socks_runtime.current()
    assert plan.is_direct is True
    assert plan.unsupported_scheme == "socks5"
    # 不因缺少 socksio 在构造 httpx.Client 时崩溃
    client = socks_runtime.build_client()
    client.close()

    http_resolver = ProxyResolver(
        lambda: {"https": "http://127.0.0.1:7890", "no": "api.deepseek.com,*.internal"}
    )
    assert http_resolver.resolve_for("https://fapi.binance.com/fapi/v1/time").url == (
        "http://127.0.0.1:7890"
    )
    assert http_resolver.resolve_for("http://127.0.0.1:11434/v1/models").is_direct is True
    assert http_resolver.resolve_for("https://api.deepseek.com/chat/completions").is_direct is True
    assert http_resolver.resolve_for("https://llm.corp.internal/v1").is_direct is True


def test_log_rotation_uses_full_filename_and_sanitizer_preserves_api_routes(
    tmp_path: Path,
) -> None:
    log_path = tmp_path / "gateway.log"
    service = LogService(log_path, max_bytes=120, max_backup_count=2)
    service.initialize()
    for i in range(6):
        service.info("gateway.test", f"entry-{i}-padding-to-trigger-rollover")
    service.close()
    assert (tmp_path / "gateway.log.1").exists()
    assert not (tmp_path / "gateway.1").exists()

    spaced_root = Path(r"C:\Users\Jane Doe\AppData\ProphexState")
    raw = (
        f'GET /api/v1/reports?limit=20 state="{spaced_root}\\prophex.db" '
        "peer=127.0.0.1 upstream=/fapi/v1/klines"
    )
    sanitized = _sanitize_log_text(raw, sensitive_roots=[spaced_root])
    assert "/api/v1/reports?limit=20" in sanitized
    assert "/fapi/v1/klines" in sanitized
    assert "Jane Doe" not in sanitized
    assert "127.0.0.1" not in sanitized
