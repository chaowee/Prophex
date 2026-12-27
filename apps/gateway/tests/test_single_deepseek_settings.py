import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import httpx
import pytest
from _route_helpers import iter_effective_routes
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from prophex_gateway.app import create_app
from prophex_gateway.config import AppSettings
from prophex_gateway.models.model_ids import normalize_model_id
from prophex_gateway.models.prompting import PromptBuildResult
from prophex_gateway.models.settings import (
    DeepSeekModelSettings,
    PromptTemplateSettings,
    SettingsUpdateRequest,
)
from prophex_gateway.services.analysis.persona_runner_service import PersonaRunnerService
from prophex_gateway.services.infra.encryption import resolve_encryption_key
from prophex_gateway.services.infra.provider_catalog import (
    normalize_available_models,
    normalize_base_url,
)
from prophex_gateway.services.infra.provider_registry_service import (
    DeepSeekProviderClient,
    ProviderRegistryError,
)
from prophex_gateway.services.infra.storage import SQLiteStorage
from prophex_gateway.services.prompt_builder.prompt_builder_service import PromptBuilderService
from prophex_gateway.services.prompt_builder.zh_role_contracts import ZH_PERSONA_DESCRIPTIONS
from prophex_gateway.services.settings.prompt_templates import chat_prompt_template_specs
from prophex_gateway.services.settings.prompt_templates_zh import PROMPT_TEMPLATE_SPECS_ZH
from prophex_gateway.services.settings.settings_payload import build_prompt_templates_from_specs
from prophex_gateway.services.settings.settings_service import (
    PromptTemplatesNotEditableError,
    SettingsService,
)


def test_a_persisted_payload_with_retired_fields_still_loads_its_model_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `parameter_preset`、温度、Top P、最大输出都已退役，而库里旧 payload 仍带着它们；
    # 模型是 extra="forbid"，读取时必须主动丢弃。旧的 thinking_mode + reasoning_effort
    # 合并成一个 thinking_level。
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "single-deepseek-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    app_settings = AppSettings.load()
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    storage.upsert_settings_payload(
        "global",
        json.dumps(
            {
                "model": {
                    "parameter_preset": "creative",
                    "temperature": "0.4",
                    "top_p": "0.8",
                    "max_tokens": "4096",
                    "thinking_mode": "on",
                    "reasoning_effort": "max",
                }
            }
        ),
    )

    service = SettingsService(storage, app_settings)
    service.initialize()
    model = service.get_model()

    assert model.thinking_level == "max"
    for retired in ("parameter_preset", "temperature", "top_p", "max_tokens"):
        assert not hasattr(model, retired)


def test_invalid_settings_payload_resets_to_single_deepseek_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "single-deepseek-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    app_settings = AppSettings.load()
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    storage.upsert_settings_payload("global", json.dumps({"obsolete_settings": True}))

    service = SettingsService(storage, app_settings)
    service.initialize()

    persisted = json.loads(storage.get_settings_payload("global") or "{}")
    # 落库载荷里**没有**模板段：角色提示词由代码拥有（`SettingsService._code_templates`），
    # 存一份副本只会与代码漂——而它曾经正是"改代码默认值不生效"的原因。
    assert set(persisted) == {
        "model",
        "system",
        "workflow_defaults",
        "trading_profile",
        "chat_model",
    }
    assert persisted["model"]["provider_id"] == "deepseek"
    # 默认给 flash：当前在售模型里它更便宜，用户手上目前也只有它。
    assert persisted["model"]["model"] == "deepseek-flash"


def test_an_unparseable_stored_payload_survives_startup_instead_of_being_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # `initialize` 原先无条件 `_persist`：库里那行只要读不出形状，**每次启动**都会被
    # 默认值整行顶掉，而那一行是加密密钥的唯一副本。现在要求它原样留着。
    app_settings = _single_deepseek_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    corrupt = '{"model": {"temperature": '
    storage.upsert_settings_payload("global", corrupt)

    service = SettingsService(storage, app_settings)
    service.initialize()

    assert storage.get_settings_payload("global") == corrupt
    assert service.get_model().thinking_level == "high"  # 内存里按默认值跑，界面照常可用


def test_a_stored_api_key_that_will_not_decrypt_is_not_replaced_with_no_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_settings = _single_deepseek_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    # 三段都是合法 AES-GCM base64（12B nonce + 16B tag + 密文），但认证标签验不过——解不开。
    unreadable_key = {
        "model": {"api_key": "AAAAAAAAAAAAAAAA:AAAAAAAAAAAAAAAAAAAAAA==:AAAAAAAAAAAA"}
    }
    stored = json.dumps(unreadable_key)
    storage.upsert_settings_payload("global", stored)

    service = SettingsService(storage, app_settings)
    service.initialize()

    assert storage.get_settings_payload("global") == stored
    assert service.get_model().api_key is None


def test_a_model_section_that_fails_validation_does_not_normalize_the_stored_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app_settings = _single_deepseek_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    stored = json.dumps({"model": {"api_key": "sk-keep-me", "thinking_level": "invalid"}})
    storage.upsert_settings_payload("global", stored)

    service = SettingsService(storage, app_settings)
    service.initialize()

    # 非法思考等级让整段 model 校验失败并回落默认值——回写会连那串 `sk-keep-me` 一起丢掉。
    assert storage.get_settings_payload("global") == stored
    assert service.get_model().thinking_level == "high"


def _single_deepseek_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> AppSettings:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "single-deepseek-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    return AppSettings.load()


def test_settings_map_retired_model_names_onto_the_current_catalogue() -> None:
    # 官方把 `deepseek-v4-flash` 下线了（由 `deepseek-flash` 承接），旧设置里存着它时不该被判成
    # "不在清单中"再回落到另一个模型——那等于悄悄换掉用户选的东西。
    assert normalize_model_id("deepseek-v4-flash") == "deepseek-flash"
    assert normalize_model_id("deepseek-v4-flash-vision-exp") == "deepseek-flash"
    assert normalize_model_id("deepseek-v4-pro") == "deepseek-v4-pro"
    assert normalize_available_models(["deepseek-v4-flash", "deepseek-v4-pro"]) == [
        "deepseek-flash",
        "deepseek-v4-pro",
    ]


def test_available_models_stay_filtered_by_the_hardcoded_list() -> None:
    # 清单保持硬编码（用户决定）：目录里不该冒出清单外的 id；全被过滤掉时回落整份清单。
    assert normalize_available_models(["deepseek-flash", "some-future-model"]) == ["deepseek-flash"]
    assert normalize_available_models(["some-future-model"]) == [
        "deepseek-flash",
        "deepseek-v4-pro",
    ]


def test_thinking_level_accepts_only_the_four_supported_levels() -> None:
    for level in ("off", "low", "high", "max"):
        assert DeepSeekModelSettings(thinking_level=level).thinking_level == level
    with pytest.raises(ValidationError):
        DeepSeekModelSettings.model_validate({"thinking_level": "medium"})


@pytest.mark.parametrize("value", ["not base64!", "aGVsbG8="])
def test_encryption_key_configuration_requires_a_32_byte_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", value)
    storage = SQLiteStorage(tmp_path / "prophex.db")
    storage.initialize()

    with pytest.raises(RuntimeError, match="32-byte key"):
        resolve_encryption_key(tmp_path, storage, "global", None)

    storage.close()


def test_model_settings_reject_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        DeepSeekModelSettings.model_validate({"unexpected_field": "unsupported"})


def test_deepseek_requests_always_include_json_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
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

    # 私有契约回归护栏（无公开等价入口）：出站完成的 payload 形状只在拦截 `_request_json` 时可观测。
    monkeypatch.setattr(registry, "_request_json", fake_request_json)
    try:
        registry.invoke(
            DeepSeekModelSettings(api_key=SecretStr("test-key")),
            prompt="return an object",
            language="en-US",
            timeout_seconds=None,
        )
    finally:
        registry.shutdown()
    payload = cast(dict[str, Any], captured["payload"])
    assert payload["response_format"] == {"type": "json_object"}
    # 文档把推理强度放在 `thinking.reasoning_effort` 里；顶层那个形状没有文档背书。
    assert payload["thinking"] == {"type": "enabled", "reasoning_effort": "high"}
    assert "reasoning_effort" not in payload
    # 温度/Top P 不再发送；最大输出固定为 DSH 的 256000。
    assert "temperature" not in payload
    assert "top_p" not in payload
    assert payload["max_tokens"] == 256_000

    # 关掉思考时不再携带推理强度（文档：`thinking: {"type": "disabled"}`）。
    captured.clear()
    monkeypatch.setattr(registry, "_request_json", fake_request_json)
    try:
        registry.invoke(
            DeepSeekModelSettings(api_key=SecretStr("test-key"), thinking_level="off"),
            prompt="return an object",
            language="en-US",
            timeout_seconds=None,
        )
    finally:
        registry.shutdown()
    assert cast(dict[str, Any], captured["payload"])["thinking"] == {"type": "disabled"}


def test_analysis_request_sends_the_selected_pro_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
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
            DeepSeekModelSettings(
                model="deepseek-v4-pro",
                api_key=SecretStr("test-key"),
            ),
            prompt="return an object",
            language="en-US",
            timeout_seconds=None,
        )
    finally:
        registry.shutdown()

    payload = cast(dict[str, Any], captured["payload"])
    assert payload["model"] == "deepseek-v4-pro"
    assert payload["response_format"] == {"type": "json_object"}


def test_connection_stays_connected_when_model_catalogue_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "single-deepseek-test-token")
    registry = DeepSeekProviderClient(AppSettings.load())
    monkeypatch.setattr(registry, "invoke", lambda *_args, **_kwargs: '{"ok": true}')

    def unavailable_catalogue(*_args: object, **_kwargs: object) -> dict[str, Any]:
        raise ProviderRegistryError("http_404")

    monkeypatch.setattr(registry, "list_models", unavailable_catalogue)
    try:
        result = registry.test_connection(DeepSeekModelSettings(api_key=SecretStr("test-key")))
    finally:
        registry.shutdown()

    assert result.runtime_status == "connected"
    assert result.available_models


def test_provider_errors_never_include_upstream_response_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    registry = DeepSeekProviderClient(
        AppSettings.load(),
        client_factory=lambda: httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    401,
                    text='{"error":"credential=test-secret; prompt=private-analysis"}',
                    request=request,
                )
            )
        ),
    )
    try:
        with pytest.raises(ProviderRegistryError, match="^http_401$") as exc_info:
            registry.list_models(DeepSeekModelSettings(api_key=SecretStr("test-key")))
    finally:
        registry.shutdown()

    assert "test-secret" not in str(exc_info.value)
    assert "private-analysis" not in str(exc_info.value)


def test_provider_rejects_a_successful_non_json_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    registry = DeepSeekProviderClient(
        AppSettings.load(),
        client_factory=lambda: httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, text="not-json", request=request)
            )
        ),
    )
    try:
        with pytest.raises(ProviderRegistryError, match="^invalid_response_json$"):
            registry.list_models(DeepSeekModelSettings(api_key=SecretStr("test-key")))
    finally:
        registry.shutdown()


def test_a_proxy_failure_is_a_stable_code_without_proxy_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ProxyError("proxy=http://user:secret@127.0.0.1:7890 refused")

    registry = DeepSeekProviderClient(
        AppSettings.load(),
        client_factory=lambda: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    try:
        with pytest.raises(ProviderRegistryError) as excinfo:
            registry.list_models(DeepSeekModelSettings(api_key=SecretStr("test-key")))
    finally:
        registry.shutdown()

    assert excinfo.value.code == "proxy_error"
    assert "secret" not in str(excinfo.value)


def test_persona_runner_tolerates_markdown_and_rejects_non_object_json() -> None:
    # 私有契约回归护栏（无公开等价入口）：reader 侧对 provider 原样输出的校验只有直接调可钉。
    prompt = SimpleNamespace(persona="Technical")
    normalized = PersonaRunnerService._normalize_provider_output(
        cast(PromptBuildResult, prompt), "```json\n{}\n```"
    )
    assert normalized["persona"] == "Technical"
    with pytest.raises(ValueError, match="invalid_json_shape"):
        PersonaRunnerService._normalize_provider_output(cast(PromptBuildResult, prompt), "[]")


def test_final_report_payload_keeps_position_context() -> None:
    def model_dump(mode: str) -> dict[str, str]:
        return {"mode": mode}

    prompt = SimpleNamespace(
        persona="FinalReporter",
        final_report_summary=SimpleNamespace(model_dump=model_dump),
        final_report_digest=SimpleNamespace(model_dump=model_dump),
        final_report_structured_levels=SimpleNamespace(model_dump=model_dump),
        final_position_result=SimpleNamespace(model_dump=model_dump),
    )

    # 私有契约回归护栏（无公开等价入口）：成品信封的字段落点只有直接调可钉。
    final_report = PromptBuilderService._final_report_payload(cast(PromptBuildResult, prompt))

    assert final_report is not None
    assert final_report["position_result"] == {"mode": "json"}


def test_an_empty_final_report_payload_renders_no_section() -> None:
    """四个槽位全空时不渲染这一段。

    它渲染成四键全 null 的"报告草稿"块——评估器逐字读到一屏 null，于是每轮都报
    "summary、digest… 四项均为 null"。空就是空，不要给出一段什么都没有的输入。
    """
    prompt = SimpleNamespace(
        persona="Evaluator",
        final_report_summary=None,
        final_report_digest=None,
        final_report_structured_levels=None,
        final_position_result=None,
    )

    assert PromptBuilderService._final_report_payload(cast(PromptBuildResult, prompt)) is None


_MIXED_ZH_PROTOCOL_TOKENS = (
    "DETERMINISTIC TECHNICAL ASSESSMENT",
    "STRUCTURED LEVELS",
    "SENTIMENT APPENDIX",
    "TECHNICAL APPENDIX",
    "PRIOR SUMMARIES",
    "data_gaps",
    "structured_levels",
)


def _looks_mixed_zh_prompt_template(template: PromptTemplateSettings) -> bool:
    text = " ".join(
        str(value or "")
        for value in (
            template.title,
            template.description,
            template.boundary_copy,
            template.default_template,
        )
    )
    return any(token in text for token in _MIXED_ZH_PROTOCOL_TOKENS)


def test_recompiled_chinese_templates_are_pure_chinese_and_cover_background_boundaries() -> None:
    # 直接读代码默认表（`build_prompt_templates_from_specs` 的入口），不走设置服务：
    # 这一条钉的是**文本本身**，与"模板从哪来"无关。
    templates = build_prompt_templates_from_specs(PROMPT_TEMPLATE_SPECS_ZH)
    by_id = {item.template_id: item.default_template for item in templates}

    assert len(templates) == 8
    assert all(not _looks_mixed_zh_prompt_template(item) for item in templates)
    # 语言规则句必须每一档都有：它只住在其中 4 档，而实机上最难读的三位
    # （空头／裁决／综合）恰好没有——"正文里堆内部字段名"是从这个缺口漏进去的。
    # 后半句（evidence 照旧引用来源字段）是同一次实机回归的补丁：只说"别堆字段名"会让模型
    # 把 evidence 也改写成纯中文值列表，而 `pop_normalizer.evidence_references_known_source`
    # 要求每条 evidence 里有字段路径或数据块名——缺了它整段分析被判降级（实机 6/10 阶段降级）。
    assert all("面向用户的文字使用自然中文，不堆砌内部字段名" in text for text in by_id.values())
    assert all(
        "evidence 照旧引用来源字段。" in text
        for tid, text in by_id.items()
        if tid not in {"finalreporter", "evaluator"}
    )
    assert "不能据此定义技术趋势、关键价位或入场触发" in by_id["technical"]
    assert "不是任何K线周期的趋势" in by_id["sentiment"]
    assert "不能单独支持重仓、新价位或交易触发" in by_id["trading_style"]
    assert "误用为技术周期趋势、关键价位或入场触发" in by_id["evaluator"]


def test_chat_prompt_templates_cover_web_on_and_off() -> None:
    specs = chat_prompt_template_specs("zh-CN")
    by_id = {item["template_id"]: item["default_template"] for item in specs}
    assert set(by_id) == {"chat_assistant", "chat_assistant_web"}
    assert {item["template_id"]: item["title"] for item in specs} == {
        "chat_assistant": "会话助手（未联网）",
        "chat_assistant_web": "会话助手（联网）",
    }
    assert "本会话没有开启联网" in by_id["chat_assistant"]
    assert "本会话开启了联网" in by_id["chat_assistant_web"]
    assert all(item["group"] == "chat_assistant" for item in specs)


def test_role_templates_come_from_code_and_stored_copies_are_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """角色提示词只由代码拥有：库里那一份**不再是来源**，也不再被回写。

    此前读路径优先取库里的 `template`，于是"库里那份"与"代码那份"可以长期不一致，且改
    代码默认值不会生效（读的是库里那条旧文本）；一套"未改动就升级"的机制专门用来追这个漂。
    模板不可编辑之后这两件事都没有理由，所以这里钉的是它们的反面：

    1. 库里存着旧模板（无论"未改动"还是"自定义"），读出来一律是**代码默认值**；
    2. 落库载荷里没有模板段；
    3. 带改动的模板进 `update` 会被拒，而不是静默忽略。
    """
    app_settings = _single_deepseek_settings(monkeypatch, tmp_path)
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()
    seed = SettingsService(storage, app_settings)
    legacy_payload = seed.get_internal().model_dump(mode="json")
    legacy_payload["prompt_templates"] = [
        {
            "template_id": "technical",
            "group": "core_analysis",
            "title": "技术结构分析",
            "description": "旧描述",
            "boundary_copy": "旧描述",
            "default_template": "我的自定义技术模板，保留 data_gaps 作为内部提示。",
        }
    ]
    legacy_payload["prompt_template_localizations"] = {
        "zh-CN": legacy_payload["prompt_templates"],
        "en-US": [],
    }
    legacy_payload["prompt_template_language"] = "zh-CN"
    storage.upsert_settings_payload("global", json.dumps(legacy_payload, ensure_ascii=False))

    service = SettingsService(storage, app_settings)
    service.initialize()

    technical = service.prompt_role("technical")
    assert technical is not None
    assert "我的自定义技术模板" not in technical.default_template
    assert "技术趋势、关键价位或入场触发" in technical.default_template
    persisted = json.loads(storage.get_settings_payload("global") or "{}")
    assert "prompt_templates" not in persisted
    assert "prompt_template_localizations" not in persisted

    # 与代码默认值一致的模板（旧客户端把读到的东西照抄回来）照常接受。
    echoing = SettingsUpdateRequest(
        model=service.get_model(),
        prompt_templates=service.get().prompt_templates,
    )
    service.update(echoing)

    # 真的改了就不接受整次保存——静默忽略会让界面说"已保存"而改动一个字没生效。
    edited = service.get().prompt_templates
    edited[0] = edited[0].model_copy(update={"default_template": "改过的技术模板"})
    with pytest.raises(PromptTemplatesNotEditableError) as excinfo:
        service.update(SettingsUpdateRequest(model=service.get_model(), prompt_templates=edited))
    assert excinfo.value.changed == [edited[0].template_id]


def test_persona_output_contract_lists_derivatives_context() -> None:
    # 私有契约回归护栏（无公开等价入口）：各 persona 的默认数据源清单只有直接读可钉。
    for persona in (
        "Technical",
        "Sentiment",
        "Long",
        "Short",
        "Judge",
        "FinalReporter",
        "Evaluator",
    ):
        assert "derivatives_context" in PromptBuilderService._default_data_sources_for_persona(
            persona
        )


def test_the_final_reporter_contract_asks_for_a_written_report() -> None:
    """终稿报告写成四章因果备忘录而非碎片提纲。"""
    contract = PromptBuilderService._build_output_contract("FinalReporter", "zh-CN")

    assert "2–4 条因果完整的买方论断" in contract
    assert "700–1300 字" in contract
    # 护栏（那天的回归换来的）：正文里的数字必须能在字段里找到。
    assert "每个数字都必须能在给定字段里找到" in contract
    # 可追溯那条只管"数从哪来"，写法是另一件事——正文一直在照抄字段的全精度
    # （82150.0000 这种），所以写法口径必须与它成对出现，改一边就失效。
    assert "价格与比率最多两位小数" in contract
    assert "价格与比率最多两位小数" in ZH_PERSONA_DESCRIPTIONS["Evaluator"]


def test_the_builtin_chinese_output_contract_forbids_machine_words_in_user_facing_text() -> None:
    # 系统层那句"说人话"：只可编辑模板里补句是不够的——内置层一句不拦，
    # 模型抄字段路径就是合法输出。这里同时钉住那条证据规则还在、而且写成了**操作口径**
    # ——"只写指标名与数值不算引用"这一句是实机回归换来的：校验器按字段路径认引用
    # （`pop_normalizer.evidence_references_known_source`），规则含糊它就照含糊写。
    contract = PromptBuilderService._build_output_contract("Technical", "zh-CN")

    assert "面向用户的文字一律使用自然、专业的中文" in contract
    assert "每个 evidence 必须引用系统输入字段" in contract
    assert "只写指标名与数值不算引用" in contract
    assert "不许把 evidence 改写成纯中文的值列表" in contract


def test_normalize_base_url_rejects_ssrf() -> None:
    assert normalize_base_url(None) == "https://api.deepseek.com"
    assert normalize_base_url("") == "https://api.deepseek.com"
    assert normalize_base_url("https://api.deepseek.com") == "https://api.deepseek.com"
    assert normalize_base_url("https://custom.example.com/v1") == "https://custom.example.com/v1"
    assert normalize_base_url("http://127.0.0.1:8080") == "http://127.0.0.1:8080"
    assert normalize_base_url("http://localhost:3000") == "http://localhost:3000"

    with pytest.raises(ValueError, match="base_url_must_use_http_or_https"):
        normalize_base_url("ftp://api.deepseek.com")
    with pytest.raises(ValueError, match="base_url_must_use_http_or_https"):
        normalize_base_url("file:///etc/passwd")
    with pytest.raises(ValueError, match="base_url_must_use_https_in_non_loopback"):
        normalize_base_url("http://api.deepseek.com")
    with pytest.raises(ValueError, match="base_url_must_use_https_in_non_loopback"):
        normalize_base_url("http://192.168.1.1/v1")


# --- 可选面（capabilities） --------------------------------------------------


def test_runtime_capabilities_are_derived_and_are_not_persisted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`capabilities` 必须同时满足两件事：读的时候现算，且**不落库**。

    它是本进程的读取结果，不是用户设置。写进库等于把"这一次启动的状态"存成配置：
    下次读到的是旧结论，而界面正是据它决定要不要说"这一页是默认值"。
    """
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "single-deepseek-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    app_settings = AppSettings.load()
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()

    service = SettingsService(storage, app_settings)
    service.initialize()

    capabilities = service.get().capabilities
    assert capabilities.chat_vision_models == ["deepseek-flash"]
    assert "indicator_check" not in capabilities.model_dump()
    persisted = json.loads(storage.get_settings_payload("global") or "{}")
    assert "capabilities" not in persisted


def test_indicator_check_setting_is_retired_and_old_payload_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """旧库里的 `system.indicator_check_enabled=false` 只是一段历史值，不是仍生效的设置。

    它必须被当作**已退役键**静默丢掉：既不能让整段 system 回落默认值，也不能让下一次
    全量 PUT 因为多了一个键而 422。
    """
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "single-deepseek-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    app_settings = AppSettings.load()
    storage = SQLiteStorage(app_settings.paths.database_file)
    storage.initialize()

    service = SettingsService(storage, app_settings)
    service.initialize()
    legacy = service.get().model_dump(mode="json")
    legacy["system"]["indicator_check_enabled"] = False
    legacy["system"]["gateway_sync_interval_seconds"] = 45
    storage.upsert_settings_payload("global", json.dumps(legacy))

    restarted = SettingsService(storage, app_settings)
    restarted.initialize()

    system = restarted.get().system
    assert system.gateway_sync_interval_seconds == 45, "退役键不该连累同一段的其它字段"
    assert "indicator_check_enabled" not in system.model_dump()
    assert restarted.get().capabilities.settings_payload_unrecoverable is False

    # 旧客户端仍会把这个键带回来：校验器必须丢掉它，整次保存照常成功。
    request = restarted.get().model_dump(mode="json")
    request["system"]["indicator_check_enabled"] = False
    parsed = SettingsUpdateRequest.model_validate(request)
    assert "indicator_check_enabled" not in parsed.system.model_dump()


def test_the_indicator_check_endpoint_is_always_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """指标检查没有开关：设置响应不再报能力旗标，端点直接走到自己的结论。

    空库的那条是 503 + `debug_data_unavailable`（错误信封摊平在顶层，见 `app.py`），
    不是 404，也不是"未启用"。
    """
    monkeypatch.setenv("PROPHEX_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("PROPHEX_LOCAL_TOKEN", "single-deepseek-test-token")
    monkeypatch.setenv("PROPHEX_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    headers = {"X-Prophex-Token": "single-deepseek-test-token"}

    with TestClient(create_app(), base_url="http://127.0.0.1:18432") as client:
        settings = client.get("/api/v1/settings", headers=headers)
        assert settings.status_code == 200
        capabilities = settings.json()["data"]["capabilities"]
        assert "indicator_check" not in capabilities
        # 第三态的**线名**也钉在这里：前端按这个键读，改名不会红任何类型的测试，只会让提示消失。
        assert capabilities["settings_payload_unrecoverable"] is False

        probe = client.get("/api/v1/debug/indicators/BTCUSDT", headers=headers)
        assert probe.status_code == 503
        assert probe.json()["error"] == "debug_data_unavailable"

        # 旧客户端把退役键带回来：整次保存仍成功，键被丢掉。
        payload = settings.json()["data"]
        payload["system"]["indicator_check_enabled"] = False
        saved = client.put("/api/v1/settings", headers=headers, json=payload)
        assert saved.status_code == 200
        assert "indicator_check_enabled" not in saved.json()["data"]["system"]

        assert any(
            path == "/api/v1/debug/indicators/{symbol}"
            for _route, path in iter_effective_routes(cast(Any, client.app))
        )
