"""persona 结果缓存的键必须含"这次回答是哪个配置给的"那一维。

开着 `PROPHEX_PERSONA_CACHE_TTL`（默认 0＝关）时，用户在设置里换模型或调一档参数，
再跑同一个画布——提示词逐字相同。只按提示词做键就会命中上一条回答，而报告与
`token_usage` 都会把它算到新模型头上：那是"结果没变却声称是新模型判的"。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, cast

import pytest
from pydantic import SecretStr

from prophex_gateway.config import AppSettings
from prophex_gateway.models.prompting import PromptBuildResult
from prophex_gateway.models.settings import DeepSeekModelSettings
from prophex_gateway.services.analysis.persona_runner_service import PersonaRunnerService
from prophex_gateway.services.infra.provider_registry_service import (
    CompletionResult,
    DeepSeekProviderClient,
)
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService


def _prompt() -> PromptBuildResult:
    # `run_with_artifact` 这条路只读 persona / output_language / full_prompt / metadata 四格
    # （`full_prompt` 已由 `build` 渲染完），所以这里不重建一整套画布上下文。
    return cast(
        PromptBuildResult,
        SimpleNamespace(
            persona="trend_follower",
            output_language="zh-CN",
            full_prompt="同一份提示词",
            metadata={},
        ),
    )


def _runner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    model: dict[str, DeepSeekModelSettings],
) -> tuple[PersonaRunnerService, list[str]]:
    """真 provider 客户端（构造不联网）+ 只换 `get_model` 的替身；调用次数据在 `calls` 上。"""
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "persona-cache-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    provider = DeepSeekProviderClient(AppSettings.load())
    calls: list[str] = []

    def _invoke_completion(
        settings: DeepSeekModelSettings,
        *,
        prompt: str,
        language: str,
        timeout_seconds: float | None = None,
    ) -> CompletionResult:
        calls.append(settings.model)
        return CompletionResult(
            content=json.dumps({"answer": str(len(calls))}),
            finish_reason="stop",
            usage={"prompt_tokens": 10, "completion_tokens": 5},
        )

    # 打的是 `invoke_completion`：运行分析的路径走它（`invoke` 只是"只取正文"的薄入口），
    # 打在 `invoke` 上会拦不到——测试会真的发请求，然后以 401 失败。
    monkeypatch.setattr(
        provider, "invoke_completion", cast(Callable[..., CompletionResult], _invoke_completion)
    )
    runner = PersonaRunnerService(cache_ttl_seconds=60)
    # 这条路上 `prompt_builder` 只被"配好了没有"那道检查读，不参与渲染，所以给个占位。
    runner.configure(
        settings_service=cast(Any, SimpleNamespace(get_model=lambda: model["current"])),
        provider_registry=provider,
        prompt_builder=cast(PromptBuilderService, object()),
    )
    return runner, calls


def test_the_same_prompt_reuses_the_cached_answer_for_the_same_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 先钉住缓存本身是活的：否则下面那条"换模型要重跑"的断言会因为"永远不命中"而假绿。
    model = {"current": DeepSeekModelSettings(api_key=SecretStr("k"))}
    runner, calls = _runner(tmp_path, monkeypatch, model)

    runner.run_with_artifact(_prompt())
    second = runner.run_with_artifact(_prompt())

    assert calls == ["deepseek-flash"]
    assert second.data["answer"] == "1"


def test_switching_model_invalidates_the_cached_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = {"current": DeepSeekModelSettings(api_key=SecretStr("k"))}
    runner, calls = _runner(tmp_path, monkeypatch, model)
    runner.run_with_artifact(_prompt())
    runner.run_with_artifact(_prompt())
    assert calls == ["deepseek-flash"]

    model["current"] = model["current"].model_copy(update={"model": "deepseek-pro"})
    third = runner.run_with_artifact(_prompt())

    assert calls == ["deepseek-flash", "deepseek-pro"], (
        "换模型后仍命中旧缓存：报告会把上一个模型的答案算成新模型的产出"
    )
    assert third.data["answer"] == "2"


def test_a_thinking_level_change_also_invalidates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `thinking_level` 同样改变上游回答，只是它不叫"模型"。
    model = {"current": DeepSeekModelSettings(api_key=SecretStr("k"))}
    runner, calls = _runner(tmp_path, monkeypatch, model)
    runner.run_with_artifact(_prompt())
    runner.run_with_artifact(_prompt())
    assert calls == ["deepseek-flash"]

    model["current"] = model["current"].model_copy(update={"thinking_level": "low"})
    runner.run_with_artifact(_prompt())

    assert calls == ["deepseek-flash", "deepseek-flash"]


def test_the_api_key_is_never_part_of_the_cache_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 反方向也要钉住：密钥不改变回答，换一把密钥**不该**让缓存失效——
    # 更不能被喂进一个可能出现在日志里的摘要。
    model = {"current": DeepSeekModelSettings(api_key=SecretStr("k"))}
    runner, calls = _runner(tmp_path, monkeypatch, model)
    runner.run_with_artifact(_prompt())

    model["current"] = model["current"].model_copy(update={"api_key": SecretStr("another-key")})
    second = runner.run_with_artifact(_prompt())

    assert calls == ["deepseek-flash"]
    assert second.data["answer"] == "1"
