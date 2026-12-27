from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

from prophex_gateway.config import AppSettings
from prophex_gateway.contracts.generated import (
    ModelConnectionStatus,
    OutputLanguage,
)
from prophex_gateway.error_codes import (
    BASE_URL_CHANGED_REQUIRES_API_KEY,
    PROMPT_TEMPLATES_ARE_NOT_EDITABLE,
)
from prophex_gateway.localization import normalize_output_language
from prophex_gateway.models.model_ids import normalize_model_id
from prophex_gateway.models.settings import (
    DeepSeekModelSettings,
    ModelProbeRequest,
    PromptTemplateSettings,
    SettingsData,
    SettingsUpdateRequest,
    TradingProfileSettings,
    WorkflowDefaults,
)
from prophex_gateway.services.infra.encryption import resolve_encryption_key
from prophex_gateway.services.infra.log_service import LogService
from prophex_gateway.services.infra.protocols import SettingsStorage
from prophex_gateway.services.infra.provider_catalog import (
    fallback_models,
    normalize_available_models,
    normalize_base_url,
)
from prophex_gateway.services.settings.prompt_catalog import PromptTemplateCatalog
from prophex_gateway.services.settings.settings_document_store import (
    SETTINGS_KEY,
    SettingsDocumentStore,
)
from prophex_gateway.services.settings.settings_payload import (
    has_fresh_api_key,
    model_invocation_signature,
    resolve_api_key,
    sanitize_settings,
)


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
    def __init__(
        self,
        storage: SettingsStorage,
        app_settings: AppSettings,
        log_service: LogService | None = None,
    ) -> None:
        self._storage = storage
        self._app_settings = app_settings
        self._log_service = log_service
        # 启动期的钥保证：dev 首启生成、production 缺钥 fail-fast。之后加解密**每次现读**
        # （`SettingsDocumentStore.current_encryption_key`）——key 文件是外部事实，进程内不缓存。
        resolve_encryption_key(app_settings.paths.state_dir, storage, SETTINGS_KEY, log_service)
        self._prompt_templates = PromptTemplateCatalog()
        self._document = SettingsDocumentStore(
            app_settings, storage, self._prompt_templates, log_service
        )
        self._lock = threading.RLock()

    def initialize(self) -> None:
        payload = self._storage.get_settings_payload(SETTINGS_KEY)
        with self._lock:
            loaded = self._document.load(payload)
            if self._document.stored_payload_unrecoverable:
                self._document.settings = loaded
                if self._log_service is not None:
                    self._log_service.error(
                        "gateway.settings",
                        "已存储的设置本次带不回来（无法解析 / 密钥解不开 / model 段校验失败），"
                        "以默认值运行且**未回写**（库里那一行保持原样）；在设置页保存会覆盖它，"
                        f"请先人工检查 settings 表 {SETTINGS_KEY} 行。",
                    )
                return
            # 先写库再换内存：写失败时这一进程继续使用旧值，不能出现"接口报错但读取已生效"。
            self._document.persist(loaded)
            self._document.settings = loaded
        if self._log_service is not None:
            self._log_service.info("gateway.settings", "Single DeepSeek settings initialized")

    @property
    def app_version(self) -> str:
        return self._app_settings.version

    def output_language(self) -> OutputLanguage:
        """零拷贝读取当前归一化界面/报告语言，避免每次 HTTP 请求克隆整份设置。"""
        return normalize_output_language(self._document.settings.system.language)

    def get(self) -> SettingsData:
        # capabilities 是**本进程的事实**（本次启动的读取结果），不是用户设置：
        # 每次读都现算一次，见 `SettingsDocumentStore.capabilities`。
        return sanitize_settings(self._document.settings).model_copy(
            update={"capabilities": self._document.capabilities()}
        )

    def get_internal(self) -> SettingsData:
        # **也现算**（与 `get` 同一句）：`self._document.settings` 里存的 `capabilities` 是它被构造
        # 那一刻的值——`__init__` 的默认值、或 `update` 替换之前那一份，两份都是"改之前"的
        # 答案。它的读者是诊断摘要与诊断导出，而那正是"报告一个与本进程行为相反的旗标"最容易
        # 骗到人的地方。
        return self._document.settings.model_copy(
            update={"capabilities": self._document.capabilities()}
        )

    def get_model(self) -> DeepSeekModelSettings:
        return self._document.settings.model.model_copy(deep=True)

    def model_signature(self) -> tuple[str, str, str, str, str]:
        return model_invocation_signature(self._document.settings.model)

    def update(self, payload: SettingsUpdateRequest) -> SettingsData:
        with self._lock:
            active_language = normalize_output_language(payload.system.language)
            existing_model = self._document.settings.model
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
            next_model = self._document.normalize_model(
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
            changed_templates = self._prompt_templates.changed_template_ids(
                payload.prompt_templates, active_language
            )
            if changed_templates:
                raise PromptTemplatesNotEditableError(changed_templates)
            next_settings = SettingsData(
                model=next_model,
                prompt_templates=self._prompt_templates.code_templates(active_language),
                system=payload.system.model_copy(update={"language": active_language}),
                workflow_defaults=payload.workflow_defaults.model_copy(deep=True),
                trading_profile=payload.trading_profile.model_copy(deep=True),
                chat_model=payload.chat_model.model_copy(deep=True),
                capabilities=self._document.capabilities(),
            )
            self._document.persist(next_settings)
            self._document.settings = next_settings
            return self.get()

    def reset(self) -> SettingsData:
        with self._lock:
            # 界面语言不属于被重置的配置：参数全部回默认且清除已保存密钥（不回读环境变量种子密钥，
            # 兑现重置确认框"清除已保存的 DeepSeek API 密钥"的承诺）；环境变量密钥仅用于空库首启。
            defaults = self._document.default_settings(
                self._document.settings.system.language, include_env_api_key=False
            )
            self._document.persist(defaults)
            self._document.settings = defaults
            return self.get()

    def resolve_probe_candidate(
        self, candidate: ModelProbeRequest | None
    ) -> tuple[DeepSeekModelSettings, bool]:
        """构造探测候选模型；第二个返回值表示该候选是否严格等于当前已保存的模型调用签名。"""
        with self._lock:
            existing = self._document.settings.model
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
            built = self._document.normalize_model(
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
        runtime_status: ModelConnectionStatus | None = None,
        error_message: str | None = None,
        update_error: bool = False,
        available_models: list[str] | None = None,
        last_checked_at: datetime | None = None,
    ) -> DeepSeekModelSettings:
        """按签名 CAS 条件写回探测元数据：绝不覆盖并发保存的配置，也绝不重写已清除的密钥。"""
        with self._lock:
            current = self._document.settings.model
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
            next_settings = self._document.settings.model_copy(deep=True)
            next_settings.model = current.model_copy(update=updates)
            self._document.persist(next_settings)
            self._document.settings = next_settings
            return self.get_model()

    def clear_model_key(self) -> DeepSeekModelSettings:
        with self._lock:
            next_settings = self._document.settings.model_copy(deep=True)
            next_settings.model = next_settings.model.model_copy(
                update={
                    "api_key": None,
                    "api_key_present": False,
                    "runtime_status": "pending",
                    "error_message": None,
                    "last_checked_at": None,
                }
            )
            self._document.persist(next_settings)
            self._document.settings = next_settings
            return self.get_model()

    def available_models(self) -> list[str]:
        with self._lock:
            model = self._document.settings.model
            if not model.available_models and model.error_message == "no_supported_models":
                return []
            return list(model.available_models) if model.available_models else fallback_models()

    def chat_available_models(self) -> list[str]:
        return self.available_models()

    def chat_default_model(self) -> str:
        with self._lock:
            return normalize_model_id(self._document.settings.chat_model.model)

    def research_model_settings(self) -> DeepSeekModelSettings:
        return self.get_model()

    def chat_web_credentials(self) -> tuple[str, str] | None:
        """Search/Fetch 与摘要共用的凭据解析：分析模型的 key/base_url（chat 不单独配置）。"""
        with self._lock:
            model = self._document.settings.model
            if model.api_key is None:
                return None
            return model.base_url, model.api_key.get_secret_value()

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
        for template in self._prompt_templates.code_templates(
            language or self._document.settings.system.language
        ):
            if template.template_id == role_id:
                return template
        return None

    def trading_style_template(self, language: str | None = None) -> PromptTemplateSettings:
        template = self.prompt_role("trading_style", language)
        if template is not None:
            return template
        return next(
            item
            for item in self._prompt_templates.code_templates(
                language or self._document.settings.system.language
            )
            if item.template_id == "trading_style"
        )

    def workflow_defaults(self) -> WorkflowDefaults:
        return self._document.settings.workflow_defaults.model_copy(deep=True)

    def trading_profile(self) -> TradingProfileSettings:
        """用户的交易偏好（进提示词与报告，评级/方向不读；单笔风险由仓位阶段读取）。"""
        return self._document.settings.trading_profile.model_copy(deep=True)
