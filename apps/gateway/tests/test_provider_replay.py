"""把**真实模型输出**重放进校验与装配：我们这个项目吃不吃得下模型实际会写出来的形状？

端到端用例里的 POP 是**我们自己手写的桩**——形状当然是我们想要的形状，所以"模型真会那么写"
一直是猜测。这里把 `samples/` 里录下来的原始输出喂过**真**的解析与校验
（`PersonaRunnerService._normalize_provider_output` → `PopValidatorService.validate`），
逐份对照它被录下时得到的结论。

仓里自带两份 `source: "synthetic"` 的样本，**只为让这套机制本身被跑到**（空样本集会跳过，
而"永远跳过"的用例是一条假账）；真的样本由 `-m live -k record` 在本机录（见 `samples/README.md`）。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from _canvas_prompt_sample import _derivatives, _snapshot, _technical_facts
from _provider_samples import (
    SAMPLES_DIR,
    ProviderSample,
    deterministic_bundle,
    load_samples,
)

from prophex_gateway.config import AppSettings
from prophex_gateway.models.prompting import (
    PersonaType,
    PopValidationResult,
    PromptBuildRequest,
    PromptBuildResult,
)
from prophex_gateway.models.tasks import TaskCreateRequest, WorkflowConfig
from prophex_gateway.services.analysis.persona_runner_service import PersonaRunnerService
from prophex_gateway.services.analysis.pop_validator_service import PopValidatorService
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService

_SAMPLES = load_samples()


def test_the_replay_fixture_has_at_least_one_sample() -> None:
    """样本集为空时明说：重放这条账等于不存在，而"永远跳过"的用例不会红任何人。"""
    assert _SAMPLES, (
        f"{SAMPLES_DIR} 里一份样本都没有——录制方式见 samples/README.md"
        "（`-m live -k record`，需要本机的 provider 环境）"
    )


def _prompt_for(persona: PersonaType) -> PromptBuildResult:
    """这一份样本要重放成哪个角色的提示词（`_normalize_provider_output` 只读 persona 与语言）。"""
    request = PromptBuildRequest(
        persona=persona,
        output_language="zh-CN",
        task=TaskCreateRequest(symbol="BTCUSDT", workflow=WorkflowConfig(core_steps=["technical"])),
        snapshot=_snapshot(),
        technical_facts=_technical_facts(),
        deterministic_analysis=deterministic_bundle(),
        derivatives_context=_derivatives(),
    )
    return PromptBuilderService().build(request)


def _replay(sample: ProviderSample) -> PopValidationResult:
    """录的时候怎么走，这里就怎么走：先解析（真解析器），再校验（真校验器 + 同一份确定性包）。"""
    payload = PersonaRunnerService._normalize_provider_output(
        _prompt_for(sample.persona), sample.raw_output
    )
    return PopValidatorService().validate(payload, deterministic_analysis=deterministic_bundle())


@pytest.mark.parametrize("sample", _SAMPLES, ids=[item.path.stem for item in _SAMPLES])
def test_each_sample_is_handled_the_way_it_was_recorded(sample: ProviderSample) -> None:
    """逐份对照期望：要么原样通过，要么被判降级且理由**正是**录下来的那几条。

    `expect` 是"当时真实的结论"，不是"我们希望它是什么"——校验口径改了之后这里红了，那是这条账
    在提醒结论变了：先确认新结论对，再改期望。
    """
    validation = _replay(sample)
    degraded = validation.degraded_reason or ""

    if sample.outcome == "accept":
        assert degraded == "", f"{sample.path.name} 期望原样通过，实际被降级：{degraded}"
        return
    assert sample.outcome == "degrade", f"{sample.path.name} 的 expect.outcome 取值无法识别"
    assert degraded, f"{sample.path.name} 期望被判降级，实际原样通过"
    for fragment in sample.degraded_reason_contains:
        assert fragment in degraded, (
            f"{sample.path.name} 的降级理由里没有 {fragment!r}；实际是 {degraded!r}"
        )


@pytest.mark.live
def test_record_provider_samples() -> None:
    """本机录样本：按角色真调一次模型，把**原始输出**与当时的真实结论写成一份样本。

    它标了 `live`：默认不在门禁链里跑（`addopts` 按设计排除），由你本机执行——
    需要与 `pnpm local:start` 同一套 provider 环境（密钥在设置库里或 env 里）。
    """
    from prophex_gateway.services.infra.provider_registry_service import DeepSeekProviderClient
    from prophex_gateway.services.infra.storage import SQLiteStorage
    from prophex_gateway.services.settings.settings_service import SettingsService

    app_settings = AppSettings.load()
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    service = SettingsService(storage, app_settings)
    service.initialize()
    model = service.get_model()
    if not model.api_key_present:
        pytest.skip("没有可用的 provider 密钥：先在设置页填上，或配 PROPHEX_DEEPSEEK_API_KEY")

    client = DeepSeekProviderClient(app_settings)
    recorded: list[Path] = []
    try:
        for persona in ("Technical", "Sentiment", "Judge", "FinalReporter"):
            built = _prompt_for(persona)
            result = client.invoke_completion(model, prompt=built.full_prompt, language="zh-CN")
            validation = _replay_raw(persona, result.content)
            payload = {
                "persona": persona,
                "source": "live",
                "recorded_at": datetime.now(timezone.utc).isoformat(),
                "model": model.model,
                "finish_reason": result.finish_reason,
                "prompt_chars": len(built.full_prompt),
                "raw_output": result.content,
                "expect": {
                    "outcome": "accept" if not validation.degraded_reason else "degrade",
                    "degraded_reason_contains": [
                        item for item in (validation.degraded_reason or "").split(", ") if item
                    ],
                },
            }
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            path = SAMPLES_DIR / f"{persona.lower()}-{stamp}.json"
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            recorded.append(path)
    finally:
        client.shutdown()
    print("已录样本：", *[path.name for path in recorded], sep="\n  ")


def _replay_raw(persona: PersonaType, raw_output: str) -> PopValidationResult:
    """录制路径用的同一套重放（与 `_replay` 只差一个入参形态）。"""
    payload = PersonaRunnerService._normalize_provider_output(_prompt_for(persona), raw_output)
    return PopValidatorService().validate(payload, deterministic_analysis=deterministic_bundle())
