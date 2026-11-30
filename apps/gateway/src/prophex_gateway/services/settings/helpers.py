from __future__ import annotations

import hashlib
from typing import Any

from pydantic import SecretStr

from prophex_gateway.models.settings import (
    DeepSeekModelSettings,
    PromptTemplateSettings,
    SettingsData,
)
from prophex_gateway.services.infra.provider_catalog import normalize_base_url


def build_prompt_templates_from_specs(specs: list[dict[str, Any]]) -> list[PromptTemplateSettings]:
    return [
        PromptTemplateSettings(
            template_id=spec["template_id"],
            group=spec["group"],
            title=spec["title"],
            description=spec["description"],
            boundary_copy=spec.get("boundary_copy", spec["description"]),
            default_template=spec["default_template"],
        )
        for spec in specs
    ]


def has_fresh_api_key(api_key: SecretStr | None) -> bool:
    if api_key is None:
        return False
    candidate = api_key.get_secret_value().strip()
    return bool(candidate) and not looks_like_masked_key(candidate)


def resolve_api_key(
    api_key: SecretStr | None,
    existing: DeepSeekModelSettings | None,
    *,
    incoming_base_url: str | None = None,
) -> SecretStr | None:
    if api_key is not None:
        candidate = api_key.get_secret_value().strip()
        if candidate and not looks_like_masked_key(candidate):
            return SecretStr(candidate)
    if existing is None:
        return None
    if incoming_base_url is not None and normalize_base_url(
        incoming_base_url
    ) != normalize_base_url(existing.base_url):
        return None
    return existing.api_key


def looks_like_masked_key(value: str | None) -> bool:
    candidate = value.strip() if isinstance(value, str) else ""
    return bool(candidate) and set(candidate) == {"*"}


def model_invocation_signature(
    model: DeepSeekModelSettings,
) -> tuple[str, str, str, str, str]:
    """决定"设置变更是否需要把模型状态重置为待验证"的指纹。

    必须包含凭据本身与端点：否则换一把（可能错误的）密钥或改 base_url 后，
    旧的 runtime_status="connected" 会被保留，用户看到的是上一次密钥的结论。
    密钥只以摘要参与，避免把明文秘密带进比较值（可能被日志/快照记录）。
    温度/TopP/最大输出不再是用户设置；思考等级改变回答，必须进指纹。
    """
    key = model.api_key.get_secret_value() if model.api_key else ""
    key_digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16] if key else ""
    return (
        model.model,
        model.thinking_level,
        model.base_url,
        key_digest,
        model.output_format,
    )


def sanitize_settings(settings: SettingsData) -> SettingsData:
    model = settings.model.model_copy(
        update={"api_key": None, "api_key_present": bool(settings.model.api_key)}
    )
    return SettingsData(
        model=model,
        prompt_templates=[template.model_copy(deep=True) for template in settings.prompt_templates],
        system=settings.system.model_copy(deep=True),
        workflow_defaults=settings.workflow_defaults.model_copy(deep=True),
        # 响应面只删密钥，不删用户档案：设置页是 GET → 编辑 → PUT 的整份往返，
        # 这里漏掉一格就等于让下一次保存把库里的档案重置成默认值。
        trading_profile=settings.trading_profile.model_copy(deep=True),
        chat_model=settings.chat_model.model_copy(deep=True),
    )
