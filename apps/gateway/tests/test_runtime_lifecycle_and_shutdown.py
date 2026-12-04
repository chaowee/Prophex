"""运行时生命周期、关停防死锁、代理边界与日志轮转脱敏回归测试。"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from prophex_gateway.config import AppSettings
from prophex_gateway.local_runtime_core import gateway_lock_path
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
