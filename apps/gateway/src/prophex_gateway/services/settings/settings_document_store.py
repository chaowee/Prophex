"""设置文档的负载装载、分段校验、规范化与加密落盘。"""

from __future__ import annotations

import json
from typing import Any, TypeVar

from pydantic import BaseModel, SecretStr, ValidationError

from prophex_gateway.config import AppSettings
from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.model_ids import normalize_model_id
from prophex_gateway.models.settings import (
    ChatModelSettings,
    DeepSeekModelSettings,
    RuntimeCapabilities,
    SettingsData,
    SystemSettings,
    TradingProfileSettings,
    WorkflowDefaults,
)
from prophex_gateway.services.infra.encryption import (
    decrypt_api_key,
    encrypt_api_key,
    is_encrypted_format,
    load_encryption_key,
)
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import SettingsStorage
from prophex_gateway.services.infra.provider_catalog import (
    DEEPSEEK_PROVIDER_ID,
    DEEPSEEK_VISION_MODELS,
    fallback_models,
    normalize_available_models,
    normalize_base_url,
)
from prophex_gateway.services.settings.prompt_catalog import PromptTemplateCatalog
from prophex_gateway.services.settings.settings_payload import looks_like_masked_key

SETTINGS_KEY = "global"

#: `_coerce_section` 的段类型：SystemSettings / WorkflowDefaults / TradingProfileSettings
#: 三个 Pydantic 模型。
_SectionT = TypeVar("_SectionT", bound=BaseModel)

_LEGACY_MODEL_FIELDS = frozenset(
    {"temperature", "top_p", "max_tokens", "thinking_mode", "reasoning_effort"}
)

#: `model` 是整份设置的主段。缺了它但还带着这些段，说明库里那份不是"旧版空壳"，
#: 而是一份读不出形状的用户配置：启动时不能拿默认值把它覆盖掉。
_KNOWN_SETTINGS_SECTIONS = frozenset(
    {
        "prompt_templates",
        "system",
        "workflow_defaults",
        "trading_profile",
        "chat_model",
    }
)


def _legacy_thinking_level(raw: dict[str, Any], default: str) -> str:
    """旧 `thinking_mode` + `reasoning_effort` → 一个思考等级。

    新字段已经存在就原样保留（非法值交给 Pydantic 校验，触发分段回落）；
    旧值里 `thinking_mode=off` 或开启思考但选 `none` 都映射成 `off`。
    """
    if "thinking_level" in raw and raw.get("thinking_level") is not None:
        return str(raw["thinking_level"])
    if raw.get("thinking_mode") == "off":
        return "off"
    effort = raw.get("reasoning_effort")
    if raw.get("thinking_mode") == "on" and effort in {"low", "high", "max"}:
        return str(effort)
    if raw.get("thinking_mode") == "on" and effort == "none":
        return "off"
    return default


class SettingsDocumentStore:
    """持有当前设置文档与"库里那行带不回来"旗标，并负责其读写与加解密。"""

    def __init__(
        self,
        app_settings: AppSettings,
        storage: SettingsStorage,
        prompt_templates: PromptTemplateCatalog,
        log_service: LogService | None = None,
    ) -> None:
        self._app_settings = app_settings
        self._storage = storage
        self._prompt_templates = prompt_templates
        self._log_service = log_service
        self._stored_payload_unrecoverable = False
        self.settings = self.default_settings()

    @property
    def stored_payload_unrecoverable(self) -> bool:
        return self._stored_payload_unrecoverable

    def capabilities(self) -> RuntimeCapabilities:
        """本进程的**运行时事实**：第三态由本次启动的读取结果决定。

        它是**派生值**：既不从库里读（库里那份是别的进程写的），也不落库（见 `persist`）——
        落库等于把"这一次启动的挂载状态"写成用户的配置，下次以别的 env 启动时，库里的旧值会
        被读成"现状"。界面只拿它决定要不要摆入口、要不要说"这是默认值"。
        """
        return RuntimeCapabilities(
            chat_vision_models=list(DEEPSEEK_VISION_MODELS),
            settings_payload_unrecoverable=self._stored_payload_unrecoverable,
        )

    def default_settings(
        self, language: str | None = None, *, include_env_api_key: bool = True
    ) -> SettingsData:
        active_language = normalize_output_language(language)
        seed_api_key = self._app_settings.default_deepseek_api_key if include_env_api_key else None
        model = DeepSeekModelSettings(
            api_key=SecretStr(seed_api_key) if seed_api_key else None,
            api_key_present=bool(seed_api_key),
            runtime_status="pending",
            available_models=fallback_models(),
        )
        system = SystemSettings(
            language=active_language,
            gateway_sync_interval_seconds=30,
        )
        return SettingsData(
            model=model,
            prompt_templates=self._prompt_templates.code_templates(active_language),
            system=system,
            workflow_defaults=WorkflowDefaults(),
            chat_model=ChatModelSettings(),
            capabilities=self.capabilities(),
        )

    def load(self, payload_json: str | None) -> SettingsData:
        self._stored_payload_unrecoverable = False
        if not payload_json:
            return self.default_settings()
        return self._load_settings_payload(payload_json)

    def _load_settings_payload(self, payload_json: str) -> SettingsData:
        try:
            raw = json.loads(payload_json)
        except (TypeError, json.JSONDecodeError):
            self._stored_payload_unrecoverable = True
            return self.default_settings()
        if not isinstance(raw, dict):
            self._stored_payload_unrecoverable = True
            return self.default_settings()
        if "model" not in raw:
            if any(section in raw for section in _KNOWN_SETTINGS_SECTIONS):
                self._stored_payload_unrecoverable = True
            return self.default_settings()
        return self._coerce_single_settings(raw)

    def _coerce_section(
        self,
        model: type[_SectionT],
        raw: dict[str, Any],
        key: str,
        default: _SectionT,
        label: str,
    ) -> _SectionT:
        """读一段设置：**缺**就用默认值，**在但读不出来**就回落默认值并置"带不回来"旗标。

        两件事必须分开：旧载荷里根本没有这一段是正常的，那只是"用默认值"；而一段躺在库里
        却过不了校验，说明库里有本次读不出来的内容——那时
        `initialize` **不能回写**（回写等于用默认值覆盖掉用户真实的配置），所以旗标要置上，
        由设置页如实说"这一页显示的是默认值"。三个段各判各的，一段坏掉不再牵连另外两段。
        """
        section = raw.get(key)
        if not isinstance(section, dict):
            return default
        try:
            return model.model_validate({**default.model_dump(), **section})
        except ValidationError as exc:
            self._stored_payload_unrecoverable = True
            if self._log_service is not None:
                self._log_service.warning(
                    "gateway.settings",
                    f"设置里的 {label} 段无法校验，本次按默认值运行且不回写那一行"
                    f"（原始字节留在库里）；原因：{exc}",
                )
            return default

    def _coerce_single_settings(self, raw: dict[str, Any]) -> SettingsData:
        raw_system = raw.get("system")
        defaults = self.default_settings(
            raw_system.get("language") if isinstance(raw_system, dict) else None
        )
        raw_model = raw.get("model")
        model_raw: dict[str, Any] = dict(raw_model) if isinstance(raw_model, dict) else {}
        model_raw = {**model_raw, "provider_id": DEEPSEEK_PROVIDER_ID, "output_format": "json"}
        # 兼容旧 payload：`parameter_preset` 没有 UI 也从未进入请求体，但库里的旧数据仍可能带这个键。
        # 模型是 extra="forbid" —— 不在这里丢掉它，`model_validate` 会抛错、被下面的 except 吞掉，
        # **整个 model 段回落默认值**（连密钥一起悄悄丢掉）。所以读取时主动丢弃这个键。
        model_raw.pop("parameter_preset", None)
        legacy_model_fields = dict(model_raw)
        for field in _LEGACY_MODEL_FIELDS:
            model_raw.pop(field, None)
        model_raw["thinking_level"] = _legacy_thinking_level(
            legacy_model_fields, defaults.model.thinking_level
        )
        key = model_raw.get("api_key")
        if isinstance(key, str) and key:
            decrypted = decrypt_api_key(self.current_encryption_key(), key, self._log_service)
            model_raw["api_key"] = decrypted or None
            if not decrypted:
                # 库里确实有一串密钥，而这一次解不开（`decrypt_api_key` 以空串报失败）。
                # 回写会把那串密文换成"没有密钥"，于是它连"以后换对钥再试"的机会都没有了。
                self._stored_payload_unrecoverable = True
        try:
            model = self.normalize_model(
                DeepSeekModelSettings.model_validate({**defaults.model.model_dump(), **model_raw})
            )
        except ValidationError:
            model = defaults.model
            # 同上：整段回落 = 库里那段读得出的内容被默认值顶掉，其中包括密钥。
            self._stored_payload_unrecoverable = True
            if self._log_service is not None:
                self._log_service.warning(
                    "gateway.settings",
                    "整段 model 配置无法校验，已回落默认值（含密钥一并丢弃）；"
                    f"载入键实际持有 field: {sorted(model_raw) or '无'}",
                )
        active_language = normalize_output_language(
            raw_system.get("language") if isinstance(raw_system, dict) else None
        )
        # **一段一判**（各回各的默认值）：三段共用一个 try/except 的话，一段坏掉就把另外两段
        # 也一起换成默认值；而且这条分支不置 `_stored_payload_unrecoverable`，于是 `initialize`
        # 会照旧 `persist` 把那份"默认值"写回库——用户库里本来完全有效的 system /
        # workflow_defaults 就此消失，只在日志里留一句 warning。
        # 交易偏好这一段比另外两段严得多（类型、范围、枚举、多键都不容忍），
        # 共用分支会把它的严格性放大到全部。
        # 置旗标的后果正是这个机制该有的样子：本次启动不回写，设置页显示"这一页是默认值"。
        system = self._coerce_section(SystemSettings, raw, "system", defaults.system, "system")
        workflow = self._coerce_section(
            WorkflowDefaults,
            raw,
            "workflow_defaults",
            defaults.workflow_defaults,
            "workflow_defaults",
        )
        # 交易偏好是后加的：旧库里没有这一段，缺了就是默认值（那一栏本就写的是"默认假设"，
        # 不是"探测到的偏好"）——所以这一段**缺**不算带不回来，只有**躺在库里但读不出来**才算。
        trading_profile = self._coerce_section(
            TradingProfileSettings,
            raw,
            "trading_profile",
            defaults.trading_profile,
            "trading_profile",
        )
        # Chat 模型段：旧库缺这一段或字段为 NULL 是正常的，
        # 缺/空字段填 Chat 默认；显式值保留；读不出来才置"带不回来"旗标。
        chat_model = self._materialize_chat_model(raw.get("chat_model"), defaults.chat_model)
        return SettingsData(
            model=model,
            prompt_templates=self._prompt_templates.code_templates(active_language),
            system=system.model_copy(update={"language": active_language}),
            workflow_defaults=workflow,
            trading_profile=trading_profile,
            chat_model=chat_model,
            capabilities=self.capabilities(),
        )

    def _materialize_chat_model(
        self, raw: object, defaults: ChatModelSettings
    ) -> ChatModelSettings:
        """把旧 Chat 段的空/NULL 字段补成具体 Chat 默认；不继承分析模型。"""
        if not isinstance(raw, dict):
            return defaults.model_copy(deep=True)
        merged = defaults.model_dump()
        merged["thinking_level"] = _legacy_thinking_level(raw, defaults.thinking_level)
        for field in merged:
            value = raw.get(field)
            if value is not None:
                merged[field] = value
        try:
            return ChatModelSettings.model_validate(merged)
        except ValidationError:
            self._stored_payload_unrecoverable = True
            if self._log_service is not None:
                self._log_service.warning(
                    "gateway.settings",
                    "chat_model 段无法校验，已回落 Chat 默认值；"
                    f"载入键实际持有 field: {sorted(raw)}",
                )
            return defaults.model_copy(deep=True)

    def normalize_model(self, model: DeepSeekModelSettings) -> DeepSeekModelSettings:
        valid_models = normalize_available_models(model.available_models)
        # 旧名先映射到当前名（官方把 `deepseek-v4-flash` 下线后由 `deepseek-flash` 承接）。
        # 用户选的模型**不在清单里也不替换**：只保留选择，由设置页警告与任务/Chat 启动前
        # 的检查说“不可用”；静默换 flash 会让界面显示与实际调用不一致。
        requested = normalize_model_id(model.model)
        selected = requested or (valid_models[0] if valid_models else model.model)
        key = model.api_key
        if key is not None and looks_like_masked_key(key.get_secret_value()):
            key = None
        return model.model_copy(
            update={
                "provider_id": DEEPSEEK_PROVIDER_ID,
                "output_format": "json",
                "model": selected,
                "available_models": valid_models,
                "base_url": normalize_base_url(model.base_url),
                "api_key": key,
                "api_key_present": bool(key),
            }
        )

    def current_encryption_key(self) -> bytes:
        """当前生效的加密钥，随用随读——key 文件是外部事实，进程内不缓存。

        运行期 key 文件被删/换掉时如实抛错，而不是拿旧钥继续加密落库。
        """
        key = load_encryption_key(self._app_settings.paths.state_dir)
        if key is None:
            raise RuntimeError(
                "encryption.key not found and PROPHEX_ENCRYPTION_KEY not set. "
                "Restore the encryption.key file or set PROPHEX_ENCRYPTION_KEY "
                "to encrypt the API key."
            )
        return key

    def persist(self, settings: SettingsData) -> None:
        payload = settings.model_copy(deep=True)
        stored_key: str | None = None
        if payload.model.api_key is not None:
            raw_key = payload.model.api_key.get_secret_value()
            if raw_key and not is_encrypted_format(raw_key):
                raw_key = encrypt_api_key(self.current_encryption_key(), raw_key)
                payload.model.api_key = SecretStr(raw_key)
            stored_key = raw_key or None
        overwrote_unrecoverable = self._stored_payload_unrecoverable
        dumped = payload.model_dump(
            mode="json",
            # 两个 `exclude` 都是刻意的：
            # `capabilities` 是**本进程的运行时事实**（本次启动读设置的结果），不是用户设置。
            # 写进库等于把"这一次启动的状态"存成配置——下次读到的是旧结论，而界面据它决定
            # 要不要说"这一页是默认值"。
            # `prompt_templates` 由**代码**拥有（见 `PromptTemplateCatalog.code_templates`）：
            # 库里再存一份副本与代码漂，改代码默认值就不生效。落库的载荷里没有模板段。
            exclude={"capabilities", "prompt_templates"},
        )
        # `api_key` 的序列化器是**响应面**的兜底：任何非 None 都写成掩码，好让漏了
        # `_public_model` / `sanitize` 的调用也不会把密钥泄进响应或日志。同一份兜底套到落库
        # 这一份 dump 上，刚加密的密文就在写盘那一刻被抹成掩码——下次启动读回来是掩码，
        # `normalize_model` 认成"没配密钥"，用户保存的密钥静默消失，而日志说的是"已保存"。
        # 持久化面要的就是那份密文，所以只在这一格把它带回；响应面的掩码一处不动。
        dumped["model"]["api_key"] = stored_key
        self._storage.upsert_settings_payload(
            SETTINGS_KEY,
            json.dumps(dumped, ensure_ascii=False, indent=2),
        )
        if overwrote_unrecoverable:
            # 写成功才算覆盖掉：此后库里那一行是本进程写进去的，"带不回来"这个事实已经结束，
            # 提示继续挂着就会反过来撒谎（它说的正是"库里那一行还是原样"）。
            self._stored_payload_unrecoverable = False
            if self._log_service is not None:
                self._log_service.warning(
                    "gateway.settings",
                    f"本次启动带不回来的 settings 行（{SETTINGS_KEY}）已被这次保存覆盖，"
                    "原始字节不再可读。",
                )
