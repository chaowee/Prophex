"""Chat 运行参数。

钉：会话模型 → Chat 全局模型；思考等级直接读 Chat 设置；温度/Top P 不发送，
最大输出固定 256000；base_url/api_key 恒取分析模型；模型必须在 /models 清单里。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

import pytest
from pydantic import SecretStr

from prophex_gateway.services.chat.run_params import (
    ChatModelUnavailableError,
    ChatRunParamsResolver,
)
from prophex_gateway.services.infra.provider_catalog import DEEPSEEK_MODELS, DEEPSEEK_VISION_MODELS
from prophex_gateway.services.settings.settings_service import SettingsService


def _model(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "model": "deepseek-flash",
        "base_url": "https://api.deepseek.com",
        "api_key": SecretStr("sk-analysis"),
        "available_models": list(DEEPSEEK_MODELS),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _chat(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "model": "deepseek-flash",
        "thinking_level": "high",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class FakeSettingsService:
    def __init__(self, model: SimpleNamespace, chat: SimpleNamespace) -> None:
        self._settings = SimpleNamespace(model=model, chat_model=chat)

    def get_internal(self) -> SimpleNamespace:
        return self._settings

    def assert_model_available(self, model: str) -> None:
        if model not in self._settings.model.available_models:
            raise ValueError("model_unavailable")


def _resolver(model: SimpleNamespace, chat: SimpleNamespace) -> ChatRunParamsResolver:
    return ChatRunParamsResolver(cast(SettingsService, FakeSettingsService(model, chat)))


def test_session_none_uses_the_concrete_chat_model_and_fixed_output() -> None:
    resolver = _resolver(_model(), _chat(model="deepseek-v4-pro"))
    params = resolver.resolve_run_params(None)
    assert params.model == "deepseek-v4-pro"
    assert params.base_url == "https://api.deepseek.com"
    assert params.api_key == "sk-analysis"
    assert params.max_tokens == 256000
    assert params.thinking_enabled is True
    assert params.reasoning_effort == "high"
    assert params.supports_vision is False, "deepseek-v4-pro 只读文本"


@pytest.mark.parametrize(
    ("level", "thinking", "effort"),
    [
        ("off", False, None),
        ("low", True, "low"),
        ("high", True, "high"),
        ("max", True, "max"),
    ],
)
def test_thinking_level_maps_to_one_explicit_request_state(
    level: str, thinking: bool, effort: str | None
) -> None:
    params = _resolver(_model(), _chat(thinking_level=level)).resolve_run_params(None)
    assert params.thinking_enabled is thinking
    assert params.reasoning_effort == effort


def test_session_model_wins_and_chat_level_stays_independent_of_analysis_model() -> None:
    chat = _chat(model="deepseek-flash", thinking_level="low")
    model = _model()
    params = _resolver(model, chat).resolve_run_params("deepseek-v4-pro")
    assert params.model == "deepseek-v4-pro"
    assert params.max_tokens == 256000
    assert params.thinking_enabled is True
    assert params.reasoning_effort == "low"
    assert params.supports_vision is False
    assert params.api_key == "sk-analysis"

    model.thinking_level = "max"
    unchanged = _resolver(model, chat).resolve_run_params("deepseek-v4-pro")
    assert unchanged.reasoning_effort == "low", "分析模型思考等级不影响 Chat"


def test_model_not_in_models_list_is_refused() -> None:
    resolver = _resolver(_model(available_models=["deepseek-flash"]), _chat())
    with pytest.raises(ChatModelUnavailableError):
        resolver.resolve_run_params("deepseek-v4-pro")


def test_vision_models_are_a_subset_of_the_catalog() -> None:
    assert set(DEEPSEEK_VISION_MODELS) <= set(DEEPSEEK_MODELS)
