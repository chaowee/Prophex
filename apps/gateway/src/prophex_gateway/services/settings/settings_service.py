from __future__ import annotations

import json
import threading
from datetime import datetime
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, SecretStr, ValidationError

from prophex_gateway.config import AppSettings
from prophex_gateway.error_codes import (
    BASE_URL_CHANGED_REQUIRES_API_KEY,
    PROMPT_TEMPLATES_ARE_NOT_EDITABLE,
)
from prophex_gateway.localization import OutputLanguage, normalize_output_language
from prophex_gateway.models.model_ids import normalize_model_id
from prophex_gateway.models.settings import (
    ChatModelSettings,
    DeepSeekModelSettings,
    ModelProbeRequest,
    PromptTemplateSettings,
    RuntimeCapabilities,
    SettingsData,
    SettingsUpdateRequest,
    SystemSettings,
    TradingProfileSettings,
    WorkflowDefaults,
)
from prophex_gateway.services.infra.encryption import (
    decrypt_api_key,
    encrypt_api_key,
    is_encrypted_format,
    load_encryption_key,
    resolve_encryption_key,
)
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import StorageBackend
from prophex_gateway.services.infra.provider_catalog import (
    DEEPSEEK_PROVIDER_ID,
    DEEPSEEK_VISION_MODELS,
    fallback_models,
    normalize_available_models,
    normalize_base_url,
)
from prophex_gateway.services.settings.helpers import (
    build_prompt_templates_from_specs,
    has_fresh_api_key,
    looks_like_masked_key,
    model_invocation_signature,
    resolve_api_key,
    sanitize_settings,
)
from prophex_gateway.services.settings.prompt_templates import (
    _prompt_template_specs_for_language,
    chat_prompt_template_specs,
)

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


class PromptTemplatesNotEditableError(ValueError):
    """载荷里带了与代码默认值不同的角色提示词——整次保存被拒（路由译成 422）。

    `changed` 是被认出来的那些 `template_id`，用于在错误信息里点名，而不是只说"有改动"。
    """

    def __init__(self, changed: list[str]) -> None:
        super().__init__(PROMPT_TEMPLATES_ARE_NOT_EDITABLE)
        self.changed = changed


class BaseUrlChangedRequiresKeyError(ValueError):
    """变更 `base_url` 时未提交对应的新明文密钥，拒绝沿用旧端点密钥以防凭据外泄。"""

    def __init__(self) -> None:
        super().__init__(BASE_URL_CHANGED_REQUIRES_API_KEY)


class SettingsService:
    _SETTINGS_KEY = "global"

    def __init__(
        self,
        storage: StorageBackend,
        app_settings: AppSettings,
        log_service: LogService | None = None,
    ) -> None:
        self._storage = storage
        self._app_settings = app_settings
        self._log_service = log_service
        # 启动期的钥保证：dev 首启生成、production 缺钥 fail-fast。之后加解密**每次现读**
        # （`_current_encryption_key`）——key 文件是外部事实，进程内不缓存。
        resolve_encryption_key(
            app_settings.paths.state_dir, storage, self._SETTINGS_KEY, log_service
        )
        # 库里那一行有本次**带不回来**的东西（读不出形状 / 解不开密钥 / 整段校验失败）：
        # 见 `initialize` 与 `_load_settings_payload`。必须先于 `_default_settings` 赋值——
        # 它经 `_capabilities` 读这个字段。
        self._stored_payload_unrecoverable = False
        self._settings = self._default_settings()
        self._lock = threading.RLock()

    def initialize(self) -> None:
        payload = self._storage.get_settings_payload(self._SETTINGS_KEY)
        with self._lock:
            self._stored_payload_unrecoverable = False
            loaded = self._load_settings_payload(payload) if payload else self._default_settings()
            if self._stored_payload_unrecoverable:
                self._settings = loaded
                if self._log_service is not None:
                    self._log_service.error(
                        "gateway.settings",
                        "已存储的设置本次带不回来（无法解析 / 密钥解不开 / model 段校验失败），"
                        "以默认值运行且**未回写**（库里那一行保持原样）；在设置页保存会覆盖它，"
                        f"请先人工检查 settings 表 {self._SETTINGS_KEY} 行。",
                    )
                return
            # 先写库再换内存：写失败时这一进程继续使用旧值，不能出现"接口报错但读取已生效"。
            self._persist(loaded)
            self._settings = loaded
        if self._log_service is not None:
            self._log_service.info("gateway.settings", "Single DeepSeek settings initialized")

    def output_language(self) -> OutputLanguage:
        """零拷贝读取当前归一化界面/报告语言，避免每次 HTTP 请求克隆整份设置。"""
        return normalize_output_language(self._settings.system.language)

    def get(self) -> SettingsData:
        # capabilities 是**本进程的事实**（本次启动的读取结果），不是用户设置：
        # 每次读都现算一次，见 `_capabilities`。
        return sanitize_settings(self._settings).model_copy(
            update={"capabilities": self._capabilities()}
        )

    def get_internal(self) -> SettingsData:
        # **也现算**（与 `get` 同一句）：`self._settings` 里存的 `capabilities` 是它被构造
        # 那一刻的值——`__init__` 的默认值、或 `update` 替换之前那一份，两份都是"改之前"的
        # 答案。它的读者是诊断摘要与诊断导出，而那正是"报告一个与本进程行为相反的旗标"最容易
        # 骗到人的地方。
        return self._settings.model_copy(update={"capabilities": self._capabilities()})

    def get_model(self) -> DeepSeekModelSettings:
        return self._settings.model.model_copy(deep=True)

    def model_signature(self) -> tuple[str, str, str, str, str]:
        return model_invocation_signature(self._settings.model)

    def update(self, payload: SettingsUpdateRequest) -> SettingsData:
        with self._lock:
            active_language = normalize_output_language(payload.system.language)
            existing_model = self._settings.model
            incoming_model = payload.model
            normalized_incoming_url = normalize_base_url(incoming_model.base_url)
            normalized_existing_url = normalize_base_url(existing_model.base_url)
            if (
                normalized_incoming_url != normalized_existing_url
                and existing_model.api_key is not None
                and not has_fresh_api_key(incoming_model.api_key)
            ):
                raise BaseUrlChangedRequiresKeyError()
            api_key = resolve_api_key(
                incoming_model.api_key,
                existing_model,
                incoming_base_url=normalized_incoming_url,
            )
            next_model = self._normalize_model(
                incoming_model.model_copy(
                    update={"api_key": api_key, "api_key_present": bool(api_key)}
                )
            )
            if model_invocation_signature(existing_model) != model_invocation_signature(next_model):
                next_model = next_model.model_copy(
                    update={
                        "runtime_status": "pending",
                        "error_message": None,
                        "last_checked_at": None,
                    }
                )
            self._reject_template_edits(payload.prompt_templates, active_language)
            next_settings = SettingsData(
                model=next_model,
                prompt_templates=self._code_templates(active_language),
                system=payload.system.model_copy(update={"language": active_language}),
                workflow_defaults=payload.workflow_defaults.model_copy(deep=True),
                trading_profile=payload.trading_profile.model_copy(deep=True),
                chat_model=payload.chat_model.model_copy(deep=True),
                capabilities=self._capabilities(),
            )
            self._persist(next_settings)
            self._settings = next_settings
            return self.get()

    def reset(self) -> SettingsData:
        with self._lock:
            # 界面语言不属于被重置的配置：参数全部回默认且清除已保存密钥（不回读环境变量种子密钥，
            # 兑现重置确认框"清除已保存的 DeepSeek API 密钥"的承诺）；环境变量密钥仅用于空库首启。
            defaults = self._default_settings(
                self._settings.system.language, include_env_api_key=False
            )
            self._persist(defaults)
            self._settings = defaults
            return self.get()

    def resolve_probe_candidate(
        self, candidate: ModelProbeRequest | None
    ) -> tuple[DeepSeekModelSettings, bool]:
        """构造探测候选模型；第二个返回值表示该候选是否严格等于当前已保存的模型调用签名。"""
        with self._lock:
            existing = self._settings.model
            if candidate is None:
                return existing.model_copy(deep=True), True
            target_url = normalize_base_url(
                candidate.base_url if candidate.base_url is not None else existing.base_url
            )
            if (
                target_url != normalize_base_url(existing.base_url)
                and existing.api_key is not None
                and not has_fresh_api_key(candidate.api_key)
            ):
                raise BaseUrlChangedRequiresKeyError()
            api_key = resolve_api_key(candidate.api_key, existing, incoming_base_url=target_url)
            built = self._normalize_model(
                existing.model_copy(
                    update={
                        "model": candidate.model if candidate.model is not None else existing.model,
                        "base_url": target_url,
                        "thinking_level": (
                            candidate.thinking_level
                            if candidate.thinking_level is not None
                            else existing.thinking_level
                        ),
                        "api_key": api_key,
                        "api_key_present": bool(api_key),
                    }
                )
            )
            matches_saved = model_invocation_signature(built) == model_invocation_signature(
                existing
            )
            return built, matches_saved

    def record_model_probe(
        self,
        expected_signature: tuple[str, str, str, str, str],
        *,
        runtime_status: Literal["connected", "pending", "failed"] | None = None,
        error_message: str | None = None,
        update_error: bool = False,
        available_models: list[str] | None = None,
        last_checked_at: datetime | None = None,
    ) -> DeepSeekModelSettings:
        """按签名 CAS 条件写回探测元数据：绝不覆盖并发保存的配置，也绝不重写已清除的密钥。"""
        with self._lock:
            current = self._settings.model
            if model_invocation_signature(current) != expected_signature:
                return self.get_model()
            updates: dict[str, Any] = {}
            if runtime_status is not None and runtime_status != current.runtime_status:
                updates["runtime_status"] = runtime_status
            if update_error and error_message != current.error_message:
                updates["error_message"] = error_message
            if available_models is not None:
                normalized_models = (
                    [] if available_models == [] else normalize_available_models(available_models)
                )
                if normalized_models != current.available_models:
                    updates["available_models"] = normalized_models
            if last_checked_at is not None and (
                updates or current.last_checked_at != last_checked_at
            ):
                updates["last_checked_at"] = last_checked_at
            if not updates:
                return self.get_model()
            # 仅有时间戳变化而状态/错误/列表均未变时不落盘，抑制后台心跳写放大。
            if set(updates) == {"last_checked_at"}:
                return self.get_model()
            next_settings = self._settings.model_copy(deep=True)
            next_settings.model = current.model_copy(update=updates)
            self._persist(next_settings)
            self._settings = next_settings
            return self.get_model()

    def clear_model_key(self) -> DeepSeekModelSettings:
        with self._lock:
            next_settings = self._settings.model_copy(deep=True)
            next_settings.model = next_settings.model.model_copy(
                update={
                    "api_key": None,
                    "api_key_present": False,
                    "runtime_status": "pending",
                    "error_message": None,
                    "last_checked_at": None,
                }
            )
            self._persist(next_settings)
            self._settings = next_settings
            return self.get_model()

    def available_models(self) -> list[str]:
        with self._lock:
            model = self._settings.model
            if not model.available_models and model.error_message == "no_supported_models":
                return []
            return list(model.available_models) if model.available_models else fallback_models()

    def model_available(self, model: str) -> bool:
        """`/models` 成功探测到的清单是否包含这个模型（alias 先归一）。"""
        return normalize_model_id(model) in self.available_models()

    def assert_model_available(self, model: str) -> None:
        if not self.model_available(model):
            raise ValueError("model_unavailable")

    def prompt_role(
        self, role_id: str, language: str | None = None
    ) -> PromptTemplateSettings | None:
        role_id = str(role_id or "").strip().lower()
        for template in self._code_templates(language):
            if template.template_id == role_id:
                return template
        return None

    def trading_style_template(self, language: str | None = None) -> PromptTemplateSettings:
        template = self.prompt_role("trading_style", language)
        if template is not None:
            return template
        return next(
            item for item in self._code_templates(language) if item.template_id == "trading_style"
        )

    def workflow_defaults(self) -> WorkflowDefaults:
        return self._settings.workflow_defaults.model_copy(deep=True)

    def trading_profile(self) -> TradingProfileSettings:
        """用户的交易偏好（进提示词与报告，评级/方向不读；单笔风险由仓位阶段读取）。"""
        return self._settings.trading_profile.model_copy(deep=True)

    def _capabilities(self) -> RuntimeCapabilities:
        """本进程的**运行时事实**：第三态由本次启动的读取结果决定。

        它是**派生值**：既不从库里读（库里那份是别的进程写的），也不落库（见 `_persist`）——
        落库等于把"这一次启动的挂载状态"写成用户的配置，下次以别的 env 启动时，库里的旧值会
        被读成"现状"。界面只拿它决定要不要摆入口、要不要说"这是默认值"。
        """
        return RuntimeCapabilities(
            chat_vision_models=list(DEEPSEEK_VISION_MODELS),
            settings_payload_unrecoverable=self._stored_payload_unrecoverable,
        )

    def _default_settings(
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
            prompt_templates=self._code_templates(active_language),
            system=system,
            workflow_defaults=WorkflowDefaults(),
            chat_model=ChatModelSettings(),
            capabilities=self._capabilities(),
        )

    def _load_settings_payload(self, payload_json: str) -> SettingsData:
        try:
            raw = json.loads(payload_json)
        except (TypeError, json.JSONDecodeError):
            self._stored_payload_unrecoverable = True
            return self._default_settings()
        if not isinstance(raw, dict):
            self._stored_payload_unrecoverable = True
            return self._default_settings()
        if "model" not in raw:
            if any(section in raw for section in _KNOWN_SETTINGS_SECTIONS):
                self._stored_payload_unrecoverable = True
            return self._default_settings()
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
        defaults = self._default_settings(
            raw.get("system", {}).get("language") if isinstance(raw.get("system"), dict) else None
        )
        raw_model = raw.get("model")
        model_raw: dict[str, Any] = dict(raw_model) if isinstance(raw_model, dict) else {}
        model_raw = {**model_raw, "provider_id": DEEPSEEK_PROVIDER_ID, "output_format": "json"}
        # 迁移：`parameter_preset` 曾是模型设置里的字段，但它既没有 UI 也从没进过请求体。
        # 它删除后，库里存的旧 payload 仍带着这个键，而模型是 extra="forbid" —— 不在这里
        # 丢掉它，`model_validate` 会抛错、被下面的 except 吞掉，**整个 model 段回落默认值**
        # （连密钥一起悄悄丢掉）。所以读的时候主动丢弃这个已退休的键。
        model_raw.pop("parameter_preset", None)
        legacy_model_fields = dict(model_raw)
        for field in _LEGACY_MODEL_FIELDS:
            model_raw.pop(field, None)
        model_raw["thinking_level"] = _legacy_thinking_level(
            legacy_model_fields, defaults.model.thinking_level
        )
        key = model_raw.get("api_key")
        if isinstance(key, str) and key:
            decrypted = decrypt_api_key(self._current_encryption_key(), key, self._log_service)
            model_raw["api_key"] = decrypted or None
            if not decrypted:
                # 库里确实有一串密钥，而这一次解不开（`decrypt_api_key` 以空串报失败）。
                # 回写会把那串密文换成"没有密钥"，于是它连"以后换对钥再试"的机会都没有了。
                self._stored_payload_unrecoverable = True
        try:
            model = self._normalize_model(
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
            raw.get("system", {}).get("language") if isinstance(raw.get("system"), dict) else None
        )
        # **一段一判**（各回各的默认值）：三段共用一个 try/except 的话，一段坏掉就把另外两段
        # 也一起换成默认值；而且这条分支不置 `_stored_payload_unrecoverable`，于是 `initialize`
        # 会照旧 `_persist` 把那份"默认值"写回库——用户库里本来完全有效的 system /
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
            prompt_templates=self._code_templates(active_language),
            system=system.model_copy(update={"language": active_language}),
            workflow_defaults=workflow,
            trading_profile=trading_profile,
            chat_model=chat_model,
            capabilities=self._capabilities(),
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

    def _normalize_model(self, model: DeepSeekModelSettings) -> DeepSeekModelSettings:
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

    def _code_templates(self, language: str | None) -> list[PromptTemplateSettings]:
        """九个角色提示词的**唯一来源**：代码里的默认表。

        这一格只有一条路：代码里的默认表按 `language` 取对应那份语言表。读库、读传入载荷、
        "未改动就升级"那三条路服务的是"用户可以编辑"，编辑能力取消后它们全部失去理由——
        库里的副本只会与代码漂，而"未改动就升级"那套机制存在的意义就是追这个漂。
        """
        return build_prompt_templates_from_specs(
            _prompt_template_specs_for_language(
                normalize_output_language(language or self._settings.system.language)
            )
            + chat_prompt_template_specs(language or self._settings.system.language)
        )

    def _reject_template_edits(self, incoming: list[PromptTemplateSettings], language: str) -> None:
        """载荷里的模板若与代码默认值不同，整次保存拒绝。

        **不静默忽略**：界面会走到"设置已保存"而用户改的那几行一个字没生效，那是谎。
        前端保存时不再发这一段，所以正常路径下这里恒不触发；它守着的是"以后有人再
        试着把它改回来"。
        """
        if not incoming:
            return
        expected = {item.template_id: item for item in self._code_templates(language)}
        changed = sorted(
            item.template_id
            for item in incoming
            if expected.get(item.template_id) is None
            or item.default_template != expected[item.template_id].default_template
        )
        if changed:
            raise PromptTemplatesNotEditableError(changed)

    def _current_encryption_key(self) -> bytes:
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

    def _persist(self, settings: SettingsData) -> None:
        payload = settings.model_copy(deep=True)
        stored_key: str | None = None
        if payload.model.api_key is not None:
            raw_key = payload.model.api_key.get_secret_value()
            if raw_key and not is_encrypted_format(raw_key):
                raw_key = encrypt_api_key(self._current_encryption_key(), raw_key)
                payload.model.api_key = SecretStr(raw_key)
            stored_key = raw_key or None
        overwrote_unrecoverable = self._stored_payload_unrecoverable
        dumped = payload.model_dump(
            mode="json",
            # 两个 `exclude` 都是刻意的：
            # `capabilities` 是**本进程的运行时事实**（本次启动读设置的结果），不是用户设置。
            # 写进库等于把"这一次启动的状态"存成配置——下次读到的是旧结论，而界面据它决定
            # 要不要说"这一页是默认值"。
            # `prompt_templates` 由**代码**拥有（见 `_code_templates`）：库里再存一份副本
            # 与代码漂，改代码默认值就不生效。落库的载荷里没有模板段。
            exclude={"capabilities", "prompt_templates"},
        )
        # `api_key` 的序列化器是**响应面**的兜底：任何非 None 都写成掩码，好让漏了
        # `_public_model` / `sanitize` 的调用也不会把密钥泄进响应或日志。同一份兜底套到落库
        # 这一份 dump 上，刚加密的密文就在写盘那一刻被抹成掩码——下次启动读回来是掩码，
        # `_normalize_model` 认成"没配密钥"，用户保存的密钥静默消失，而日志说的是"已保存"。
        # 持久化面要的就是那份密文，所以只在这一格把它带回；响应面的掩码一处不动。
        dumped["model"]["api_key"] = stored_key
        self._storage.upsert_settings_payload(
            self._SETTINGS_KEY,
            json.dumps(dumped, ensure_ascii=False, indent=2),
        )
        if overwrote_unrecoverable:
            # 写成功才算覆盖掉：此后库里那一行是本进程写进去的，"带不回来"这个事实已经结束，
            # 提示继续挂着就会反过来撒谎（它说的正是"库里那一行还是原样"）。
            self._stored_payload_unrecoverable = False
            if self._log_service is not None:
                self._log_service.warning(
                    "gateway.settings",
                    f"本次启动带不回来的 settings 行（{self._SETTINGS_KEY}）已被这次保存覆盖，"
                    "原始字节不再可读。",
                )
