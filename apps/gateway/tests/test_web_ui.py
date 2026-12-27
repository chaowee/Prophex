from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from prophex_gateway.config import AppSettings
from prophex_gateway.web_static import install_web_ui, is_trusted_host_header


def _write_dist(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><head><title>Prophex</title></head>"
        '<body><div id="root"></div></body></html>',
        encoding="utf-8",
    )
    (dist / "favicon.svg").write_text("<svg></svg>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('prophex');", encoding="utf-8")
    (dist / "assets" / "font.woff2").write_bytes(b"font")
    (dist / ".prophex-build.json").write_text("{}", encoding="utf-8")
    return dist


@contextmanager
def _web_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    token: str = "web-ui-test-token",
    log_level: str = "info",
    language_provider: Callable[[], str] | None = None,
) -> Iterator[tuple[TestClient, Path]]:
    dist = _write_dist(tmp_path)
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", token)
    monkeypatch.setenv("PROPHEX_SERVE_WEB", "1")
    monkeypatch.setenv("PROPHEX_WEB_DIST", str(dist))
    monkeypatch.setenv("PROPHEX_WEB_LOG_LEVEL", log_level)

    app = FastAPI()

    @app.get("/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    install_web_ui(app, AppSettings.load(), language_provider=language_provider)
    with TestClient(app, base_url="http://127.0.0.1:18432") as client:
        yield client, dist


def test_index_injects_runtime_config_without_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _web_client(tmp_path, monkeypatch, log_level="warning") as (client, _dist):
        response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "window.__PROPHEX_CONFIG__" in response.text
    assert '"localToken":"web-ui-test-token"' in response.text
    assert '"logLevel":"warn"' in response.text
    assert '"gatewayOrigin":""' in response.text
    assert '"language":"zh-CN"' in response.text


def test_index_injects_the_current_ui_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _web_client(tmp_path, monkeypatch, language_provider=lambda: "en-US") as (client, _dist):
        response = client.get("/")

    assert response.status_code == 200
    assert '"language":"en-US"' in response.text


def test_token_cannot_break_out_of_the_injected_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _web_client(tmp_path, monkeypatch, token="token-</script>-123") as (client, _dist):
        response = client.get("/")

    assert response.status_code == 200
    assert "token-\\u003c/script\\u003e-123" in response.text
    assert response.text.count("</script>") == 1


def test_assets_are_immutable_and_fonts_keep_their_mime_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _web_client(tmp_path, monkeypatch) as (client, _dist):
        asset = client.get("/assets/app.js")
        font = client.get("/assets/font.woff2")
        favicon = client.get("/favicon.svg")

    assert asset.status_code == 200
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert asset.headers["x-content-type-options"] == "nosniff"
    assert font.status_code == 200
    assert font.headers["content-type"].startswith("font/woff2")
    assert favicon.status_code == 200
    assert favicon.headers["cache-control"] == "public, max-age=3600"


def test_unknown_paths_keep_the_api_404_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _web_client(tmp_path, monkeypatch) as (client, _dist):
        api = client.get("/api/v1/definitely-not-a-route")
        health = client.get("/health")
        docs = client.get("/docs")

    assert api.status_code == 404
    assert api.json() == {"detail": "Not Found"}
    assert health.status_code == 200
    assert docs.status_code == 200
    assert docs.headers["content-type"].startswith("text/html")


def test_index_html_and_extensionless_paths_serve_the_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _web_client(tmp_path, monkeypatch) as (client, _dist):
        index_html = client.get("/index.html")
        deep_link = client.get("/workspace")

    assert index_html.status_code == 200
    assert "__PROPHEX_CONFIG__" in index_html.text
    assert deep_link.status_code == 200
    assert "__PROPHEX_CONFIG__" in deep_link.text


def test_dotfiles_and_traversal_cannot_escape_the_dist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _web_client(tmp_path, monkeypatch) as (client, _dist):
        dotfile = client.get("/.prophex-build.json")
        traversal = client.get("/%2e%2e/secret")

    assert dotfile.status_code == 404
    assert traversal.status_code == 404


def test_missing_assets_fail_loudly_instead_of_serving_an_empty_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "web-ui-test-token")
    monkeypatch.setenv("PROPHEX_SERVE_WEB", "1")
    monkeypatch.setenv("PROPHEX_WEB_DIST", str(tmp_path / "missing"))

    app = FastAPI()
    with pytest.raises(RuntimeError, match="does not contain index.html"):
        install_web_ui(app, AppSettings.load())


def test_disabled_web_serving_leaves_the_api_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "web-ui-test-token")
    monkeypatch.setenv("PROPHEX_SERVE_WEB", "0")
    monkeypatch.delenv("PROPHEX_WEB_DIST", raising=False)

    app = FastAPI()

    @app.get("/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    install_web_ui(app, AppSettings.load())
    with TestClient(app) as client:
        assert client.get("/").status_code == 404
        assert client.get("/health").json() == {"ok": True}


def test_index_sets_csp_nonce_and_blocks_foreign_host_dns_rebinding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import re

    with _web_client(tmp_path, monkeypatch) as (client, _dist):
        ok = client.get("/", headers={"Host": "127.0.0.1:18432"})
        rebind_index = client.get("/", headers={"Host": "attacker.example:18432"})
        rebind_health = client.get("/health", headers={"Host": "attacker.example:18432"})

    assert ok.status_code == 200
    assert ok.headers["x-frame-options"] == "DENY"
    csp = ok.headers["content-security-policy"]
    match = re.search(r"'nonce-([A-Za-z0-9_-]+)'", csp)
    assert match is not None
    nonce = match.group(1)
    assert (
        f'<script nonce="{nonce}" data-prophex-runtime-config="1">window.__PROPHEX_CONFIG__='
        in ok.text
    )
    assert "ws: wss:" not in csp
    assert "connect-src 'self' ws://127.0.0.1:* ws://localhost:* ws://[::1]:*;" in csp

    assert rebind_index.status_code == 421
    assert "localToken" not in rebind_index.text
    assert rebind_health.status_code == 421


def test_host_guard_only_trusts_explicitly_allowed_test_hosts() -> None:
    assert is_trusted_host_header("127.0.0.1:18432", configured_host="127.0.0.1")
    assert is_trusted_host_header("localhost:18432", configured_host="127.0.0.1")
    assert not is_trusted_host_header("testserver", configured_host="127.0.0.1")
    assert is_trusted_host_header(
        "testserver",
        configured_host="127.0.0.1",
        allowed_hosts=frozenset({"testserver"}),
    )
    assert not is_trusted_host_header("attacker.example", configured_host="127.0.0.1")


def test_desktop_host_flag_allows_tauri_ipc_in_csp_without_injecting_a_client_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_DESKTOP_HOST", "1")
    with _web_client(tmp_path, monkeypatch) as (client, _dist):
        response = client.get("/")

    assert response.status_code == 200
    assert "desktopHost" not in response.text
    csp = response.headers["content-security-policy"]
    assert "ws: wss:" not in csp
    assert (
        "connect-src 'self' ws://127.0.0.1:* ws://localhost:* ws://[::1]:* "
        "ipc: http://ipc.localhost;"
    ) in csp


def test_explicit_non_loopback_host_keeps_same_origin_websocket_in_csp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_HOST", "192.168.1.50")
    with _web_client(tmp_path, monkeypatch) as (client, _dist):
        response = client.get("/", headers={"Host": "192.168.1.50:18432"})

    assert response.status_code == 200
    csp = response.headers["content-security-policy"]
    assert "ws://192.168.1.50:* wss://192.168.1.50:*" in csp
    assert "ws: wss:" not in csp
