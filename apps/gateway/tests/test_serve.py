from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn
from fastapi import FastAPI

from prophex_gateway import serve
from prophex_gateway.config import AppSettings
from prophex_gateway.local_runtime_core import gateway_lock_path
from prophex_gateway.runtime import GatewayRuntime


def test_serve_passes_an_app_object_to_uvicorn(monkeypatch: pytest.MonkeyPatch) -> None:
    triggers: list[Callable[[], None]] = []
    shutdown_calls: list[int] = []
    received_settings: list[object] = []

    def _register_trigger(fn: Callable[[], None]) -> None:
        triggers.append(fn)

    app = FastAPI()
    app.state.runtime = SimpleNamespace(
        set_server_exit_trigger=_register_trigger,
        shutdown=lambda: shutdown_calls.append(1),
    )
    created_servers: list[_FakeServer] = []

    class _FakeServer:
        def __init__(self, config: uvicorn.Config) -> None:
            self.config = config
            self.should_exit = False
            self.ran = False
            created_servers.append(self)

        def run(self) -> None:
            self.ran = True

    def _fake_create_app(app_settings: AppSettings | None = None) -> FastAPI:
        received_settings.append(app_settings)
        return app

    monkeypatch.setattr(serve, "_can_bind_port", lambda _host, _port: True)
    monkeypatch.setattr(serve, "create_app", _fake_create_app)
    monkeypatch.setattr(
        AppSettings,
        "load",
        classmethod(lambda cls: SimpleNamespace(host="127.0.0.1", port=18432)),
    )
    monkeypatch.setattr(uvicorn, "Server", _FakeServer)

    assert serve.main(["--host", "127.0.0.1", "--port", "18499"]) == 0
    assert len(created_servers) == 1
    server = created_servers[0]
    assert server.ran is True
    assert server.config.app is app
    assert server.config.port == 18499
    assert server.config.factory is False
    assert server.config.access_log is False
    assert getattr(received_settings[0], "port", None) == 18499
    assert shutdown_calls == [1]
    assert len(triggers) == 1
    triggers[0]()
    assert server.should_exit is True


def test_serve_releases_gateway_lock_when_uvicorn_fails_before_lifespan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "serve-lock-cleanup-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")

    class _FailingServer:
        def __init__(self, config: uvicorn.Config) -> None:
            self.config = config
            self.should_exit = False

        def run(self) -> None:
            raise OSError("port bind race before ASGI lifespan")

    monkeypatch.setattr(serve, "_can_bind_port", lambda _host, _port: True)
    monkeypatch.setattr(uvicorn, "Server", _FailingServer)
    monkeypatch.setattr(GatewayRuntime, "_run_background_full_probe", lambda _self: None)

    with pytest.raises(OSError, match="port bind race"):
        serve.main(["--host", "127.0.0.1", "--port", "18511"])

    assert not gateway_lock_path(tmp_path / "state").exists()
    assert not (tmp_path / "state" / "discovery.json").exists()


def test_ready_signaling_server_writes_ready_marker_after_startup(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import asyncio

    async def _fake_startup(self: uvicorn.Server, sockets: list[object] | None = None) -> None:
        del sockets
        self.started = True

    monkeypatch.setattr(uvicorn.Server, "startup", _fake_startup)
    server = serve._ReadySignalingServer(uvicorn.Config(FastAPI()))
    asyncio.run(server.startup())
    assert "PROPHEX_GATEWAY_READY\n" in capsys.readouterr().out
