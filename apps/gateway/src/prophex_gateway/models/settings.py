from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_serializer,
    field_validator,
    model_validator,
)

from prophex_gateway.localization import OutputLanguage
from prophex_gateway.models._validators import output_language_validator
from prophex_gateway.models.model_ids import normalize_model_id
from prophex_gateway.models.percent import readable_percent

PromptTemplateGroupId = Literal[
    "core_analysis",
    "debate_and_judge",
    "final_convergence",
    "trading_style",
    "chat_assistant",
]
#: 思考等级：`off` 关闭思考；其余三档开启思考并作为 `reasoning_effort` 发送。
ThinkingLevel = Literal["off", "low", "high", "max"]


class DeepSeekModelSettings(BaseModel):
    """The sole model runtime configuration exposed by Prophex."""

    model_config = ConfigDict(extra="forbid")

    provider_id: Literal["deepseek"] = "deepseek"
    # 默认给 flash：当前在售的两个模型里它更便宜，而用户手上目前也只有它。
    model: str = "deepseek-flash"
    runtime_status: Literal["connected", "pending", "failed"] = "pending"
    api_key_present: bool = False
    api_key: SecretStr | None = None
    available_models: list[str] = Field(default_factory=list)
    error_message: str | None = None
    last_checked_at: datetime | None = None
    base_url: str = "https://api.deepseek.com"
    # 思考等级是唯一可调的采样/推理参数：off 关闭思考，low/high/max 开启并发送 effort。
    # 温度、Top P、最大输出不再由用户设置；最大输出固定为 DSH 的 256000。
    thinking_level: ThinkingLevel = "high"
    output_format: Literal["json"] = "json"

    @field_serializer("api_key")
    def _serialize_api_key(self, value: SecretStr | None) -> str | None:
        # 序列化层兜底掩码——即使某出口漏了 _public_model/sanitize，
        # 明文也不会进入任何响应/日志。掩码哨兵与 helpers.resolve_api_key 的
        # looks_like_masked_key（全星判等）兼容，回传掩码视为"未变更"。
        return "********" if value is not None else None


class ChatModelSettings(BaseModel):
    """Chat 助手的模型参数。

    **没有** key/base_url：复用分析模型的 DeepSeek key/base_url。模型与思考等级是两个
    具体值；温度、Top P、最大输出不再暴露为设置（最大输出固定 256000）。
    """

    model_config = ConfigDict(extra="forbid")

    model: str = "deepseek-flash"
    thinking_level: ThinkingLevel = "high"

    @field_validator("model")
    @classmethod
    def _validate_model(cls, value: str) -> str:
        normalized = normalize_model_id(value)
        if not normalized:
            raise ValueError("model must not be empty")
        return normalized


class PromptTemplateSettings(BaseModel):
    """一个角色的指令文本。**它只由代码拥有**：模板住在
    `services/settings/prompt_templates*.py`，不落库、不可编辑（设置页只读）。

    这里**没有** `template` 字段：模板若与 `default_template` 成对存在、读路径又优先取
    库里那份，"库里那份"与"代码那份"就会长期不一致，改代码默认值也不会生效。
    同一个事实只留一份——字段名照实说它的来源。
    """

    template_id: str
    group: PromptTemplateGroupId
    title: str
    description: str
    boundary_copy: str
    default_template: str


#: 已退役的档案字段：旧库、旧报告和旧客户端载荷里仍可能带着它们。
#: `model_validator(mode="before")` 在 `extra="forbid"` 之前丢掉这些**已知**键，
#: 这样退役不会把整段档案打成"读不出来"（那会连带加密密钥一起回落默认值）。
#: 判断侧三项也在这里：它们只进提示词与报告回显，不参与任何确定性判断。
_RETIRED_TRADING_PROFILE_FIELDS = frozenset(
    {
        "primary_timeframe",
        "reference_timeframes",
        "max_positions",
        "setups",
        "entry_trigger",
        "divergence_lowers_conviction",
    }
)


class TradingProfileSettings(BaseModel):
    """只剩**单笔风险默认值**：仓位计算读它；「本次分析」可以在请求里覆盖它。

    那三项（惯用设置 / 入场触发 / 背离处置）只进提示词、不参与任何确定性判断，
    却以设置控件的形式出现——界面看起来能控制一件它控制不了的事。它们已退役；
    系统的结构判断留在确定性层，人的判断走图上标注与引用报告。
    """

    model_config = ConfigDict(extra="forbid")

    #: 单笔风险（百分数，字符串以免浮点误差）：仓位计算的默认值。
    risk_per_trade_percent: str = "5"

    @model_validator(mode="before")
    @classmethod
    def _drop_retired_fields(cls, value: object) -> object:
        """丢掉已退役的**已知**键；其余未知键仍由 `extra="forbid"` 拒绝。

        旧报告是只读的历史快照，不会走设置迁移；旧客户端也可能仍带着这些键。在这里丢弃
        比让整段 `ValidationError` 更安全——报告那一侧会把读不出的档案整份丢掉。
        """
        if not isinstance(value, dict):
            return value
        return {
            key: item for key, item in value.items() if key not in _RETIRED_TRADING_PROFILE_FIELDS
        }

    @field_validator("risk_per_trade_percent")
    @classmethod
    def validate_risk_per_trade_percent(cls, value: str) -> str:
        """必须是 `(0, 100]` 里的一个数（判据在 `readable_percent`，只写一处）。

        空串曾一路进提示词与报告回显，渲染成"单笔风险：%；"——一个占位值冒充结论
        （AGENTS §2）。校验器挡在写入口；库里的旧值仍由 `readable_percent` 在读取处兜底。
        """
        normalized = readable_percent(value)
        if normalized is None:
            raise ValueError("risk_per_trade_percent must be within (0, 100]")
        return normalized


#: 已退役的系统设置键：旧库与旧客户端载荷里仍可能带着它们。`extra="forbid"` 之下不主动
#: 丢掉这些**已知**键，整段 system 会校验失败、按默认值回落（`_coerce_section` 会为它置
#: "带不回来"旗标）。`diagnostics_mode`（summary/detailed）删前没有任何读者；
#: `indicator_check_enabled` 在指标检查改为**常开**后退役——那个面不再有可关的开关，
#: 旧载荷里的 false 只是历史值，不是一条仍生效的设置；
#: `workspace_live_refresh_interval_seconds` 在断流兜底改成固定节拍的纯本地读后退役
#: ——它限的原本是"会向上游取数的刷新"，那个前提没有了。
_RETIRED_SYSTEM_SETTINGS_FIELDS = frozenset(
    {"diagnostics_mode", "indicator_check_enabled", "workspace_live_refresh_interval_seconds"}
)


class SystemSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: OutputLanguage = "zh-CN"
    # 这个刷新间隔的界与设置页 `SYSTEM_INTERVAL_LIMITS` 是同一个区间（10–300），
    # 两侧必须同宽——由 `gate:contract` 钉住；界外值让整段按既有纪律回落默认值。
    gateway_sync_interval_seconds: int = Field(default=30, ge=10, le=300)
    _normalize_language = output_language_validator("language")

    @model_validator(mode="before")
    @classmethod
    def _drop_retired_fields(cls, value: object) -> object:
        """丢掉已退役的**已知**键（见 `_RETIRED_SYSTEM_SETTINGS_FIELDS`）；其余未知键仍被拒。"""
        if not isinstance(value, dict):
            return value
        return {
            key: item for key, item in value.items() if key not in _RETIRED_SYSTEM_SETTINGS_FIELDS
        }


class RuntimeCapabilities(BaseModel):
    """本进程的**运行时事实**：由 env 与本次启动的读取结果决定，界面上改不了。

    界面据此决定要不要摆入口：没挂的面摆出来就是承诺一件做不到的事。
    """

    # 库里那一行本次带不回来（见 `SettingsService.initialize`）。设置页要靠它把
    # "这里显示的是默认值"说清楚——否则默认值会被读成"我的设置就是这些"。
    settings_payload_unrecoverable: bool = False
    #: 能读图的模型 id；由 `provider_catalog.DEEPSEEK_VISION_MODELS` 填充。
    #: 附件入口据此决定摆不摆——模型不支持时摆出来就是承诺一件做不到的事。
    chat_vision_models: list[str] = Field(default_factory=list)


DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS = 1800
DEFAULT_ANALYSIS_GLOBAL_TIMEOUT_SECONDS = 7200
DEFAULT_QUEUE_TIMEOUT_SECONDS = 60


#: 已退役的工作流字段：流程五键与 `include_judge` 曾住在这一段，但设置页没有控件、
#: 运行时没有读者，已整体退役——分析流程改由任务载荷声明（`models/tasks.py` 的
#: `WorkflowConfig`）。旧库与旧客户端载荷里仍可能带着它们，`model_validator(mode="before")`
#: 丢掉这些**已知**键，让它们被显式忽略，而不是静默漏进模型。
_RETIRED_WORKFLOW_DEFAULTS_FIELDS = frozenset(
    {
        "core_steps",
        "role_profile_id",
        "debate_rounds",
        "include_judge",
        "include_synthesizer",
        "include_evaluator",
    }
)


class WorkflowDefaults(BaseModel):
    """分析管线的三个超时保护。

    每次分析跑什么步骤由**任务载荷**决定（`models/tasks.py` 的 `WorkflowConfig`）：工作台
    按产品方法写死步骤清单，API 客户端可自定义——设置里不存流程副本。
    """

    provider_request_timeout_seconds: int = Field(
        default=DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS, ge=10, le=86400
    )
    analysis_global_timeout_seconds: int = Field(
        default=DEFAULT_ANALYSIS_GLOBAL_TIMEOUT_SECONDS, ge=120, le=86400
    )
    queue_timeout_seconds: int = Field(default=DEFAULT_QUEUE_TIMEOUT_SECONDS, ge=10, le=3600)

    @model_validator(mode="before")
    @classmethod
    def _drop_retired_fields(cls, value: object) -> object:
        """丢掉已退役的**已知**键（见 `_RETIRED_WORKFLOW_DEFAULTS_FIELDS`）。"""
        if not isinstance(value, dict):
            return value
        return {
            key: item for key, item in value.items() if key not in _RETIRED_WORKFLOW_DEFAULTS_FIELDS
        }


class SettingsData(BaseModel):
    model: DeepSeekModelSettings
    # 只读面：当前 `system.language` 下九个角色的指令文本，全部来自代码——分析按任务的
    # `output_language` 取模板，这个只读模型不需要任何语言轴。
    prompt_templates: list[PromptTemplateSettings]
    system: SystemSettings = Field(default_factory=SystemSettings)
    workflow_defaults: WorkflowDefaults = Field(default_factory=WorkflowDefaults)
    #: 只剩单笔风险默认值；「本次分析」可以在请求里覆盖它。
    trading_profile: TradingProfileSettings = Field(default_factory=TradingProfileSettings)
    # Chat 助手的模型参数；具体值、独立于分析模型，落库（`_persist` 不排除它）。
    chat_model: ChatModelSettings = Field(default_factory=ChatModelSettings)
    # 读的时候现算，不落库（见 `SettingsService._capabilities` 与 `_persist`）。
    capabilities: RuntimeCapabilities = Field(default_factory=RuntimeCapabilities)


class SettingsUpdateRequest(BaseModel):
    # 无 extra="forbid" 是有意为之的迁移兼容：读侧（_coerce_single_settings 走
    # SettingsData/SettingsUpdateRequest 之外的模型）对旧库里的未知键应静默丢弃，
    # 而更新请求允许宽松字段，避免历史保存的配置在升级后被整段拒绝。
    model: DeepSeekModelSettings
    # 保留这个字段只为**能对账**，不是能改：模板由代码拥有。载荷里它若与代码默认值不同，
    # `SettingsService.update` 会拒绝整次保存（`prompt_templates_are_not_editable`）——
    # 静默忽略等于"你保存了、但改的东西没生效"，那正是这一轮要消灭的谎。
    prompt_templates: list[PromptTemplateSettings] = Field(default_factory=list)
    system: SystemSettings = Field(default_factory=SystemSettings)
    workflow_defaults: WorkflowDefaults = Field(default_factory=WorkflowDefaults)
    trading_profile: TradingProfileSettings = Field(default_factory=TradingProfileSettings)
    chat_model: ChatModelSettings = Field(default_factory=ChatModelSettings)


class ModelProbeRequest(BaseModel):
    """设置页无副作用探测/刷新载荷：测试候选配置而不提前改写已保存设置。"""

    model_config = ConfigDict(extra="forbid")

    model: str | None = None
    base_url: str | None = None
    thinking_level: ThinkingLevel | None = None
    api_key: SecretStr | None = None


class SettingsActionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # `ok` 说的是**这件事的结果**：`/settings/model/test` 探到不通就是 false，
    # `/model/models` 没从上游拿到列表时同样是 false（回落到已保存的列表不是"刷新"的结果）。
    # 只有清 key 是"做完即成"——它失败会抛异常走错误信封、不会走到这里，所以那里恒为 true。
    ok: bool = True
    message: str
    section_id: str = "models"
    runtime: DeepSeekModelSettings
    available_models: list[str] = Field(default_factory=list)
