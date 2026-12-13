from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from prophex_gateway.localization import OutputLanguage
from prophex_gateway.models._validators import output_language_validator
from prophex_gateway.models.report_outcome import ReportOutcomeStatus
from prophex_gateway.models.reports import (
    ExecutionPlan,
    ExecutionPlans,
    PartialReason,
    PlanMap,
    PlanRulingState,
    PositionResult,
    ReportContentScope,
    ReportDigest,
    ReportStatus,
    ReportSummary,
    SegmentContext,
    StructuredLevels,
    TimeframeAlignment,
    TradeBias,
)
from prophex_gateway.models.research import StrategicAnchorCard
from prophex_gateway.models.tasks import PositionInputs, TaskCreateRequest
from prophex_gateway.models.technical import (
    DerivativeMarketContext,
    FormingBarContext,
    MarketAnalysisSnapshot,
    SentimentDirection,
    SentimentStates,
    TechnicalFacts,
)

PersonaType = Literal[
    "Technical", "Sentiment", "Long", "Short", "Judge", "FinalReporter", "Evaluator"
]
#: 成品报告的唯一读者：编排层只给这两格填 `final_report_*` 槽位，
#: `final_report` 层也只对它们可见（`prompt_builder.persona_layers`）。
FINAL_REPORT_PERSONAS: frozenset[str] = frozenset({"FinalReporter", "Evaluator"})

# 评估块的词表：字段与 `deterministic/assessments.py` 的 `cast(...)` 共用这些名字，
# 内联与抄写各一份会让两处静默漂移。
BiasDirection = Literal["bullish", "bearish", "neutral"]
VolumeConfirmation = Literal["confirmed", "unconfirmed", "mixed", "unavailable"]
VolatilityRegime = Literal["compressed", "normal", "expanded", "unknown"]
BreakoutValidity = Literal[
    "confirmed_breakout", "confirmed_breakdown", "attempt_only", "range_bound", "unclear"
]
DataQuality = Literal["high", "medium", "low"]
PriceOiState = Literal[
    "new_longs", "new_shorts", "short_covering", "long_liquidation", "mixed", "insufficient"
]
CrowdingRisk = Literal["high", "low", "unknown"]
FlowConfirmation = Literal["confirmed_buying", "confirmed_selling", "mixed", "unavailable"]

# 关键角色失败直接终止整次任务；前序分析与辩论角色允许降级继续。
FAILURE_CRITICAL_PERSONAS: frozenset[str] = frozenset({"FinalReporter", "Evaluator"})

# 上游摘要可见面：FinalReporter 直读全部五方一手结论，Evaluator 在过滤函数里特例可见全量。
_VISIBLE_PRIOR_PERSONAS: dict[str, frozenset[str]] = {
    "FinalReporter": frozenset({"Technical", "Sentiment", "Long", "Short", "Judge"}),
    "Judge": frozenset({"Long", "Short", "Technical", "Sentiment"}),
    "Long": frozenset({"Technical", "Sentiment", "Short"}),
    "Short": frozenset({"Technical", "Sentiment", "Long"}),
    "Sentiment": frozenset(),
    "Technical": frozenset(),
}


class PersonaKeyPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    point: str
    evidence: str
    weight: float | None = None


class PersonaPopAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: TradeBias
    confidence: float
    key_points: list[PersonaKeyPoint] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    #: 模型声明自己实际使用过的画布资产；台账用它与 evidence 里的 asset_id 扫描合并。
    #: 旧 POP 没有这个字段 → 空列表，不把“没声明”读成“没用”。
    cited_asset_ids: list[str] = Field(default_factory=list)


class EvaluatorIssue(BaseModel):
    """: Evaluator 产出的质量问题，含位置定位与分类。"""

    model_config = ConfigDict(extra="forbid")

    location: str  # e.g. "Technical.sections[1]"
    severity: Literal["error", "warning", "info"] = "warning"
    detail: str = ""
    issue_type: str | None = None  # "unauthorized_reference" / "evidence_untraceable" / None


class PersonaPop(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona: PersonaType
    analysis: PersonaPopAnalysis
    summary_short: str | None = None
    data_gaps: list[str] = Field(default_factory=list)
    #: 四状态的判定值：只有 Sentiment 角色产出，由 `pop_normalizer` 做枚举校验
    #: 与证据交叉核对后随报告落库。其他角色恒 None。
    sentiment_states: SentimentStates | None = None
    generated_at: datetime
    winner: TradeBias | None = None
    reasoning: str | None = None
    #: Judge 必须显式点名的多头/空头唯一致命硬伤；其他角色恒 None。
    bull_fatal_flaw: str | None = None
    bear_fatal_flaw: str | None = None
    #: Judge 从 `execution_plans.candidates` 里选的 `plan_id`；其他角色恒 None。
    selected_plan: str | None = None
    data_sources_used: list[str] = Field(default_factory=list)
    consistency: float | None = None
    data_accuracy: float | None = None
    actionability: float | None = None
    overall_score: float | None = None
    is_passed: bool | None = None
    evaluation_summary: str | None = None
    issues: list[EvaluatorIssue] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    repair_suggestions: list[str] = Field(default_factory=list)


class PriorPersonaSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona: PersonaType
    analysis: PersonaPopAnalysis
    summary_short: str | None = None
    data_gaps: list[str] = Field(default_factory=list)
    #: 四状态的判定值：Sentiment 角色的结构化结论随上游摘要下发，其他角色恒 None。
    sentiment_states: SentimentStates | None = None
    #: Judge 的结构化裁决输出：随上游摘要传给 FinalReporter 与 Evaluator。
    winner: TradeBias | None = None
    selected_plan: str | None = None
    reasoning: str | None = None
    bull_fatal_flaw: str | None = None
    bear_fatal_flaw: str | None = None
    generated_at: datetime
    round: int = 1
    is_rebuttal: bool = False


class ReferenceCardSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: str
    confidence: str
    thesis: str


class ReferenceCardLevels(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observation_zone: str | None = None
    invalidation_level: str | None = None
    target_level: str | None = None
    entry_hint: str | None = None


class ReferenceCardTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str
    price: str
    source: str
    timeframe: str | None = None
    rr: str | None = None


class ReferenceCardPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str | None = None
    direction: str
    setup: str | None = None
    entry_zone: str | None = None
    entry_price_hint: str | None = None
    invalidation_level: str | None = None
    stop_loss: str | None = None
    selected_target: str | None = None
    #: 只有没有 `plan_map` 的旧报告才用这条平铺目标梯；有 map 时目标住 `plan_map`。
    targets: list[str] = Field(default_factory=list)
    rr: str | None = None
    grade: str | None = None
    status: str | None = None
    trigger_price: str | None = None
    trigger_state: str | None = None
    watch_only_reason: str | None = None


class ReferenceCardPlanMap(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    direction: str
    management_timeframe: str
    objective_timeframe: str | None = None
    alignment: str
    targets: list[ReferenceCardTarget] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ReferenceCardIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: str
    severity: str
    location: str | None = None
    detail: str


class ReferenceCardDataQuality(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    completeness: float | None = None
    missing_sources: list[str] = Field(default_factory=list)


class ReferenceCardQuality(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: 生产里的 `quality_score.overall` 是 0–100 的整数，不是 0–1 的小数。
    score: int | None = None
    dimensions: dict[str, int] = Field(default_factory=dict)
    data_quality: ReferenceCardDataQuality | None = None
    issues: list[ReferenceCardIssue] = Field(default_factory=list)


class ReferenceCardTruncation(BaseModel):
    """卡片截断了什么：数量是被省略的条数，布尔是发生过截断。"""

    model_config = ConfigDict(extra="forbid")

    thesis: bool = False
    quality_issues: int = 0
    issue_detail: bool = False
    missing_sources: int = 0
    degraded_stages: int = 0
    plan_notes: int = 0
    plan_targets: int = 0
    watch_only_reason: bool = False


class ReferenceCardPlanOutcome(BaseModel):
    """被引用报告选定方案的事后确定性 K 线回放核验摘要。"""

    model_config = ConfigDict(extra="forbid")

    status: ReportOutcomeStatus
    timeframe: str | None = None
    direction: str | None = None
    setup: str | None = None
    bars_evaluated: int = 0
    invalidation_before_entry: bool = False
    tp1_reached: bool = False
    entry_triggered_at: datetime | None = None
    resolved_at: datetime | None = None
    realized_r: str | None = None
    unrealized_r: str | None = None
    mfe_r: str | None = None
    mae_r: str | None = None
    note_code: str | None = None


class HistoricalReferenceCard(BaseModel):
    """C 引用 B 时唯一能读到的 B 投影。

    只从 B 自己的字段构造：不读 `B.reference`、不读 `B.digest.historical_comparison_summary`，
    不带 `reference_edge`。`thesis` 与列表字段均有上限，截断由 `truncated` 标注。
    """

    model_config = ConfigDict(extra="forbid")

    report_id: str
    symbol: str
    output_language: OutputLanguage = "zh-CN"
    generated_at: datetime
    status: ReportStatus
    content_scope: ReportContentScope | None = None
    partial_reason: PartialReason | None = None
    failed_stage: str | None = None
    degraded_stages: list[str] = Field(default_factory=list)
    summary: ReferenceCardSummary | None = None
    structured_levels: ReferenceCardLevels | None = None
    ruling_state: PlanRulingState | None = None
    selected_plan: ReferenceCardPlan | None = None
    plan_map: ReferenceCardPlanMap | None = None
    resting_plan: ReferenceCardPlan | None = None
    resting_plan_map: ReferenceCardPlanMap | None = None
    prior_plan_outcome: ReferenceCardPlanOutcome | None = None
    quality: ReferenceCardQuality | None = None
    truncated: ReferenceCardTruncation = Field(default_factory=ReferenceCardTruncation)


class SentimentFactsPlaceholder(BaseModel):
    # NOTE: Many fields here overlap with DerivativeMarketContext (funding_rate,
    # open_interest, global_long_short_ratio, taker_buy_sell_ratio, mark_price,
    # index_price, premium_index, sentiment_direction, etc.). This class also
    # shares structural overlap with PromptBuildRequest / PromptBuildResult /
    # AnalysisExecutionContext. Future refactoring should consider using composition
    # (e.g. a market_snapshot: MarketAnalysisSnapshot | None field) instead of
    # duplicating all fields.
    #
    # 四状态（leverage_regime/crowding_state/positioning_state/flow_state）与主周期
    # 窗口三率不在这里：前者由 Sentiment 角色**输出**（`PersonaPop.sentiment_states`），
    # 网关不再持恒 unknown 的占位；后者是主周期尺度的事实，由 market_facts 的
    # price_action/volume_profile 承载，混进跨周期情绪块是尺度错置。
    available: bool = False
    source: Literal["snapshot", "derivatives_context", "placeholder"] = "placeholder"
    timeframe: str | None = None
    funding_rate: str | None = None
    open_interest: str | None = None
    funding_rate_previous: str | None = None
    open_interest_previous: str | None = None
    open_interest_change_pct: str | None = None
    global_long_short_ratio: str | None = None
    global_long_short_ratio_previous: str | None = None
    top_trader_long_short_account_ratio: str | None = None
    top_trader_long_short_position_ratio: str | None = None
    taker_buy_sell_ratio: str | None = None
    mark_price: str | None = None
    index_price: str | None = None
    premium_index: str | None = None
    quote_volume_24h: str | None = None
    trade_count_24h: str | None = None
    funding_rate_change_bps: str | None = None
    global_long_short_ratio_change_pct: str | None = None
    taker_buy_sell_ratio_change_pct: str | None = None
    funding_window_mean: str | None = None
    open_interest_window_mean: str | None = None
    global_long_short_ratio_window_mean: str | None = None
    taker_buy_sell_ratio_window_mean: str | None = None
    sentiment_direction: str | None = None
    # 拥挤组：都已住在 `DerivativeMarketContext` 上，这里是把它们收进情绪附录那张扁平事实表。
    # `realized_vol_percentile` 是 1h×20 根滚动对数收益的**自身秩位**，不是当前分析周期的波动分位；
    # 缺失（None）= 没有可用的 1h 价格窗口，不是"波动很低"。
    realized_vol_percentile: str | None = None
    crowding_volatility_regime: str | None = None
    crowding_high_pct: str | None = None
    crowding_low_pct: str | None = None
    crowding_state: str | None = None
    sentiment_data_completeness: float | None = None
    evidence: list[str] = Field(default_factory=list)
    debug: dict[str, str] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class MarketBackgroundBlock(BaseModel):
    """一档客观背景：POC/VAH/VAL + 九条末根信号。

    `roles` 说明它为什么被带进这一份 prompt：分析主周期、分析参考周期，或某条图表资产
    所在的周期。同一周期只出现一次，多角色合并；`as_of` 是末根已收盘 K 的时间，不是计算墙钟。
    """

    timeframe: str
    roles: list[str] = Field(default_factory=list)
    as_of: str | None = None
    data_source: str = "live"
    levels: list[dict[str, Any]] = Field(default_factory=list)
    candle_signals: list[dict[str, Any]] = Field(default_factory=list)


class MarketFactsBlock(BaseModel):
    """市场事实块：行情快照层与 K 线层的事实，以及按周期的**客观背景**。

    `live_price` 是按下分析那一刻冻结的实时价（与 `quote_volume_24h` 同源自 ticker）；
    末根已收盘收盘价不在这里——它只住技术评估层的 `trend_context.price`（参考价口径），
    同一事实只声明一次。资金费率/持仓量/标记价/指数价/溢价指数**也不在这块**（④）：
    它们的真实值住在 `derivatives_context` 层（全员接收）。

    `backgrounds`按周期放 POC/VAH/VAL 与九条末根信号：它们是**市场事实**，不是画布上的
    动作、也不是候选。每个背景只属于它自己的 timeframe；分析主周期、参考周期与资产所在档各出现
    一次，不跨档冒充。
    """

    symbol: str
    timeframe: str
    #: 按下分析那一刻冻结的实时价（最新成交价）；None = 行情源没给出实时价。
    live_price: str | None = None
    #: `live_price` 的价格时刻（流事件或 REST 快照刷新那一刻），不是取数墙钟。
    live_price_at: datetime | None = None
    quote_volume_24h: str | None = None
    trade_count_24h: str | None = None
    # === New fact-context fields ===
    price_action: dict[str, Any] | None = None
    volume_profile: dict[str, Any] | None = None
    #: 按周期的客观背景：POC/VAH/VAL + 九条末根信号，每档一条。
    backgrounds: list[MarketBackgroundBlock] = Field(default_factory=list)
    #: 主周期确定性图表识别出的高置信度形态、趋势通道与价格带共振摘要（纯系统客观扫描，非手绘画布资产）。
    recognized_structures: list[dict[str, Any]] = Field(default_factory=list)
    #: 当前未收盘形成中 K 线的只读盘中旁轨与异动预警（严禁替代已收盘结构/指标）。
    forming_bar_context: FormingBarContext | None = None


class TechnicalFactsPromptBlock(BaseModel):
    """技术附录层的内容：客观价格结构底座 + 激活指标读数 + 同源常规背离。

    `extra="ignore"` 与默认值使旧版报告输入快照在读取时保持兼容。
    """

    model_config = ConfigDict(extra="ignore")

    price_structure: dict[str, Any] = Field(default_factory=dict)
    multi_window_structure: list[dict[str, Any]] = Field(default_factory=list)
    indicator_readings: list[dict[str, Any]] = Field(default_factory=list)
    divergence_readings: list[dict[str, Any]] = Field(default_factory=list)


class AssessmentKeyLevels(BaseModel):
    model_config = ConfigDict(extra="forbid")

    support_zone: str | None = None
    resistance_zone: str | None = None
    observation_zone: str | None = None
    invalidation_level: str | None = None
    target_level: str | None = None
    entry_hint: str | None = None


class TechnicalAssessmentBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trend_bias: BiasDirection
    structure_state: str
    momentum_bias: BiasDirection
    volume_confirmation: VolumeConfirmation
    volatility_regime: VolatilityRegime
    breakout_validity: BreakoutValidity
    #: 多周期读数：高周期背景与低周期时机分两侧，各自带 score 与逐档明细。
    timeframe_alignment: TimeframeAlignment = Field(default_factory=TimeframeAlignment)
    key_levels: AssessmentKeyLevels = Field(default_factory=AssessmentKeyLevels)
    contradictions: list[str] = Field(default_factory=list)
    data_quality: DataQuality
    system_observations: list[str] = Field(default_factory=list)
    # === New fact-context fields (dual-output compatibility) ===
    trend_context: dict[str, Any] | None = None
    data_profile: dict[str, Any] | None = None
    multi_window_structure_summary: list[dict[str, Any]] | None = None


class SentimentAssessmentBlock(BaseModel):
    sentiment_bias: SentimentDirection
    price_oi_state: PriceOiState
    #: 拥挤按**两侧各一格**（用户裁定"两格并列"）：同一个全市场多空比自分位，
    #: `crowding_longs_risk` 看多头拥挤（p ≥ 95）、`crowding_shorts_risk` 看空头拥挤（p ≤ 5），
    #: 缺席 `unknown`。两格分侧，而不是一档 `crowding_risk`（high/low/unknown）：
    #: 一档会把 **p≤5 与 p=50 同报 low**，而判据（`market_sentiment`）认 `crowded_shorts`。
    #: 评级按计划方向取对应那一格（多头计划怕多头拥挤、空头计划怕空头拥挤）。
    crowding_longs_risk: CrowdingRisk
    crowding_shorts_risk: CrowdingRisk
    flow_confirmation: FlowConfirmation
    data_quality: DataQuality
    warnings: list[str] = Field(default_factory=list)
    # === New fact-context fields (dual-output compatibility) ===
    sentiment_context: dict[str, Any] | None = None
    data_profile: dict[str, Any] | None = None


class DeterministicAnalysisBundle(BaseModel):
    model_config = ConfigDict(extra="forbid")

    technical_assessment: TechnicalAssessmentBlock
    sentiment_assessment: SentimentAssessmentBlock
    structured_levels: StructuredLevels = Field(default_factory=StructuredLevels)
    execution_plans: ExecutionPlans = Field(default_factory=ExecutionPlans)
    #: 箱体结构：箱体/位置/离开箱体/参考周期位置；没有结构窗口时为 None。
    segment_context: SegmentContext | None = None


class PostJudgeRulingBlock(BaseModel):
    """Judge 终审落槌后的增量定型块（仅置于 FinalReporter / Evaluator 动态尾缀，避免篡改共享缓存前缀）。"""

    model_config = ConfigDict(extra="forbid")

    ruling_state: PlanRulingState
    selected_direction: TradeBias
    selected_plan: str | None = None
    long_plan: ExecutionPlan | None = None
    short_plan: ExecutionPlan | None = None
    plan_map: PlanMap | None = None
    resting_plan_id: str | None = None
    resting_plan: ExecutionPlan | None = None
    resting_plan_map: PlanMap | None = None
    structured_levels: StructuredLevels
    ruling_contradictions: list[str] = Field(default_factory=list)


class SharedPromptInputs(BaseModel):
    """一次分析只装配一次的五条共享输入（全程不可变，供所有角色共享 DeepSeek KV 缓存前缀）。"""

    model_config = ConfigDict(extra="forbid")

    market_facts: MarketFactsBlock
    technical_facts: TechnicalFactsPromptBlock
    reference_timeframe_summaries: list[dict[str, Any]] = Field(default_factory=list)
    deterministic_analysis: DeterministicAnalysisBundle
    sentiment_facts: SentimentFactsPlaceholder
    _json_cache: dict[tuple[str, str], str] = PrivateAttr(default_factory=dict)

    def cached_json(self, key: str, language: str, builder: Callable[[], Any]) -> str:
        cache_key = (key, language)
        hit = self._json_cache.get(cache_key)
        if hit is not None:
            return hit
        rendered = json.dumps(builder(), ensure_ascii=False, separators=(",", ":"))
        self._json_cache[cache_key] = rendered
        return rendered


class PromptBuildRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona: PersonaType
    output_language: OutputLanguage = "zh-CN"
    task: TaskCreateRequest
    snapshot: MarketAnalysisSnapshot
    technical_facts: TechnicalFacts
    deterministic_analysis: DeterministicAnalysisBundle
    derivatives_context: DerivativeMarketContext
    reference_snapshots: list[MarketAnalysisSnapshot] = Field(default_factory=list)
    reference_technical_facts: list[TechnicalFacts] = Field(default_factory=list)
    prior_persona_summaries: list[PriorPersonaSummary] = Field(default_factory=list)
    reference_card: HistoricalReferenceCard | None = None
    final_report_summary: ReportSummary | None = None
    final_report_digest: ReportDigest | None = None
    final_report_structured_levels: StructuredLevels | None = None
    final_position_result: PositionResult | None = None
    market_regime_summary: dict[str, Any] | None = None
    cross_persona_alerts: list[str] | None = None
    # 图上的人工资产，已按 `services/prompt_builder/canvas_context.py` 定形；一次分析只读一次库。
    chart_content: list[dict[str, Any]] = Field(default_factory=list)
    fibonacci_readouts: list[dict[str, Any]] = Field(default_factory=list)
    geometry_readouts: list[dict[str, Any]] = Field(default_factory=list)
    backgrounds: list[MarketBackgroundBlock] = Field(default_factory=list)
    recognized_structures: list[dict[str, Any]] = Field(default_factory=list)
    shared_inputs: SharedPromptInputs | None = Field(default=None, exclude=True, repr=False)
    post_judge_ruling: PostJudgeRulingBlock | None = None
    strategic_anchor: StrategicAnchorCard | None = None
    trading_style_template: str | None = None
    user_instruction: str | None = None
    # 本次分析使用的单笔风险（有效值：本次覆盖或设置默认），FinalReporter 仓位参数层读取它。
    risk_per_trade: str | None = None

    _normalize_output_language = output_language_validator()


class PromptBuildResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    persona: PersonaType
    output_language: OutputLanguage = "zh-CN"
    market_facts: MarketFactsBlock
    deterministic_analysis: DeterministicAnalysisBundle
    derivatives_context: DerivativeMarketContext | None = None
    technical_facts: TechnicalFactsPromptBlock | None = None
    sentiment_facts: SentimentFactsPlaceholder | None = None
    reference_timeframe_summaries: list[dict[str, Any]] = Field(default_factory=list)
    prior_persona_summaries: list[PriorPersonaSummary] = Field(default_factory=list)
    reference_card: HistoricalReferenceCard | None = None
    position_inputs: PositionInputs | None = None
    final_report_summary: ReportSummary | None = None
    final_report_digest: ReportDigest | None = None
    final_report_structured_levels: StructuredLevels | None = None
    final_position_result: PositionResult | None = None
    post_judge_ruling: PostJudgeRulingBlock | None = None
    strategic_anchor: StrategicAnchorCard | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    market_regime_summary: dict[str, Any] | None = None
    cross_persona_alerts: list[str] | None = None
    full_prompt: str = ""

    _normalize_output_language = output_language_validator()


class PopValidationResult(BaseModel):
    """一次 POP 校验的产物：校验后的 `pop` + 一条附属结论 `degraded_reason`。

    曾有 `is_valid` / `degraded` / `warnings` 三个格子。前两个是同一个 `len(degraded_reasons)`
    的两种写法（`is_valid` 恒等于 `not degraded`），而**读这份结果的地方只读 `degraded_reason`**；
    `warnings` 没有任何构造方赋过值，永远空着。这些都不进提示词、不落库、不出接口
    （`orchestrator` 那一片只按属性读 `validation.pop` 与 `degraded_reason`），
    留着只是让"这次校验有没有问题"看起来有两种口径。
    `quality_issues` 同样已经不存在：它的生产者要求 `persona_results`，而唯一的 `validate(` 调用点
    从不交这个参数，于是它恒为空表且零读者。报告上那个 `quality_issues` 是另一条路径
    （`report_quality_issues.build_quality_issues`，取 Evaluator 自己 POP 的 `issues`）。
    """

    pop: PersonaPop
    degraded_reason: str | None = None


class AnalysisExecutionContext(BaseModel):
    task: TaskCreateRequest
    symbol: str
    output_language: OutputLanguage = "zh-CN"
    snapshot: MarketAnalysisSnapshot
    technical_facts: TechnicalFacts
    deterministic_analysis: DeterministicAnalysisBundle
    derivatives_context: DerivativeMarketContext
    reference_snapshots: list[MarketAnalysisSnapshot] = Field(default_factory=list)
    reference_technical_facts: list[TechnicalFacts] = Field(default_factory=list)
    #: 目标周期：TP2 的那一档快照与事实。它**不参与**参考周期的对齐投票；
    #: 取不到时保持 `None`，由目标地图记一条"目标周期数据不可用"，不让整次分析失败。
    objective_snapshot: MarketAnalysisSnapshot | None = None
    objective_technical_facts: TechnicalFacts | None = None
    prior_persona_summaries: list[PriorPersonaSummary] = Field(default_factory=list)
    reference_card: HistoricalReferenceCard | None = None
    # 终稿报告**成品**：终稿阶段跑完之后由编排层填进来，随提示词交给 Evaluator。
    # 评估器被授权引用的就是这组槽位，它们必须装着成品而不是恒为 None 的空槽——
    # 空槽会让它每轮都报"四项均为 null"，真正该被审计的成品反而看不到。
    final_report_summary: ReportSummary | None = None
    final_report_digest: ReportDigest | None = None
    final_report_structured_levels: StructuredLevels | None = None
    final_position_result: PositionResult | None = None
    market_regime_summary: dict[str, Any] | None = None
    # 分析开始那一刻读到的人工资产，跨全部 persona 共享同一份（不重读库）。
    chart_content: list[dict[str, Any]] = Field(default_factory=list)
    # 同上：基准价来自这一次快照的末根已收盘，所以各 persona 看见的"离最近档多远"必须是同一个数。
    fibonacci_readouts: list[dict[str, Any]] = Field(default_factory=list)
    # 同上：线族 readout 也在这一次快照的 as_of 上算一次，所有 persona 共享。
    geometry_readouts: list[dict[str, Any]] = Field(default_factory=list)
    # 同上：位族与末根信号是"这一次分析的窗口算出来的读数"，每个 persona 必须看见同一份；
    # 按周期分背景，避免把 1h 的 POC 说成 1d 的。
    backgrounds: list[MarketBackgroundBlock] = Field(default_factory=list)
    recognized_structures: list[dict[str, Any]] = Field(default_factory=list)
    # 本次分析使用的单笔风险（有效值：本次覆盖或设置默认）；仓位阶段与 FinalReporter 读同一份。
    risk_per_trade: str | None = None
    # 一次分析共享的五条输入：首个 persona 提示词时懒加载，全程不可变以稳定命中 DeepSeek KV 缓存前缀。
    prompt_input_bundle: SharedPromptInputs | None = Field(default=None, exclude=True, repr=False)
    # Judge 裁决后的定型增量块：独立下发至 FinalReporter/Evaluator 尾缀，不回改共享前缀。
    post_judge_ruling: PostJudgeRulingBlock | None = None
    # 生效中的战略基线卡（按角色权限隔离投影：Long/Short 仅看无偏边界，Judge/FinalReporter/Evaluator 看完整战略卡）。
    strategic_anchor: StrategicAnchorCard | None = None
    # 本次分析启动瞬间若刚触线自动失效，记录失效原因供溯源展示。
    strategic_anchor_invalidated_reason: str | None = None

    _normalize_output_language = output_language_validator()


class PersonaExecutionResult(BaseModel):
    persona: PersonaType
    prompt: PromptBuildResult
    validation: PopValidationResult
    runtime_degraded_reason: str | None = None
    raw_provider_output: str | None = None
    normalized_payload: dict[str, Any] = Field(default_factory=dict)
    retry_attempt: int = 0
    correction_hints: list[str] = Field(default_factory=list)
