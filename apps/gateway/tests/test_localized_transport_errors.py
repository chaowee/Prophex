"""传输层拒绝文案跟随请求语言（请求体超限 / 非法 Content-Length / 非法 Host）。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send

from prophex_gateway.app import MaxBodySizeMiddleware, create_app
from prophex_gateway.web_static import LoopbackHostMiddleware


def _run_body_rejection(
    content_length: bytes, *, language: str, max_bytes: int = 4
) -> tuple[int, dict[str, Any]]:
    sent: list[Message] = []

    async def downstream(_scope: Scope, _receive: Receive, _send: Send) -> None:
        raise AssertionError("rejected request must not reach downstream")

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Message) -> None:
        sent.append(message)

    middleware = MaxBodySizeMiddleware(
        downstream, max_bytes=max_bytes, language_provider=lambda: language
    )
    asyncio.run(
        middleware(
            {"type": "http", "method": "POST", "headers": [(b"content-length", content_length)]},
            receive,
            send,
        )
    )
    status = int(cast(int, sent[0]["status"]))
    body = json.loads(bytes(cast(bytes, sent[1]["body"])).decode("utf-8"))
    return status, body


def test_body_limit_rejection_uses_request_language() -> None:
    status_zh, body_zh = _run_body_rejection(b"10", language="zh-CN")
    status_en, body_en = _run_body_rejection(b"10", language="en-US")
    assert status_zh == 413 and body_zh["error"] == "payload_too_large"
    assert "请求体超过" in body_zh["message"]
    assert status_en == 413 and body_en["message"] == "Request body exceeds maximum allowed size."


def test_invalid_content_length_rejection_uses_request_language() -> None:
    status_zh, body_zh = _run_body_rejection(b"-1", language="zh-CN")
    status_en, body_en = _run_body_rejection(b"oops", language="en-US")
    assert status_zh == 400 and body_zh["error"] == "invalid_content_length"
    assert "不能为负数" in body_zh["message"]
    assert (
        status_en == 400 and body_en["message"] == "Content-Length header is not a valid integer."
    )


def test_invalid_host_rejection_uses_request_language() -> None:
    async def run() -> dict[str, Any]:
        sent: list[Message] = []

        async def downstream(_scope: Scope, _receive: Receive, _send: Send) -> None:
            raise AssertionError("rejected host must not reach downstream")

        async def receive() -> Message:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: Message) -> None:
            sent.append(message)

        middleware = LoopbackHostMiddleware(
            downstream,
            configured_host="127.0.0.1",
            language_provider=lambda: "en-US",
        )
        await middleware(
            {"type": "http", "headers": [(b"host", b"evil.example")]},
            receive,
            send,
        )
        assert sent[0]["status"] == 421
        return cast(dict[str, Any], json.loads(bytes(cast(bytes, sent[1]["body"])).decode("utf-8")))

    body = asyncio.run(run())
    assert body["error"] == "invalid_host"
    assert body["message"] == "Invalid Host header."


def test_unhandled_exception_message_uses_saved_language_after_middleware_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "localized-500-token")
    app = create_app()

    @app.get("/__boom__")
    def boom() -> None:
        raise RuntimeError("boom")

    headers = {"X-Prophex-Token": "localized-500-token"}
    with TestClient(
        app, base_url="http://127.0.0.1:18432", raise_server_exceptions=False
    ) as client:
        settings_data = client.get("/api/v1/settings", headers=headers).json()["data"]
        update_payload = {
            "model": settings_data["model"],
            "system": {**settings_data["system"], "language": "en-US"},
            "workflow_defaults": settings_data["workflow_defaults"],
            "trading_profile": settings_data["trading_profile"],
            "chat_model": settings_data["chat_model"],
        }
        assert (
            client.put("/api/v1/settings", headers=headers, json=update_payload).status_code == 200
        )
        response = client.get("/__boom__", headers=headers)

    assert response.status_code == 500
    body = response.json()
    assert body["error"] == "internal_error"
    assert body["message"] == "An internal error occurred."
