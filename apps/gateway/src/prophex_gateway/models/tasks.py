from __future__ import annotations

import re
import warnings
from datetime import datetime
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, Final, Literal, cast, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from prophex_gateway.contracts import SHARED_CONSTANTS
from prophex_gateway.localization import OutputLanguage, normalize_output_language
from prophex_gateway.models.percent import STRICT_DECIMAL_PATTERN, readable_percent
from prophex_gateway.models.technical import (
    MAX_ANALYSIS_CUSTOM_INDICATORS,
    IndicatorMode,
    IndicatorPresetId,
    IndicatorSpec,
    resolve_preset_indicator_specs,
)

SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{2,20}$")
_POSITION_DECIMAL_PATTERN = STRICT_DECIMAL_PATTERN


def validate_symbol_format(value: str) -> str:
    """Validate symbol format against SYMBOL_PATTERN. Returns value on success.

    Single source of truth for symbol format validation, used by Pydantic field
    validators and the module-level `validate_symbol` in market.helpers.
    """
    if not SYMBOL_PATTERN.fullmatch(value):
        # 截断回显避免超长恶意输入
        display = value[:32] + "…" if len(value) > 32 else value
        raise ValueError(
            f"Invalid symbol format: '{display}'. Expected 2-20 uppercase letters/digits (e.g., BTCUSDT)."
        )
    return value


class TaskStatus(str, Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


CoreWorkflowStep = Literal["technical", "sentiment", "debate", "judge", "position"]
#: 「核心分析」那三步（judge / position 不在此列）：设置的默认值与任务创建的核心步骤判据共用这一份。
CORE_ANALYSIS_STEPS: Final[tuple[CoreWorkflowStep, ...]] = ("technical", "sentiment", "debate")
RoleProfileId = Literal["long_short_split"]

AnalysisTimeframe = Literal["15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w"]
PriceScale = Literal["linear", "log"]

#: `AnalysisTimeframe` 的全部取值。**为什么只有这一份**：这张表原本被抄在四处（这里的 Literal、
#: 流订阅的取值判据、两个 HTTP 查询各自的 `pattern`），加一档周期而漏掉任何一处都不会红任何门禁——
#: 漏掉的那条路于是自己决定"这个周期算不算存在"。其余各处一律从这两个名字取。
ANALYSIS_TIMEFRAMES: Final[tuple[str, ...]] = get_args(AnalysisTimeframe)
ANALYSIS_TIMEFRAME_PATTERN: Final[str] = f"^({'|'.join(ANALYSIS_TIMEFRAMES)})$"

#: 客观事实面板默认读取的三档：POC/VAH/VAL 与末根 K 线信号。
#: 这三档覆盖交易尺度：更大的周期时间跨度过长、更小的周期噪音大于结构。
OBJECTIVE_TIMEFRAMES: Final[tuple[AnalysisTimeframe, ...]] = ("1h", "4h", "1d")

_REFERENCE_TIMEFRAME_MAP: dict[str, list[str]] = {
    key: list(values) for key, values in SHARED_CONSTANTS["timeframes"]["reference_map"].items()
}

_OBJECTIVE_TIMEFRAME_MAP: dict[str, str | None] = dict(
    SHARED_CONSTANTS["timeframes"]["objective_map"]
)

#: 周期由短到长的顺序；判"目标周期是否严格更高"与"参考周期在高档还是低档"共用它。
_TIMEFRAME_RANK: Final[dict[str, int]] = {
    timeframe: index for index, timeframe in enumerate(ANALYSIS_TIMEFRAMES)
}


def timeframe_rank(timeframe: str) -> int | None:
    """这个周期在 `ANALYSIS_TIMEFRAMES` 里的秩；认不出的周期返回 `None`，不编一个位置。"""
    return _TIMEFRAME_RANK.get(timeframe)


class Session(BaseModel):
    session_id: str
    task_id: str
    created_at: datetime
    status: TaskStatus
    queued_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class RuntimeEvent(BaseModel):
    seq: int
    event_type: str
    task_id: str
    session_id: str
    created_at: datetime
    payload: dict[str, Any] = Field(default_factory=dict)


class RuntimeEventList(BaseModel):
    items: list[RuntimeEvent]
    total: int


class PositionInputs(BaseModel):
    """本次仓位计算：本金 + 可选的单笔风险覆盖。

    `risk_per_trade` 缺省时用设置里的**默认单笔风险**；给了就以它为准。把
    风险锁成"只能来自保存的交易偏好"，于是同一笔 5% 会套到每一笔交易上；主观交易的仓位
    该按这一笔的把握度调整，所以这里重新接受本次覆盖。
    """

    model_config = ConfigDict(extra="forbid")

    account_capital: str
    #: 本次单笔风险（百分数）；缺省 = 设置里的默认值。
    risk_per_trade: str | None = None

    @field_validator("account_capital")
    @classmethod
    def validate_decimal_input(cls, value: str) -> str:
        normalized = value.strip().replace(",", "")
        if not _POSITION_DECIMAL_PATTERN.fullmatch(normalized):
            raise ValueError("account_capital must be a positive decimal")
        try:
            amount = Decimal(normalized)
        except InvalidOperation as exc:
            raise ValueError("account_capital must be a valid decimal") from exc
        if amount <= 0:
            raise ValueError("account_capital must be greater than zero")
        return normalized

    @field_validator("risk_per_trade")
    @classmethod
    def validate_risk_per_trade(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = readable_percent(value)
        if normalized is None:
            raise ValueError("risk_per_trade must be within (0, 100]")
        return normalized


class WorkflowConfig(BaseModel):
    # `extra="forbid"` 与同族的 `TaskCreateRequest` / `PositionInputs` 对齐。
    # 它是这几兄弟里唯一的例外，而宽容的后果不是"少一层校验"：`workflow` 里拼错或改名的键会被
    # **静默丢弃**，然后落回那个字段的默认值——请求者以为设上了，实际拿到的是默认行为，
    # 全程没有任何一处报错。那正是本仓要消灭的那类静默降级。
    #
    # 退役字段（如 `analysis_profile`）由 `services/task/task_state.py` 在校验前显式剔除，**不靠放开这里**：
    # 放开会对所有未知键静默容忍，把刚关上的那扇门重新打开。
    model_config = ConfigDict(extra="forbid")

    core_steps: list[CoreWorkflowStep] = Field(default_factory=list)
    role_profile_id: RoleProfileId | None = "long_short_split"
    debate_rounds: int = Field(default=1, ge=1, le=3)
    include_evaluator: bool = True

    @model_validator(mode="after")
    def normalize(self) -> "WorkflowConfig":
        self.core_steps = list(dict.fromkeys(self.core_steps))
        if "judge" in self.core_steps and "debate" not in self.core_steps:
            raise ValueError("judge requires debate")
        if "debate" in self.core_steps:
            if "judge" not in self.core_steps:
                self.core_steps.append("judge")
            self.role_profile_id = "long_short_split"
        else:
            self.role_profile_id = None
        # Evaluator is always enabled by design — it produces the final quality
        # score and evaluation summary that the report and UI depend on. Removing
        # it would leave the report in an incomplete state.
        # 原实现静默丢弃 include_evaluator=False，改为显式 warn 后覆盖
        if not self.include_evaluator:
            warnings.warn(
                "include_evaluator=False 不被支持——评估器按设计始终启用（产出质量评分与评估摘要）。"
                "已自动覆盖为 True。",
                stacklevel=2,
            )
            self.include_evaluator = True
        return self

    @property
    def includes_position(self) -> bool:
        return "position" in self.core_steps


class StageProgress(BaseModel):
    model_config = ConfigDict(extra="forbid")

    completed_stages: int = 0
    total_stages: int = 0
    current_index: int = 0
    current_label: str | None = None
    active_labels: list[str] = Field(default_factory=list)
    current_note: str | None = None
    current_started_at: datetime | None = None
    current_elapsed_ms: int = 0
    last_completed_label: str | None = None
    completed_labels: list[str] = Field(default_factory=list)
    degraded_labels: list[str] = Field(default_factory=list)


class TaskCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    output_language: OutputLanguage = "zh-CN"
    timeframe: AnalysisTimeframe = "1h"
    reference_timeframes: list[AnalysisTimeframe] = Field(default_factory=list)
    #: TP2 读哪一档结构。`None` = 用 `_OBJECTIVE_TIMEFRAME_MAP` 的默认值；
    #: 显式给出时必须严格高于分析周期，否则 422——目标周期不是"再看一眼同周期"。
    objective_timeframe: AnalysisTimeframe | None = None
    workflow: WorkflowConfig
    indicator_mode: IndicatorMode = "preset"
    indicator_preset: IndicatorPresetId | None = None
    custom_indicators: list[IndicatorSpec] | None = None
    #: 图表当前价格坐标刻度：对数坐标下画布几何/斐波读数按对数比例与屏幕所见保持一致。
    price_scale: PriceScale = "linear"
    reference_report_id: str | None = None
    position_inputs: PositionInputs | None = None
    risk_per_trade: Decimal | None = Field(default=None, gt=0, le=100)

    @field_validator("risk_per_trade")
    @classmethod
    def validate_top_level_risk_per_trade(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        if not value.is_finite():
            raise ValueError("risk_per_trade must be a finite decimal within (0, 100]")
        return value

    @field_validator("symbol")
    @classmethod
    def validate_symbol(cls, value: str) -> str:
        return validate_symbol_format(value)

    @model_validator(mode="after")
    def normalize_timeframes(self) -> "TaskCreateRequest":
        self.output_language = normalize_output_language(self.output_language)
        if self.indicator_mode == "custom":
            self.indicator_preset = None
            if self.custom_indicators is None:
                self.custom_indicators = []
            else:
                seen_types: set[str] = set()
                deduped_specs: list[IndicatorSpec] = []
                for spec in self.custom_indicators:
                    if spec.type in seen_types:
                        continue
                    seen_types.add(spec.type)
                    deduped_specs.append(spec)
                self.custom_indicators = deduped_specs[:MAX_ANALYSIS_CUSTOM_INDICATORS]
        else:
            if self.indicator_preset is None:
                self.indicator_preset = "balanced"
            self.custom_indicators = None
        if self.workflow.includes_position and self.position_inputs is None:
            raise ValueError("position workflow requires position_inputs")
        if not self.workflow.includes_position and self.position_inputs is not None:
            raise ValueError("position_inputs requires the position workflow step")
        self.objective_timeframe = _normalize_objective_timeframe(
            self.timeframe, self.objective_timeframe
        )
        if not self.reference_timeframes:
            inferred = _REFERENCE_TIMEFRAME_MAP.get(self.timeframe, [])
            self.reference_timeframes = [
                cast(AnalysisTimeframe, item) for item in inferred if item != self.timeframe
            ]
            return self

        deduped: list[AnalysisTimeframe] = []
        for item in self.reference_timeframes:
            if item == self.timeframe or item in deduped:
                continue
            deduped.append(item)
        self.reference_timeframes = deduped
        return self

    def effective_indicators(self) -> list[IndicatorSpec]:
        """返回本次分析实际生效的指标规格列表（流派预设或独立自定义方案，支持空数组纯裸 K）。"""
        if self.indicator_mode == "custom":
            return list(self.custom_indicators or [])
        return list(resolve_preset_indicator_specs(self.indicator_preset or "balanced"))


def _normalize_objective_timeframe(
    timeframe: AnalysisTimeframe,
    objective: AnalysisTimeframe | None,
) -> AnalysisTimeframe | None:
    """目标周期：缺省取默认表；显式给出时必须严格高于分析周期。

    允许目标周期同时出现在 `reference_timeframes` 里：那是用户自己选了它做参考，
    与"它是 TP2 的来源"是两件事。不把它自动塞进参考集，也不改参考集的对齐投票。
    """
    if objective is None:
        default = _OBJECTIVE_TIMEFRAME_MAP.get(timeframe)
        return cast(AnalysisTimeframe | None, default)
    if _TIMEFRAME_RANK[objective] <= _TIMEFRAME_RANK[timeframe]:
        raise ValueError("objective_timeframe must be higher than timeframe")
    return objective


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    symbol: str
    output_language: OutputLanguage = "zh-CN"
    status: TaskStatus
    workflow_snapshot: WorkflowConfig
    active_stage: str | None = None
    stage_progress: StageProgress = Field(default_factory=StageProgress)
    error: str | None = None
    report_id: str | None = None
    created_at: datetime
    updated_at: datetime
    queued_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    cancel_requested_at: datetime | None = None
    restart_count: int = 0
    queue_position: int | None = None
    queue_capacity: int = 1
    estimated_wait_seconds: int | None = None
    risk_per_trade: Decimal | None = Field(default=None, gt=0, le=100)

    @field_validator("risk_per_trade")
    @classmethod
    def validate_task_risk_per_trade(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        if not value.is_finite():
            raise ValueError("risk_per_trade must be a finite decimal within (0, 100]")
        return value


class TaskCreateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    output_language: OutputLanguage = "zh-CN"
    status: TaskStatus
    workflow_snapshot: WorkflowConfig
