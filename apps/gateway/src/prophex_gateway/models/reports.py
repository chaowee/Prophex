from __future__ import annotations

import contextlib
from datetime import datetime, timezone
from typing import Final, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)

from prophex_gateway.localization import (
    OutputLanguage,
    normalize_output_language,
)
from prophex_gateway.models._validators import output_language_validator
from prophex_gateway.models.report_provenance import ReportInputProvenance
from prophex_gateway.models.research import ReportUserDecision, ReportUserDecisionStatus
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    SentimentStates,
)

ReportStatus = Literal["completed", "partial", "cancelled"]

#: 「部分结果」的原因。三个取值各自能说一句话：
#: `stage_failed` 是流程中断（配 `failed_stage` 说哪个阶段）、
#: `evaluator_not_passed` 是质量审计没有判定通过、`cancelled` 是这次分析被取消。
#: 为 `None` 的两种情形都真实存在：载荷未记录原因，
#: 以及流程中途保存的检查点（FinalReporter 之后先存一版 partial，稍后被终态覆盖）——
#: 两种情形页面都只说「部分结果」，不许把"不知道"补成某个原因。
PartialReason = Literal["stage_failed", "evaluator_not_passed", "cancelled"]
#: 报告内容的来源边界：`current_only` = summary/thesis/digest 按 FinalReporter 契约
#: 只写本次分析；`None` = 没有终稿，未知。它是契约标记，不是硬保证。
ReportContentScope = Literal["current_only"]
CURRENT_ONLY_CONTENT_SCOPE: Final[ReportContentScope] = "current_only"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ReportSummary(BaseModel):
    direction: str
    confidence: str
    thesis: str
    primary_timeframe: str | None = None
    reference_timeframes: list[str] = Field(default_factory=list)


class StructuredLevels(BaseModel):
    observation_zone: str | None = None
    invalidation_level: str | None = None
    target_level: str | None = None
    entry_hint: str | None = None
    # === New basis/role annotations (dual-output compatibility) ===
    observation_zone_basis: str | None = None
    observation_zone_role: str | None = None
    invalidation_level_basis: str | None = None
    invalidation_level_role: str | None = None
    target_level_basis: str | None = None
    target_level_role: str | None = None
    entry_hint_basis: str | None = None
    entry_hint_role: str | None = None


#: 可执行方向：方案只写多空两侧，"观望"不是可执行方向。
TradeSide = Literal["long", "short"]
#: 倾向/结论方向：多、空、中性。方案选择、头寸建议与角色结论共用这一组词。
TradeBias = Literal["long", "short", "neutral"]
TRADE_SIDES: Final[frozenset[str]] = frozenset(get_args(TradeSide))
TRADE_BIASES: Final[frozenset[str]] = frozenset(get_args(TradeBias))

ExecutionPlanStatus = Literal["actionable", "watch_only"]
ExecutionPlanGrade = Literal["A", "B", "C", "watch"]
#: 方案类型：区间回踩 / 趋势承接 / 突破回抽 / 失败反转 / 画布锚定。
#: 它决定"目标取近端还是宽端"，也决定报告里这张单该叫什么。
PlanSetup = Literal[
    "range_reversion",
    "trend_continuation",
    "breakout_retest",
    "failure_reversal",
    "canvas_level",
]
#: 条件单：只有 triggered 才算确认成交；没有快照时 trigger_state=None 也算未触发。
CONDITIONAL_PLAN_SETUPS: Final[frozenset[str]] = frozenset({"breakout_retest", "failure_reversal"})
#: 条件单（突破回抽 / 失败反转）从最近 K 线读出的状态。
#: `None` 不是这里的一档：它表示"这次没有评估"（没有快照），与"评估过、在等待"不是同一件事。
PlanTriggerState = Literal["waiting", "triggered", "failed", "missed", "awaiting_retest"]
#: 按分析开始时冻结现价与未收盘 K 线极值复核方案的状态（主观交易工作台风控护栏）。
PlanCurrentPricingState = Literal[
    "ok",
    "outside_risk_band",
    "target_reached",
    "stop_breached",
    "intrabar_stop_breached",
    "stop_too_close",
]
#: 目标来源：宽结构 / 参考周期 / 箱体量度 / 整数关 / 区间结构 / 画布资产。
#: `wide_targets.TargetSource` 是前四类；管理周期的结构目标（区间/趋势的 TP1、失败反转的
#: 对侧边）用 `range_structure`，用户手绘资产给出的目标用 `canvas_asset`。
PlanTargetSource = Literal[
    "wide_structure",
    "reference_timeframe",
    "measured_move",
    "recognized_structure",
    "round_number",
    "range_structure",
    "canvas_asset",
]
#: 目标角色：第一止盈 / 第二止盈 / 延伸目标。角色由结构与目标周期确定，
#: 不预设分批比例——每一档各自带自己的 RR，怎么分批由交易者决定。
PlanTargetRole = Literal["tp1", "tp2", "runner"]
#: 管理周期与目标周期的方向关系：一致 / 相反 / 未评估。
#: 相反不是硬门槛：TP2 照给，报告标注冲突。
PlanMapAlignment = Literal["aligned", "conflicted", "unknown"]
#: 终审对执行方案的三态裁决：已选定可执行方案 / 右侧挂单观察预案 / 纯观望待命。
PlanRulingState = Literal["actionable_selected", "resting_watch", "standby"]
#: 空间价位尺的身份标签。同一价位可叠加多个身份（如识别支阻位与手绘水平线共振）。
PriceLadderRole = Literal[
    "live_price",
    "plan_entry",
    "plan_stop",
    "plan_tp1",
    "plan_tp2",
    "plan_runner",
    "observation_zone",
    "invalidation",
    "poc_wall",
    "hvn_band",
    "box_upper",
    "box_lower",
    "recognized_sr",
    "canvas_level",
]


class PriceLadderItem(BaseModel):
    """空间价位尺中的一档：按价格降序排列的结构锚点与现价偏离度。"""

    model_config = ConfigDict(extra="forbid")

    price: str
    range_text: str | None = None
    roles: list[PriceLadderRole] = Field(min_length=1)
    label_hint: str | None = None
    distance_pct: float | None = None
    side: Literal["above", "at", "below"] = "at"


class PlanTargetRef(BaseModel):
    """目标阶梯里的一档：价格 + 它为什么在这里。"""

    model_config = ConfigDict(extra="forbid")

    price: str
    source: PlanTargetSource
    timeframe: str | None = None
    note: str | None = None


class ExecutionPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: TradeSide
    #: 稳定身份：Judge 从这里选方案，报告/测试按它引用；旧报告没有，默认 None。
    plan_id: str | None = None
    setup: PlanSetup | None = None
    entry_zone: str | None = None
    entry_price_hint: str | None = None
    stop_loss: str | None = None
    invalidation_level: str | None = None
    targets: list[str] = Field(default_factory=list)
    #: 与 `targets` 逐档对齐的来源；旧报告没有，默认为空。
    target_refs: list[PlanTargetRef] = Field(default_factory=list)
    #: 系统按结构角色选定的执行目标（TP1）。Judge 不再选目标；这一格由
    #: `plan_map.tp1` 写入，读取方仍按"执行目标"使用。旧报告里它可能来自旧版 Judge，
    #: 形状不变，照常读得出来。
    selected_target: str | None = None
    rr: str | None = None
    grade: ExecutionPlanGrade = "watch"
    status: ExecutionPlanStatus = "watch_only"
    #: 条件单的触发价与状态。非条件单、或这次没有快照可评估时两格都是 None。
    trigger_price: str | None = None
    trigger_state: PlanTriggerState | None = None
    #: 按**分析开始时冻结的实时价**（报告级 `live_price`）重算的同一组止损/目标。
    #: `rr`/`grade` 始终是参考价口径；现价取不到时这三格都是空，不拿参考价冒充现价。
    #: 旧报告没有这三格，读取时保持 `None`，界面回退到旧文案。
    current_price: str | None = None
    current_rr: str | None = None
    current_grade: ExecutionPlanGrade | None = None
    current_pricing_state: PlanCurrentPricingState | None = None
    rationale: str | None = None
    watch_only_reason: str | None = None


class PlanMapTarget(BaseModel):
    """目标地图里的一档：角色 + 结构价位 + 自己的 RR。

    `rr` 按同一入场/止损算，**不是**按某个预设比例加权后的组合盈亏比：每一档的赔率是
    那一档自己的，分批比例留给交易者。取不到正的风险/回报时 `rr` 为 `None`，不编 0；
    条件单尚未触发时也没有 `rr`——没有成交价，RR 无从谈起。
    """

    model_config = ConfigDict(extra="forbid")

    role: PlanTargetRole
    price: str
    source: PlanTargetSource
    timeframe: str | None = None
    rr: str | None = None
    note: str | None = None


class PlanMap(BaseModel):
    """选中方案的目标地图：TP1 / TP2 / runner 与周期关系。

    TP1 取管理周期的最近结构目标，TP2 取目标周期上严格越过 TP1 的最近结构目标，
    runner 取宽阶梯上更远的一档。`targets=[]` 表示这次没有可用的结构目标；`notes`
    说明缺哪一档、目标周期数据是否可用、周期是否反向，以及条件单是否还未确认成交。
    条件单未触发时只给结构价位，不给 RR；没有权重字段——分批不是系统替人定的事。
    """

    model_config = ConfigDict(extra="forbid")

    plan_id: str
    direction: TradeSide
    management_timeframe: str
    objective_timeframe: str | None = None
    entry_price: str | None = None
    stop_loss: str | None = None
    targets: list[PlanMapTarget] = Field(default_factory=list)
    alignment: PlanMapAlignment = "unknown"
    notes: list[str] = Field(default_factory=list)

    def target_for(self, role: PlanTargetRole) -> PlanMapTarget | None:
        return next((item for item in self.targets if item.role == role), None)


class ExecutionPlans(BaseModel):
    model_config = ConfigDict(extra="forbid")

    long_plan: ExecutionPlan | None = None
    short_plan: ExecutionPlan | None = None
    selected_direction: TradeBias = "neutral"
    ruling_state: PlanRulingState = "standby"
    #: 完整的候选菜单：Judge 只能从这些 `plan_id` 里选。
    candidates: list[ExecutionPlan] = Field(default_factory=list)
    #: Judge 选中的激活候选 id；None 表示无立即执行方案。
    selected_plan: str | None = None
    #: 选中方案的目标角色地图。
    plan_map: PlanMap | None = None
    #: 终审置空或条件待触发时保留的右侧挂单观察预案 id、重算副本与目标地图，与激活方案严格分离。
    resting_plan_id: str | None = None
    resting_plan: ExecutionPlan | None = None
    resting_plan_map: PlanMap | None = None


ReferenceAlignment = Literal["aligned_bullish", "aligned_bearish", "mixed", "insufficient"]
#: 参考周期相对分析周期的位置：更高档是背景，更低档是时机。
AlignmentSide = Literal["higher", "lower"]
EmaTopology = Literal["bullish", "bearish", "mixed"]
AlignmentVsMain = Literal["aligned", "divergent", "neutral"]


class AlignmentTimeframe(BaseModel):
    """一档参考周期在这条读数里的位置：自身的 EMA 排列 + 相对主周期同向与否。"""

    model_config = ConfigDict(extra="forbid")

    timeframe: str
    side: AlignmentSide
    ema_topology: EmaTopology
    alignment_vs_main: AlignmentVsMain


class AlignmentReading(BaseModel):
    """一侧参考周期的读数：它们自己一致吗（`alignment`），有几档与主周期同向（`score`）。

    两者回答的不是同一件事：三档全空头排列是 `aligned_bearish`（它们彼此一致），
    与主周期同不同向另看 `score` 和逐档明细。
    """

    model_config = ConfigDict(extra="forbid")

    alignment: ReferenceAlignment = "insufficient"
    score: float | None = None
    detail: list[AlignmentTimeframe] = Field(default_factory=list)


class TimeframeAlignment(BaseModel):
    """多周期读数：按分析周期切成"更高档背景"与"更低档时机"两侧。

    某一侧没有参考时该侧 `detail` 为空——"结构上没有"不是"读了但不足"，界面与提示词
    都不该把它当成一次读数。
    """

    model_config = ConfigDict(extra="forbid")

    higher: AlignmentReading = Field(default_factory=AlignmentReading)
    lower: AlignmentReading = Field(default_factory=AlignmentReading)


SegmentLocation = Literal["inside", "at_upper_edge", "at_lower_edge", "above", "below", "unknown"]
DepartureRetest = Literal["none", "held", "failed", "unknown"]


class SegmentBox(BaseModel):
    """当前箱体（20/50 根结构窗口）：上下沿、宽度与触碰次数。"""

    model_config = ConfigDict(extra="forbid")

    window: int
    lower: str | None = None
    upper: str | None = None
    width_atr: str | None = None
    touches: int | None = None


class SegmentDeparture(BaseModel):
    """最近一次离开箱体的突破：方向、根数、ATR 距离与回抽结果。"""

    model_config = ConfigDict(extra="forbid")

    direction: TradeSide
    bars: int
    atr_multiple: str | None = None
    extreme: str | None = None
    close_beyond: bool
    retest: DepartureRetest = "none"
    retest_bars: int | None = None


class ReferenceTimeframePosition(BaseModel):
    """参考周期的位置读数：它只回答"在那个周期的箱体哪一侧"。"""

    model_config = ConfigDict(extra="forbid")

    timeframe: str
    location: SegmentLocation


class VolumeZoneItem(BaseModel):
    """筹码分布特征带：高量密集簇（HVN）记录量占比，流动性真空带（LVN）记录相对密度比。"""

    model_config = ConfigDict(extra="forbid")

    range: str
    share_pct: float | None = None
    density_ratio: float | None = None


class SegmentContext(BaseModel):
    """箱体结构：箱体、位置、离开箱体、参考周期位置与同窗口筹码分布特征带。

    它是**机器读数**，不是结论：`None` 表示这次没有可用的结构窗口，`unknown` 表示
    有窗口但取不到价格；两者都不许被读成"在箱内"。
    """

    model_config = ConfigDict(extra="forbid")

    timeframe: str
    box: SegmentBox | None = None
    location: SegmentLocation = "unknown"
    departure: SegmentDeparture | None = None
    reference_positions: list[ReferenceTimeframePosition] = Field(default_factory=list)
    poc_wall_price: str | None = None
    vah_price: str | None = None
    val_price: str | None = None
    high_volume_zones: list[VolumeZoneItem] = Field(default_factory=list)
    low_volume_zones: list[VolumeZoneItem] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


REPORT_DIGEST_CHAPTER_KEYS: Final[tuple[str, ...]] = (
    "market_structure",
    "flow_and_positioning",
    "ic_verdict",
    "execution_and_risk",
)


class ReportDigest(BaseModel):
    """终稿报告的叙述正文：四章买方战术推演 + 一节历史对比。"""

    model_config = ConfigDict(extra="forbid")

    market_structure: list[str] | None = None
    flow_and_positioning: list[str] | None = None
    ic_verdict: list[str] | None = None
    execution_and_risk: list[str] | None = None
    historical_comparison_summary: str | None = None

    @field_validator(
        "market_structure",
        "flow_and_positioning",
        "ic_verdict",
        "execution_and_risk",
        mode="before",
    )
    @classmethod
    def _strings_to_points(cls, value: object) -> object:
        """裸字符串 → 单元素列表：模型偶发把一章写成段落时不让它整章报废。"""
        if isinstance(value, str):
            stripped = value.strip()
            return [stripped] if stripped else None
        return value


#: `ReportDigest` 认得的全部键：四章正文 + 一节历史对比。
#: `parse_report_digest` 用它把契约外多写的键收敛成可点名的丢弃，而不是整份报告报废。
_REPORT_DIGEST_KEYS = frozenset(ReportDigest.model_fields)

#: 正文某章"上游没有依据"的哨兵词：契约教模型写这一个词（两种语言同一份），
#: 前端按它念人话（`report-page-sections.tsx` 的 `UNCOVERED` 常量）——跨端由 `gate:contract` 钉住。
DIGEST_UNCOVERED_SENTINEL = "uncovered"


def parse_report_digest(
    value: object, language: str = "zh-CN"
) -> tuple[ReportDigest | None, list[str]]:
    """把模型给的 `report_digest` 收敛成 `(digest | None, 丢弃理由)`——**绝不抛**。"""
    if value is None:
        return None, []
    english = normalize_output_language(language) == "en-US"
    if not isinstance(value, dict):
        return None, ["not an object"] if english else ["不是一个对象"]
    reasons: list[str] = []
    kept: dict[str, object] = {}
    for key, item in value.items():
        if key in _REPORT_DIGEST_KEYS:
            kept[key] = item
        else:
            reasons.append(f"unrecognized extra key {key}" if english else f"多写的键 {key} 认不出")
    if not kept:
        return None, reasons
    with contextlib.suppress(ValidationError):
        return ReportDigest.model_validate(kept), reasons
    salvaged: dict[str, object] = {}
    for key, item in kept.items():
        try:
            ReportDigest.model_validate({key: item})
        except ValidationError:
            reasons.append(
                f"section {key} has an invalid shape" if english else f"第 {key} 节形状不合法"
            )
            continue
        salvaged[key] = item
    if not salvaged:
        return None, reasons
    return ReportDigest.model_validate(salvaged), reasons


SignalCategory = Literal["trend", "momentum", "structure", "volume", "sentiment"]
SignalDirection = Literal["bullish", "bearish", "neutral"]
SignalStrength = Literal["strong", "moderate", "weak"]


class SignalEvent(BaseModel):
    """One technical/sentiment signal in the current window, expressed as a candidate fact."""

    model_config = ConfigDict(extra="forbid")

    indicator: str
    category: SignalCategory
    direction: SignalDirection
    # `None` = 这一维没有算过。**不给默认值语义**：这里曾默认 `"moderate"`，于是"没算过"和
    # "算出来是中等"落成同一个结论（AGENTS §2 的占位值冒充结论）。
    strength: SignalStrength | None = None
    value: str | None = None
    basis: str
    timeframe: str


class PositionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bias: TradeBias
    entry_price_hint: str | None = None
    stop_loss_hint: str | None = None
    target_price_hint: str | None = None
    risk_per_unit: str | None = None
    rr: str | None = None
    watch_only_reason: str | None = None
    account_capital: str
    risk_per_trade: str
    max_loss_amount: str
    suggested_notional: str
    suggested_size: str
    summary: str


class QualityScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall: int = Field(ge=0, le=100, default=0)
    dimensions: dict[str, int] = Field(default_factory=dict)

    @field_validator("dimensions")
    @classmethod
    def _validate_dimensions_range(cls, value: dict[str, int]) -> dict[str, int]:
        # dimensions 值域约束 0-100，与 overall 一致
        for key, score in value.items():
            if not 0 <= score <= 100:
                raise ValueError(f"Quality dimension '{key}'={score} 超出 0-100 值域")
        return value


class QualityIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str
    severity: str
    detail: str
    # 问题位置定位（如 "Technical.sections[1]"），用于前端按角色内联展示
    location: str | None = None


#: 质量项 `location` 的槽位根名：装配层的确定性处置按这些名字写 location，
#: 前端 `report-quality-labels.ts` 的词表按同一批键把它们念成人话。
#: `gate-contract` 段 4 逐条对账：装配层写的每个名字都要在这里、且前端都认得出。
QUALITY_LOCATION_ROOTS: tuple[str, ...] = (
    "final_report",
    "summary",
    "digest",
    "structured_levels",
    "execution_plans",
)


class ReportDataQuality(BaseModel):
    """Public availability statement for the inputs used by a report."""

    status: Literal["complete", "partial", "unavailable"] = "unavailable"
    completeness: float | None = None
    missing_sources: list[str] = Field(default_factory=list)


class ReportReference(BaseModel):
    report_id: str
    comparison_summary: str | None = None


class PersonaViewPoint(BaseModel):
    point: str
    evidence: str | None = None


PERSONA_VIEW_ORDER: tuple[str, ...] = (
    "Technical",
    "Sentiment",
    "Long",
    "Short",
    "Judge",
)
"""报告 persona 视图与画布证据台账共用的角色顺序；FinalReporter/Evaluator 不在其中。"""


class PersonaView(BaseModel):
    """One persona's direction, confidence, key arguments and risks — the divergence view."""

    model_config = ConfigDict(extra="forbid")

    persona: str
    direction: str
    confidence: float | None = None
    summary_short: str | None = None
    key_points: list[PersonaViewPoint] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    #: 模型声明的画布资产引用；旧报告没有 → 空列表。
    cited_asset_ids: list[str] = Field(default_factory=list)
    #: Judge 角色的结构化裁决结论（胜出方、选中方案 id、裁决理由与多空致命硬伤）；非 Judge 或旧报告恒为 None。
    winner: TradeBias | None = None
    selected_plan: str | None = None
    reasoning: str | None = None
    bull_fatal_flaw: str | None = None
    bear_fatal_flaw: str | None = None


class AnalysisReport(BaseModel):
    model_config = ConfigDict(extra="ignore")

    report_id: str
    task_id: str
    symbol: str
    document_no: str | None = None
    status: ReportStatus
    output_language: OutputLanguage = "zh-CN"
    #: summary/thesis/facts 的来源边界。旧载荷没有这个字段 → None（未知），
    #: 不许把"不知道"读成 `current_only`。
    content_scope: ReportContentScope | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    # Public report content only. Deliberately excludes raw candles, provider output,
    # prompts and model configuration so reports remain concise and replay-safe.
    summary: ReportSummary | None = None
    digest: ReportDigest | None = None
    structured_levels: StructuredLevels | None = None
    price_ladder: list[PriceLadderItem] = Field(default_factory=list)
    signal_events: list[SignalEvent] = Field(default_factory=list)
    persona_views: list[PersonaView] = Field(default_factory=list)
    #: 四状态的判定值：Sentiment 角色的结构化结论，经 `pop_normalizer` 枚举校验
    #: 与证据交叉核对后随报告落库。`derivatives_context` 保持纯采集读数，判定不混进采集块。
    #: 带默认值：旧载荷缺它照旧读得出来。
    sentiment_states: SentimentStates | None = None
    execution_plans: ExecutionPlans | None = None
    #: 箱体结构：箱体/位置/离开箱体/参考周期位置。旧载荷缺它照旧读得出来。
    segment_context: SegmentContext | None = None
    #: 多周期读数：高周期背景与低周期时机分两侧。旧载荷缺它照旧读得出来。
    timeframe_alignment: TimeframeAlignment | None = None
    position_result: PositionResult | None = None
    quality_score: QualityScore | None = None
    quality_issues: list[QualityIssue] = Field(default_factory=list)
    data_quality: ReportDataQuality | None = None
    derivatives_context: DerivativeMarketContext | None = None
    reference: ReportReference | None = None
    # `legacy` 已退役：它由读路径注入、前后端都没有读者——零消费者的字段
    # 不再声明也不再生造。旧载荷带着这个键照旧读得出来（外层 `extra="ignore"`）。
    #: 「部分结果」的原因与失败阶段。两个字段都必须有默认值：旧载荷里没有它们，
    #: 而无默认值的必填字段会让那些报告整份读不出来（`report_service` 的校验会 404）。
    partial_reason: PartialReason | None = None
    #: 阶段 id 是英文常量（`evaluator` 这类），中文由前端映射——同一条纪律。
    failed_stage: str | None = None
    #: 这一次分析里被标降级的阶段。它们照样产出了内容，只是那些内容是降级结果
    #: ——页头据此说"结论可信度请按此打折"。带默认值：旧载荷缺它照旧读得出来。
    degraded_stages: list[str] = Field(default_factory=list)
    #: 这一次分析实际收到的输入与结构授权账。它回答"模型到底看到了什么"，
    #: 与正文论证分开；带默认值，旧载荷缺它照旧读得出来。
    provenance: ReportInputProvenance | None = None
    #: 按下分析那一刻冻结的实时价及其时刻（快照 `live_price`/`live_price_at` 的盖章）。
    #: 方案现价复核、质量账里的"现价"都以它为基准；取不到就是 None，不拿收盘价补位。
    #: 旧报告没有这两格，读取时保持 `None`。
    live_price: str | None = None
    live_price_at: datetime | None = None
    #: 同交易对相邻报告 id（按 updated_at DESC, report_id DESC 在读详情时实时解析，不随 payload_json 固化）。
    older_report_id: str | None = None
    newer_report_id: str | None = None
    #: 生效中战略基线卡摘要与战略-战术张力说明（旧报告缺席时为 None）。
    strategic_anchor_id: str | None = None
    strategic_anchor_title: str | None = None
    strategic_anchor_bias: str | None = None
    strategic_tension: str | None = None
    #: 用户主观决定印章（存独立表 `report_decisions`，读路径实时拼装，不污染 AI 不可变报告正文）。
    user_decision: ReportUserDecision | None = None

    _normalize_output_language = output_language_validator()


class ReportListItem(BaseModel):
    report_id: str
    task_id: str
    symbol: str
    document_no: str | None = None
    output_language: OutputLanguage = "zh-CN"
    status: ReportStatus
    created_at: datetime
    updated_at: datetime
    summary: ReportSummary | None = None
    data_quality: ReportDataQuality | None = None
    # `legacy` 已退役：同上——列表项也不再生造这个键。
    #: 这份报告承接的是哪一份（`report.reference.report_id`）；没有引用就是 `None`。
    #: 列表只给 id 与"引自谁"这件事——被引用报告的时间/状态是**它的**事实，由它自己那份/列表里那一条说。
    reference_report_id: str | None = None
    #: 系统选定执行方案的类型、参考价评级与终审三态裁决摘要。
    selected_plan_setup: PlanSetup | None = None
    selected_plan_grade: ExecutionPlanGrade | None = None
    ruling_state: PlanRulingState | None = None
    #: 用户在报告页打上的主观执行决定印章状态（列表读路径实时拼装，不改写 summary_json）。
    user_decision_status: ReportUserDecisionStatus | None = None

    _normalize_item_output_language = output_language_validator()


ReportDetailResponse = AnalysisReport


class ReportDeleteResponse(BaseModel):
    report_id: str
    deleted: bool = True
