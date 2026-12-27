"""共享 provider 客户端/协议层的跨路径回归：JSON 兜底响应、cache 用量与错误码换算。"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from prophex_gateway.config import AppSettings
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.services.infra.provider_protocol import (
    ProviderClientError,
    classify_http_status,
    compact_provider_error,
)
from prophex_gateway.services.infra.provider_registry_service import DeepSeekProviderClient


def test_persona_completion_shares_the_json_body_parser_and_cache_usage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "provider-client-test-token")
    body = {
        "choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": 5000,
            "completion_tokens": 300,
            "prompt_tokens_details": {"cached_tokens": 4200},
        },
    }
    client = DeepSeekProviderClient(
        AppSettings.load(),
        client_factory=lambda: httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=body, request=request)
            )
        ),
    )
    try:
        result = client.invoke_completion(
            DeepSeekModelSettings(api_key=SecretStr("sk-test")), prompt="return json"
        )
    finally:
        client.shutdown()

    assert result.content == '{"ok": true}'
    assert result.finish_reason == "stop"
    assert result.usage == {
        "prompt_tokens": 5000,
        "completion_tokens": 300,
        "prompt_cache_hit_tokens": 4200,
    }


def test_persona_stream_parses_sse_and_keeps_prompt_shape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "provider-client-test-token")
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode("utf-8"))
        frames = [
            b'data: {"choices":[{"delta":{"content":"{\\"ok\\": true}"}}]}\n\n',
            b'data: {"choices":[{"delta":{},"finish_reason":"stop"}],'
            b'"usage":{"prompt_tokens":10,"completion_tokens":2}}\n\n',
            b"data: [DONE]\n\n",
        ]
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=iter(frames),
            request=request,
        )

    client = DeepSeekProviderClient(
        AppSettings.load(),
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    try:
        result = client.invoke_completion(
            DeepSeekModelSettings(api_key=SecretStr("sk-test")),
            prompt="return an object",
            language="en-US",
        )
    finally:
        client.shutdown()

    assert result.content == '{"ok": true}'
    assert result.finish_reason == "stop"
    assert result.usage == {"prompt_tokens": 10, "completion_tokens": 2}
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}
    assert body["response_format"] == {"type": "json_object"}
    messages = body["messages"]
    assert isinstance(messages, list)
    assert messages[0]["role"] == "system"
    assert messages[1]["content"].endswith("Return valid JSON only.")


def test_compact_error_keeps_probe_and_persona_codes_stable() -> None:
    failures = [
        (classify_http_status(401, "secret body"), ("http_401", None)),
        (classify_http_status(402, "secret body"), ("http_402", None)),
        (classify_http_status(503, "secret body"), ("http_503", None)),
        (classify_http_status(429, "slow down"), ("http_429_rate_limited", None)),
        (classify_http_status(400, "maximum context length exceeded"), ("http_400", None)),
    ]
    for failure, expected in failures:
        error = ProviderClientError(failure.code, failure.detail, status_code=failure.status_code)
        assert compact_provider_error(error) == expected
