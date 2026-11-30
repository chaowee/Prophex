# -*- coding: utf-8 -*-
"""解析失败重试的 runner 侧契约：分型、失败现场保留、坏输入的原样抛出。"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any, cast

import pytest
from pydantic import SecretStr

from prophex_gateway.models.prompting import PromptBuildResult
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.services.analysis.persona_runner_service import (
    PersonaRunnerService,
    ProviderParseError,
)


class _SettingsStub:
    def get_model(self) -> DeepSeekModelSettings:
        return DeepSeekModelSettings.model_construct(api_key=SecretStr("test-key"))


class _RegistryStub:
    def __init__(self, *, content: str, finish_reason: str) -> None:
        self._content = content
        self._finish_reason = finish_reason
        self.calls = 0

    def invoke_completion(self, _model: Any, **_kwargs: Any) -> SimpleNamespace:
        self.calls += 1
        return SimpleNamespace(
            content=self._content, finish_reason=self._finish_reason, usage={"total_tokens": 11}
        )


def _prompt() -> PromptBuildResult:
    return PromptBuildResult.model_construct(
        persona="Long",
        output_language="zh-CN",
        full_prompt="PROMPT",
        metadata={},
    )


def _runner(content: str, finish_reason: str) -> tuple[PersonaRunnerService, _RegistryStub]:
    runner = PersonaRunnerService()
    registry = _RegistryStub(content=content, finish_reason=finish_reason)
    runner.configure(
        settings_service=cast(Any, _SettingsStub()),
        provider_registry=cast(Any, registry),
        prompt_builder=cast(Any, object()),
    )
    return runner, registry


def test_a_truncated_bad_json_raises_a_parse_error_that_keeps_the_scene() -> None:
    """坏 JSON + finish_reason=length：异常带出停止原因与用量——编排层的重试提示
    靠它们分岔"压缩篇幅"还是"只回合法 JSON"。"""
    runner, _ = _runner(content='{"direction": "long", "thesis": ', finish_reason="length")

    with pytest.raises(ProviderParseError) as exc_info:
        runner.run_with_artifact(_prompt())

    assert exc_info.value.finish_reason == "length"
    assert exc_info.value.token_usage is not None
    assert exc_info.value.raw_output == '{"direction": "long", "thesis": '


def test_a_markdown_fenced_output_is_tolerated() -> None:
    runner, registry = _runner(
        content='```json\n{"persona": "Long", "summary_short": "ok"}\n```',
        finish_reason="stop",
    )

    artifact = runner.run_with_artifact(_prompt())

    assert artifact.data["persona"] == "Long"
    assert artifact.data["summary_short"] == "ok"
    assert registry.calls == 1


def test_trailing_text_after_the_first_object_is_tolerated() -> None:
    runner, registry = _runner(
        content='{"persona": "Long", "summary_short": "ok"}\n\n补充说明：这里不是 JSON。',
        finish_reason="stop",
    )

    artifact = runner.run_with_artifact(_prompt())

    assert artifact.data["persona"] == "Long"
    assert artifact.data["summary_short"] == "ok"
    assert registry.calls == 1


def test_fenced_output_with_trailing_text_is_tolerated() -> None:
    runner, registry = _runner(
        content='```json\n{"persona": "Long"}\n```\n后续说明',
        finish_reason="stop",
    )

    artifact = runner.run_with_artifact(_prompt())

    assert artifact.data["persona"] == "Long"
    assert registry.calls == 1


def test_tolerated_framing_is_logged_as_info(caplog: pytest.LogCaptureFixture) -> None:
    runner, _ = _runner(
        content='```json\n{"persona": "Long"}\n```\n后续说明',
        finish_reason="stop",
    )

    with caplog.at_level(
        logging.INFO, logger="prophex_gateway.services.analysis.persona_runner_service"
    ):
        runner.run_with_artifact(_prompt())

    assert "provider_json_tolerated" in caplog.text
    assert "trailing_chars=" in caplog.text


def test_text_before_the_first_object_is_still_a_parse_error() -> None:
    runner, registry = _runner(
        content='Here is the result: {"persona": "Long"}',
        finish_reason="stop",
    )

    with pytest.raises(ProviderParseError):
        runner.run_with_artifact(_prompt())

    assert registry.calls == 1


def test_a_non_object_inside_a_fence_is_still_rejected() -> None:
    runner, registry = _runner(content="```json\n[]\n```", finish_reason="stop")

    with pytest.raises(ProviderParseError, match="invalid_json_shape"):
        runner.run_with_artifact(_prompt())

    assert registry.calls == 1


def test_a_parse_error_is_not_retried_at_the_provider_level() -> None:
    """同样的输入重发大概率同样坏：解析失败在 provider 级重试循环外，只抛一次。"""
    runner, registry = _runner(content="not-json", finish_reason="stop")

    with pytest.raises(ProviderParseError):
        runner.run_with_artifact(_prompt())

    assert registry.calls == 1


def test_replacement_character_u_fffd_in_provider_json_raises_parse_error_for_retry() -> None:
    runner, registry = _runner(
        content='{"persona": "FinalReporter", "summary_short": "1小时筹码峰 59,817\ufffd\ufffd住现价"}',
        finish_reason="stop",
    )

    with pytest.raises(ProviderParseError, match="provider_text_corrupted_replacement_char"):
        runner.run_with_artifact(_prompt())

    assert registry.calls == 1
