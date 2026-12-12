"""战略研究、确定性物证、持仓推演与报告用户决定契约模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from prophex_gateway.localization import OutputLanguage

ResearchLensId = Literal[
    "panoramic_macro",
    "macro_regime",
    "structure_base_rate",
    "market_rotation",
    "report_review",
    "custom_deep_dive",
]
ResearchDocumentStatus = Literal["draft", "finalized"]
ResearchPulsePillar = Literal["macro", "structure", "analogs", "breadth"]
StrategicGuardrailStatus = Literal[
    "active",
    "inactive",
    "price_invalidated",
    "macro_invalidated",
    "expired",
]
ReportUserDecisionStatus = Literal["adopted", "adjusted", "skipped"]
MacroRegimeLabel = Literal[
    "crypto_independent",
    "equity_risk_sync",
    "gold_hedge_sync",
    "cross_asset_drain",
    "insufficient",
]
MacroPressureLabel = Literal["tailwind", "tightening", "credit_stress", "unknown"]
ResearchUpstreamSource = Literal["binance", "deribit", "fred", "yahoo"]
ResearchSourceHealth = Literal[
    "ok",
    "cached",
    "region_restricted",
    "rate_limited",
    "error",
    "never_synced",
]
AnalogPresetId = Literal[
    "extreme_oversold_volume",
    "extreme_overbought_volume",
    "deep_drawdown",
    "volatility_squeeze",
    "ma200_breakdown",
]
PositionActionKind = Literal["move_stop", "partial_take_profit", "scale_in"]
NarrativeVerificationStatus = Literal["confirmed", "divergent", "unverified"]
EvidenceAlertSeverity = Literal["info", "warning", "alert"]


class ReportUserDecision(BaseModel):
    """用户对历史分析报告的可选决定便签（与不可变报告本体物理分表）。"""

    model_config = ConfigDict(extra="forbid")

    report_id: str
    status: ReportUserDecisionStatus
    note: str | None = None
    updated_at: datetime


class ReportUserDecisionUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ReportUserDecisionStatus
    note: str | None = Field(default=None, max_length=300)


class MacroSourceStatusItem(BaseModel):
    """单个外部研究数据源的独立健康状态（按出口与地区受限隔离记账）。"""

    model_config = ConfigDict(extra="forbid")

    source: ResearchUpstreamSource
    health: ResearchSourceHealth
    last_success_at: datetime | None = None
    latest_data_date: str | None = None
    last_error_code: str | None = None
    last_error_detail: str | None = None
    cooldown_until: datetime | None = None


class MacroMetricReading(BaseModel):
    model_config = ConfigDict(extra="forbid")

    series_id: str
    source: ResearchUpstreamSource
    label: str
    latest_date: str | None = None
    value: str | None = None
    change_20d: str | None = None
    percentile_252d: float | None = None
    unit: str | None = None


class CrossAssetCorrelationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str
    label: str
    corr_recent_20d: float | None = None
    corr_baseline_120d: float | None = None
    shift: float | None = None
    drawdown_from_high_pct: float | None = None


class MacroRegimeSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: datetime
    regime: MacroRegimeLabel = "insufficient"
    pressure: MacroPressureLabel = "unknown"
    summary: str = ""
    metrics: list[MacroMetricReading] = Field(default_factory=list)
    correlations: list[CrossAssetCorrelationItem] = Field(default_factory=list)
    sources: list[MacroSourceStatusItem] = Field(default_factory=list)
    data_gaps: list[str] = Field(default_factory=list)


class OptionStrikeWall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strike: float
    call_oi: float
    put_oi: float
    total_oi: float


class OptionExpirySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expiry_date: str
    total_oi: float
    call_oi: float
    put_oi: float


class DeribitOptionWallSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str
    status: ResearchSourceHealth
    captured_at: datetime | None = None
    underlying_price: float | None = None
    total_call_oi: float = 0.0
    total_put_oi: float = 0.0
    put_call_ratio: float | None = None
    avg_mark_iv: float | None = None
    top_put_strikes: list[OptionStrikeWall] = Field(default_factory=list)
    top_call_strikes: list[OptionStrikeWall] = Field(default_factory=list)
    strike_distribution: list[OptionStrikeWall] = Field(default_factory=list)
    major_expiries: list[OptionExpirySummary] = Field(default_factory=list)
    error_detail: str | None = None


class VolumeProfileBucket(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price_low: float
    price_high: float
    price_mid: float
    base_volume: float
    quote_volume: float
    share_pct: float
    zone: Literal["poc", "hvn", "lvn", "normal"] = "normal"


class VolumeProfileZoneBand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["hvn", "lvn"]
    price_low: float
    price_high: float
    volume_share_pct: float
    avg_bucket_volume: float


class VolumeProfileSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    timeframe: str
    status: Literal["ok", "no_data", "insufficient_bars"]
    lookback_days: int
    bars_scanned: int
    start_at: datetime | None = None
    end_at: datetime | None = None
    current_price: float | None = None
    poc_price: float | None = None
    vah_price: float | None = None
    val_price: float | None = None
    hvn_bands: list[VolumeProfileZoneBand] = Field(default_factory=list)
    lvn_bands: list[VolumeProfileZoneBand] = Field(default_factory=list)
    current_in_lvn: bool = False
    buckets: list[VolumeProfileBucket] = Field(default_factory=list)


class SessionFlowBucket(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session: Literal["asia", "europe", "us", "transition"]
    label: str
    utc_hours: str
    bars: int
    buy_base: float
    sell_base: float
    net_base: float
    net_quote: float
    buy_ratio: float | None = None


class SessionFlowSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    timeframe: str
    status: Literal["ok", "no_data", "missing_taker_volume"]
    lookback_days: int
    bars_scanned: int
    taker_coverage_pct: float = 0.0
    start_at: datetime | None = None
    end_at: datetime | None = None
    dominant_session: str | None = None
    dominant_side: Literal["buy", "sell", "balanced"] = "balanced"
    sessions: list[SessionFlowBucket] = Field(default_factory=list)


class HistoricalAnalogMatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trigger_date: str
    trigger_close: float
    return_7d_pct: float | None = None
    return_30d_pct: float | None = None
    return_90d_pct: float | None = None
    retested_within_30d: bool | None = None
    mae_30d_pct: float | None = None
    mfe_90d_pct: float | None = None
    failed_90d: bool = False


class HistoricalAnalogSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    preset: AnalogPresetId
    rule_description: str
    status: Literal["ok", "no_data", "insufficient_history", "insufficient_samples"]
    history_days_covered: int
    min_history_days_required: int = 365
    sample_count: int = 0
    min_samples_required: int = 5
    win_rate_30d_pct: float | None = None
    win_rate_90d_pct: float | None = None
    median_return_30d_pct: float | None = None
    median_return_90d_pct: float | None = None
    retest_rate_30d_pct: float | None = None
    median_mae_30d_pct: float | None = None
    median_mfe_90d_pct: float | None = None
    failed_sample_dates: list[str] = Field(default_factory=list)
    matches: list[HistoricalAnalogMatch] = Field(default_factory=list)
    as_of: datetime | None = None


class MarketBreadthCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    in_watchlist: bool
    last_price: float
    change_24h_pct: float
    quote_volume_24h: float
    funding_rate: float | None = None
    rs_7d_vs_btc_pct: float | None = None
    rs_30d_vs_btc_pct: float | None = None
    rvol_20d: float | None = None
    above_ma20: bool | None = None
    above_ma50: bool | None = None
    divergence_note: str | None = None
    spot_perp_state: str | None = None
    tag: Literal["leader", "resilient_divergence", "funding_squeeze", "watchlist_peer", "weak"] = (
        "watchlist_peer"
    )


class MarketBreadthSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "ok",
        "not_scanned",
        "upstream_unavailable",
        "region_restricted",
        "rate_limited",
    ]
    captured_at: datetime | None = None
    universe_size: int = 0
    advancing_pct: float | None = None
    median_change_24h_pct: float | None = None
    median_funding_rate: float | None = None
    btc_volume_share_pct: float | None = None
    above_ma20_pct: float | None = None
    regime_note: str | None = None
    candidates: list[MarketBreadthCandidate] = Field(default_factory=list)
    error_detail: str | None = None


class ReportReviewBucketStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bucket: str
    total: int
    evaluated: int
    triggered: int
    wins: int
    losses: int
    missed: int
    ambiguous: int
    win_rate_pct: float | None = None
    avg_realized_r: float | None = None
    avg_blended_r: float | None = None
    avg_mfe_r: float | None = None
    avg_mae_r: float | None = None


class ReportOutcomeAggregate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: datetime
    symbol_filter: str | None = None
    total_reports: int = 0
    evaluated_reports: int = 0
    overall: ReportReviewBucketStats
    by_timeframe: list[ReportReviewBucketStats] = Field(default_factory=list)
    by_setup_source: list[ReportReviewBucketStats] = Field(default_factory=list)
    by_confidence_band: list[ReportReviewBucketStats] = Field(default_factory=list)
    by_user_decision: list[ReportReviewBucketStats] = Field(default_factory=list)


class ReportToNowDiff(BaseModel):
    """单份历史分析报告成稿快照与当前实时盘面的确定性时空对照。"""

    model_config = ConfigDict(extra="forbid")

    report_id: str
    symbol: str
    timeframe: str
    report_created_at: datetime
    as_of: datetime
    report_direction: str | None = None
    report_price: str | None = None
    current_price: str | None = None
    price_change_pct: float | None = None
    closed_bars_elapsed: int = 0
    outcome_status: str | None = None
    realized_r: str | None = None
    unrealized_r: str | None = None
    mfe_r: str | None = None
    mae_r: str | None = None
    entry_price: str | None = None
    invalidation_level: str | None = None
    tp1_price: str | None = None
    tp2_price: str | None = None
    distance_to_invalidation_pct: float | None = None
    distance_to_tp1_pct: float | None = None
    intrabar_breached_structures: list[str] = Field(default_factory=list)
    derivatives_changes: list[str] = Field(default_factory=list)
    canvas_assets_added_since: int = 0
    armed_alerts_count: int = 0
    triggered_alerts_count: int = 0
    user_decision: ReportUserDecision | None = None
    data_gaps: list[str] = Field(default_factory=list)


class PositionActionSimulation(BaseModel):
    """持仓管理确定性推演结果（纯只读测算，绝不落单）。"""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    direction: Literal["long", "short"]
    action: PositionActionKind
    entry_price: str
    current_price: str
    position_size: str
    new_average_entry: str
    remaining_size: str
    remaining_notional: str
    new_stop_loss: str
    stop_in_profit: bool
    realized_pnl: str
    locked_or_at_risk_pnl: str
    combined_worst_case_pnl: str
    locked_or_at_risk_r: str | None = None
    remaining_marginal_rr: str | None = None
    risk_pct_of_capital: str | None = None
    max_allowed_scale_in_size: str | None = None
    notes: list[str] = Field(default_factory=list)


class ResearchEvidenceCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card_id: str
    kind: Literal[
        "macro_regime",
        "volume_profile",
        "session_flow",
        "historical_analogs",
        "option_wall",
        "market_breadth",
        "report_review",
        "report_diff",
        "web_evidence",
        "user_note",
    ]
    title: str
    summary: str
    severity: EvidenceAlertSeverity = "info"
    alert_badge: str | None = None
    as_of: datetime | None = None
    source_label: str = ""
    facts: list[str] = Field(default_factory=list)
    chart_type: Literal[
        "none",
        "volume_profile",
        "session_flow",
        "correlation_shift",
        "option_wall",
        "breadth_rank",
        "review_comparison",
    ] = "none"
    chart_data: dict[str, Any] = Field(default_factory=dict)


class ResearchDrillBranch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: str
    label: str
    rationale: str
    suggested_prompt: str
    suggested_operators: list[str] = Field(default_factory=list)


class ResearchProvenanceEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_kind: Literal["local_operator", "macro_cache", "deribit", "web", "external_sota"]
    label: str
    url: str | None = None
    published_at: str | None = None
    retrieved_at: datetime
    stale_warning: bool = False
    narrative_verification: NarrativeVerificationStatus | None = None
    verification_note: str | None = None


class StrategicZoneBand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["support", "resistance", "accumulate", "no_chase_mid"]
    label: str
    price_low: str
    price_high: str


class StrategicAnchorCard(BaseModel):
    """从战略研报提炼、可挂载进战术分析与画布的结构化战略基线卡。"""

    model_config = ConfigDict(extra="forbid")

    anchor_id: str
    research_id: str
    symbol: str | None = None
    title: str
    regime_label: str
    strategic_bias: Literal["bullish", "bearish", "neutral"] = "neutral"
    thesis: str
    key_zones: list[StrategicZoneBand] = Field(default_factory=list)
    upcoming_risk_events: list[str] = Field(default_factory=list)
    invalidation_price: str | None = None
    invalidation_direction: Literal["below", "above"] | None = None
    invalidation_macro_rule: str | None = None
    invalidation_summary: str = ""
    expires_at: datetime | None = None
    is_active: bool = False
    guardrail_status: StrategicGuardrailStatus = "inactive"
    guardrail_reason: str | None = None
    updated_at: datetime


class StrategicAnchorUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=120)
    strategic_bias: Literal["bullish", "bearish", "neutral"] | None = None
    thesis: str | None = Field(default=None, max_length=1200)
    key_zones: list[StrategicZoneBand] | None = None
    invalidation_price: str | None = None
    invalidation_direction: Literal["below", "above"] | None = None
    invalidation_macro_rule: str | None = None
    invalidation_summary: str | None = None
    expires_at: datetime | None = None
    is_active: bool | None = None


class ResearchSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_id: str
    heading: str
    body: str
    cited_card_ids: list[str] = Field(default_factory=list)


class ResearchDrillRound(BaseModel):
    model_config = ConfigDict(extra="forbid")

    round_id: str
    created_at: datetime
    target_card_id: str | None = None
    user_prompt: str
    mode: str = "guided"
    finding_summary: str
    added_cards: list[ResearchEvidenceCard] = Field(default_factory=list)
    next_branches: list[ResearchDrillBranch] = Field(default_factory=list)
    merged: bool = False


class ResearchComparisonRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject: str
    stage: str
    key_levels: str
    stance: str


class ResearchDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    research_id: str
    document_no: str | None = None
    lens: ResearchLensId
    symbol: str | None = None
    reference_report_id: str | None = None
    output_language: OutputLanguage = "zh-CN"
    title: str
    question: str
    status: ResearchDocumentStatus = "finalized"
    web_enabled: bool = False
    executive_summary: str = ""
    sections: list[ResearchSection] = Field(default_factory=list)
    comparison_table: list[ResearchComparisonRow] = Field(default_factory=list)
    counter_evidence: list[str] = Field(default_factory=list)
    evidence_cards: list[ResearchEvidenceCard] = Field(default_factory=list)
    drill_rounds: list[ResearchDrillRound] = Field(default_factory=list)
    next_branches: list[ResearchDrillBranch] = Field(default_factory=list)
    provenance: list[ResearchProvenanceEntry] = Field(default_factory=list)
    audit_warnings: list[str] = Field(default_factory=list)
    anchor: StrategicAnchorCard | None = None
    created_at: datetime
    updated_at: datetime


class ResearchDocumentSummaryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    research_id: str
    document_no: str | None = None
    lens: ResearchLensId
    symbol: str | None = None
    title: str
    status: ResearchDocumentStatus
    anchor_active: bool = False
    guardrail_status: StrategicGuardrailStatus | None = None
    updated_at: datetime


class CyclePositionSummary(BaseModel):
    """大盘或焦点标的大周期估值与波动率坐标（纯本地 1D 确定性计算）。"""

    model_config = ConfigDict(extra="forbid")

    symbol: str
    close: float | None = None
    ma200: float | None = None
    ma200_deviation_pct: float | None = None
    drawdown_from_high_pct: float | None = None
    realized_vol_20d_pct: float | None = None
    realized_vol_90d_pct: float | None = None
    bars_covered: int = 0


class ResearchSuggestedTopic(BaseModel):
    """0-Token 规则从当前大盘异动自动提炼的盘面异常信号（关联对应脉搏柱与快捷研报命题）。"""

    model_config = ConfigDict(extra="forbid")

    topic_id: str
    pillar: ResearchPulsePillar = "structure"
    title: str
    rationale: str
    lens: ResearchLensId
    prompt: str


class ResearchCockpitResponse(BaseModel):
    """0-Token 确定性研究态势舱聚合响应。"""

    model_config = ConfigDict(extra="forbid")

    as_of: datetime
    symbol: str
    macro: MacroRegimeSnapshot
    cycle_position: CyclePositionSummary | None = None
    volume_profile: VolumeProfileSummary
    session_flow: SessionFlowSummary
    historical_analogs: HistoricalAnalogSummary
    option_wall: DeribitOptionWallSnapshot
    market_breadth: MarketBreadthSummary
    report_review: ReportOutcomeAggregate | None = None
    active_anchor: StrategicAnchorCard | None = None
    tripped_anchor_notice: str | None = None
    suggested_topics: list[ResearchSuggestedTopic] = Field(default_factory=list)


class ResearchRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lens: ResearchLensId
    symbol: str | None = None
    question: str | None = Field(default=None, max_length=600)
    reference_report_id: str | None = None
    analog_preset: AnalogPresetId = "extreme_oversold_volume"
    lookback_days: int = Field(default=180, ge=30, le=730)
    web_enabled: bool = True
    output_language: OutputLanguage = "zh-CN"


class ResearchRunStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    status: Literal["running", "completed", "failed", "cancelled"]
    stage: str
    detail: str | None = None
    research_id: str | None = None
    error: str | None = None
    started_at: datetime
    updated_at: datetime


class MacroSyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sources: list[ResearchUpstreamSource] | None = None
    force: bool = False


class MacroSyncResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    synced_at: datetime
    sources: list[MacroSourceStatusItem] = Field(default_factory=list)
    macro: MacroRegimeSnapshot
    option_wall: DeribitOptionWallSnapshot | None = None


class DailyHistoryFillRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str


class DailyHistoryFillResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    status: Literal["ok", "upstream_unavailable", "already_sufficient"]
    bars_stored: int
    history_days_covered: int
    detail: str | None = None
