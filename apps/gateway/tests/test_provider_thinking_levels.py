"""分析 provider 的思考等级映射。

`off` 关闭 thinking；`low/high/max` 开启并发送对应 `reasoning_effort`。温度/Top P 不发送。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import SecretStr

from prophex_gateway.config import AppSettings
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.services.infra.provider_registry_service import DeepSeekProviderClient


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        ("off", {"type": "disabled"}),
        ("low", {"type": "enabled", "reasoning_effort": "low"}),
        ("high", {"type": "enabled", "reasoning_effort": "high"}),
        ("max", {"type": "enabled", "reasoning_effort": "max"}),
    ],
)
def test_analysis_thinking_level_is_sent_exactly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, level: str, expected: dict[str, str]
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "single-deepseek-test-token")
    registry = DeepSeekProviderClient(AppSettings.load())
    captured: dict[str, object] = {}

    def fake_request_json(
        _model: object,
        _path: str,
        _method: str,
        payload: str | None = None,
        _timeout: object = None,
    ) -> dict[str, Any]:
        captured["payload"] = json.loads(cast(str, payload))
        return {"choices": [{"message": {"content": "{}"}}]}

    monkeypatch.setattr(registry, "_request_json", fake_request_json)
    try:
        registry.invoke(
            DeepSeekModelSettings.model_validate(
                {"api_key": SecretStr("test-key"), "thinking_level": level}
            ),
            prompt="return an object",
            language="en-US",
            timeout_seconds=None,
        )
    finally:
        registry.shutdown()

    payload = cast(dict[str, Any], captured["payload"])
    assert payload["thinking"] == expected
    assert "temperature" not in payload and "top_p" not in payload
    assert payload["max_tokens"] == 256_000
