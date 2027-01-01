# 由 `pnpm run contracts:generate` 从 `shared_constants.json` 自动生成，请勿手改。
from __future__ import annotations

from enum import Enum
from typing import Final, Literal

ANALYSIS_TIMEFRAMES: Final[tuple[str, ...]] = (
    "15m",
    "30m",
    "1h",
    "2h",
    "4h",
    "6h",
    "8h",
    "12h",
    "1d",
    "3d",
    "1w",
)
AnalysisTimeframe = Literal[
    "15m",
    "30m",
    "1h",
    "2h",
    "4h",
    "6h",
    "8h",
    "12h",
    "1d",
    "3d",
    "1w",
]

PRICE_SCALES: Final[tuple[str, ...]] = (
    "linear",
    "log",
)
PriceScale = Literal["linear", "log"]

TIMEFRAME_MS: Final[dict[str, int]] = {
    "15m": 900000,
    "30m": 1800000,
    "1h": 3600000,
    "2h": 7200000,
    "4h": 14400000,
    "6h": 21600000,
    "8h": 28800000,
    "12h": 43200000,
    "1d": 86400000,
    "3d": 259200000,
    "1w": 604800000,
}

TIMEFRAME_GRID_ORIGIN_MS: Final[dict[str, int]] = {
    "15m": 0,
    "30m": 0,
    "1h": 0,
    "2h": 0,
    "4h": 0,
    "6h": 0,
    "8h": 0,
    "12h": 0,
    "1d": 0,
    "3d": 86400000,
    "1w": 345600000,
}

MIN_PLAN_RR: Final[float] = 1.2
TRADING_RISK_MIN_PCT: Final[float] = 0.01
TRADING_RISK_MAX_PCT: Final[float] = 100
TRADING_RISK_DEFAULT_PCT: Final[int] = 5
CONDITIONAL_PLAN_SETUP_VALUES: Final[tuple[str, ...]] = (
    "breakout_retest",
    "failure_reversal",
)
ASSET_NOTE_MAX_LENGTH: Final[int] = 2000
ALERTABLE_ASSET_KINDS: Final[tuple[str, ...]] = (
    "horizontal_line",
    "rectangle",
    "anchored_vwap",
)

DEFAULT_QUEUE_TIMEOUT_SECONDS: Final[int] = 60
DEFAULT_PROVIDER_REQUEST_TIMEOUT_SECONDS: Final[int] = 1800
DEFAULT_ANALYSIS_GLOBAL_TIMEOUT_SECONDS: Final[int] = 7200
DEFAULT_GATEWAY_SYNC_INTERVAL_SECONDS: Final[int] = 30

MARKET_DATA_BARS_MIN: Final[int] = 2
MARKET_DATA_BARS_MAX: Final[int] = 1000000

CHAT_ATTACHMENT_MAX_BYTES: Final[int] = 8388608
CHAT_ATTACHMENT_MAX_PER_MESSAGE: Final[int] = 4
CHAT_ATTACHMENT_MAX_TOTAL_BYTES: Final[int] = 20971520
CHAT_ATTACHMENT_MAX_EDGE: Final[int] = 8192
CHAT_ATTACHMENT_MIME_TYPES: Final[tuple[str, ...]] = (
    "image/png",
    "image/jpeg",
    "image/webp",
)
CHAT_KLINE_MAX_ROWS: Final[int] = 5000

MAX_ANALYSIS_CUSTOM_INDICATORS: Final[int] = 16
WARMUP_CONVERGENCE_MULTIPLIER: Final[int] = 3

RESEARCH_BREADTH_BULL_MIN_PCT: Final[float] = 65.0
RESEARCH_BREADTH_BEAR_MAX_PCT: Final[float] = 35.0
RESEARCH_MIN_ANALOG_HISTORY_DAYS: Final[int] = 365
RESEARCH_MIN_ANALOG_SAMPLE_COUNT: Final[int] = 5
RESEARCH_MACRO_SYNC_FRESH_HOURS: Final[int] = 12

WATCHLIST_MAX_SYMBOLS: Final[int] = 50
DEEPSEEK_BASE_URL: Final[str] = "https://api.deepseek.com"

DIGEST_UNCOVERED_SENTINEL: Final[str] = "uncovered"
OBSERVATION_ZONE_PLAN_BASIS: Final[str] = "execution_plan.entry_zone"
INVALIDATION_LEVEL_PLAN_BASIS: Final[str] = "execution_plan.invalidation_level"

MARKET_STREAM_CONNECTION_REASONS: Final[tuple[str, ...]] = (
    "invalid_subscription",
    "auth_failed",
    "server_busy",
)
STREAM_REASON_INVALID_SUBSCRIPTION: Final[str] = "invalid_subscription"
STREAM_REASON_AUTH_FAILED: Final[str] = "auth_failed"
STREAM_REASON_SERVER_BUSY: Final[str] = "server_busy"

TECHNICAL_INPUT_AUDIENCE: Final[dict[str, str]] = {
    "technical_appendix": "technical",
    "market_facts": "all",
}

AnalysisStatus = Literal[
    "idle",
    "running",
    "ready",
]

MarketDataSource = Literal[
    "live",
    "cached",
    "unavailable",
]

OutputLanguage = Literal[
    "zh-CN",
    "en-US",
]


class StatusCode(str, Enum):
    MARKET_LIVE = "market_live"
    MARKET_CACHED = "market_cached"
    MARKET_UNAVAILABLE = "market_unavailable"
    RUNTIME_OK = "runtime_ok"
    RUNTIME_ATTENTION = "runtime_attention"
    RUNTIME_FAIL = "runtime_fail"


ChartAssetKind = Literal[
    "horizontal_line",
    "vertical_line",
    "trend_line",
    "ray",
    "parallel_channel",
    "anchored_vwap",
    "rectangle",
    "fibonacci_retracement",
    "fibonacci_extension",
    "text",
    "arrow",
    "marker",
    "measure",
    "risk_reward",
    "harmonic",
    "pattern_outline",
    "gann_fan",
    "fibonacci_fan",
    "elliott_impulse",
    "elliott_correction",
]

VisibilityMode = Literal[
    "all",
    "timeframe_restricted",
]

CoreWorkflowStep = Literal[
    "technical",
    "sentiment",
    "debate",
    "judge",
    "position",
]

RoleProfileId = Literal["long_short_split",]

PromptTemplateGroupId = Literal[
    "core_analysis",
    "debate_and_judge",
    "final_convergence",
    "trading_style",
    "chat_assistant",
]

ThinkingLevel = Literal[
    "off",
    "low",
    "high",
    "max",
]

IndicatorId = Literal[
    "ma",
    "ema",
    "sma",
    "vwap",
    "boll",
    "kc",
    "dc",
    "ichimoku",
    "sar",
    "bbi",
    "superTrend",
    "atr",
    "dmi",
    "trix",
    "dma",
    "macd",
    "rsi",
    "stochRsi",
    "mfi",
    "kdj",
    "cci",
    "wr",
    "bias",
    "roc",
    "mtm",
    "psy",
    "cr",
    "brar",
    "emv",
    "ao",
    "volume",
    "cvd",
    "obv",
    "vr",
    "pvt",
]

IndicatorGroup = Literal[
    "trend",
    "oscillator",
    "volume",
]

IndicatorPane = Literal[
    "main",
    "sub",
]

IndicatorMode = Literal[
    "preset",
    "custom",
]

IndicatorPresetId = Literal[
    "balanced",
    "trend_breakout",
    "range_reversion",
    "orderflow_pa",
]

IndicatorDirection = Literal[
    "rising",
    "falling",
    "flat",
]

LeverageRegime = Literal[
    "long_buildup",
    "short_buildup",
    "short_covering",
    "long_liquidation",
    "mixed",
    "unknown",
]

CrowdingState = Literal[
    "crowded_longs",
    "crowded_shorts",
    "balanced",
    "unknown",
]

CrowdingVolatilityRegime = Literal[
    "low",
    "normal",
    "high",
]

PercentileBasis = Literal[
    "rolling_percentile",
    "fixed_threshold_fallback",
]

PositioningState = Literal[
    "public_long",
    "public_short",
    "top_trader_long",
    "top_trader_short",
    "divergent",
    "balanced",
    "unknown",
]

FlowState = Literal[
    "aggressive_buying",
    "aggressive_selling",
    "balanced",
    "unknown",
]

SpotPerpFlowState = Literal[
    "spot_leading_buy",
    "spot_leading_sell",
    "perp_leverage_buy",
    "perp_leverage_sell",
    "aligned_buy",
    "aligned_sell",
    "balanced",
    "unavailable",
]

MacdZeroAxis = Literal[
    "above_zero",
    "below_zero",
    "at_zero",
    "unknown",
]

MacdCrossSignal = Literal[
    "bullish_cross",
    "bearish_cross",
    "none",
    "unknown",
]

MacdHistogramState = Literal[
    "expanding",
    "contracting",
    "flat",
    "unknown",
]

RsiZone = Literal[
    "overbought",
    "oversold",
    "upper_neutral",
    "mid_neutral",
    "lower_neutral",
    "unknown",
]

RsiRegime = Literal[
    "bull_range",
    "bear_range",
    "neutral_range",
    "unknown",
]

AdxStrength = Literal[
    "range_like",
    "building",
    "strong",
    "very_strong",
    "unknown",
]

IndicatorBias = Literal[
    "bullish",
    "bearish",
    "neutral",
    "unknown",
]

BollingerBandwidthState = Literal[
    "squeeze",
    "contracting",
    "normal",
    "expanding",
    "unknown",
]

DivergenceKind = Literal[
    "bullish_regular",
    "bearish_regular",
]

DivergencePairingMode = Literal[
    "adjacent",
    "nearest_match",
]

StructureState = Literal[
    "breakout_attempt",
    "breakdown_attempt",
    "compression",
    "rising_structure",
    "falling_structure",
    "transition",
    "range",
    "unknown",
]

StructureRole = Literal[
    "near",
    "mid",
    "major",
    "macro",
]

FormingBarStructureBreach = Literal[
    "above_resistance",
    "below_support",
    "none",
]

FormingBarShockDirection = Literal[
    "bullish",
    "bearish",
    "none",
]

PriceVsAverage = Literal[
    "above",
    "below",
    "at",
    "unknown",
]

MaFanOrder = Literal[
    "stacked_up",
    "stacked_down",
    "mixed",
    "unknown",
]

SwingLabel = Literal[
    "HH",
    "HL",
    "LH",
    "LL",
]

CandleSignalName = Literal[
    "inside_bar",
    "outside_bar",
    "long_upper_wick",
    "long_lower_wick",
    "close_near_high",
    "close_near_low",
    "bullish_engulfing",
    "bearish_engulfing",
    "doji",
]

CandleSignalDirection = Literal[
    "up",
    "down",
    "none",
]

LevelKind = Literal[
    "poc",
    "vah",
    "val",
]

WindowGapReason = Literal[
    "pending_fill",
    "beyond_upstream",
    "outside_auto_fill",
    "upstream_empty",
]

PriceAlertSourceKind = Literal[
    "canvas_asset",
    "report_plan",
    "manual",
]

PriceAlertTriggerMode = Literal[
    "touch",
    "close",
]

PriceAlertCondition = Literal[
    "cross_any",
    "cross_up",
    "cross_down",
    "enter_zone",
]

PriceAlertStatus = Literal[
    "armed",
    "paused",
    "triggered",
    "triggered_offline",
]

RecognitionCategory = Literal[
    "trend_channel",
    "sr_fib",
    "classic_pattern",
    "signal_divergence",
]

RecognitionScale = Literal[
    "standard",
    "macro",
]

RecognitionState = Literal[
    "testing",
    "active",
    "breakout",
    "retest",
    "forming_prz",
]

RecognitionScanStatus = Literal[
    "ok",
    "insufficient_bars",
    "no_data",
]

RecognitionIntrabarStatus = Literal[
    "intact",
    "breached",
    "unknown",
]

HarmonicRatioKey = Literal[
    "ab_xa",
    "bc_ab",
    "cd_bc",
    "ad_xa",
    "cd_xc",
]

HarmonicFamily = Literal[
    "gartley",
    "bat",
    "butterfly",
    "crab",
    "deep_crab",
    "shark",
    "five_o",
    "cypher",
]

ResearchLensId = Literal[
    "panoramic_macro",
    "macro_regime",
    "structure_base_rate",
    "market_rotation",
    "report_review",
    "custom_deep_dive",
]

ResearchDocumentStatus = Literal[
    "draft",
    "finalized",
]

ResearchPulsePillar = Literal[
    "macro",
    "structure",
    "analogs",
    "breadth",
]

StrategicGuardrailStatus = Literal[
    "active",
    "inactive",
    "price_invalidated",
    "macro_invalidated",
    "expired",
]

ReportUserDecisionStatus = Literal[
    "adopted",
    "adjusted",
    "skipped",
]

MacroRegimeLabel = Literal[
    "crypto_independent",
    "equity_risk_sync",
    "gold_hedge_sync",
    "cross_asset_drain",
    "insufficient",
]

MacroPressureLabel = Literal[
    "tailwind",
    "tightening",
    "credit_stress",
    "unknown",
]

ResearchUpstreamSource = Literal[
    "binance",
    "deribit",
    "fred",
    "yahoo",
]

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

PositionActionKind = Literal[
    "move_stop",
    "partial_take_profit",
    "scale_in",
]

NarrativeVerificationStatus = Literal[
    "confirmed",
    "divergent",
    "unverified",
]

EvidenceAlertSeverity = Literal[
    "info",
    "warning",
    "alert",
]

ResearchSyncJobKind = Literal[
    "macro",
    "breadth",
    "daily_history",
]

ResearchSyncJobStatus = Literal[
    "queued",
    "running",
    "completed",
    "failed",
    "cancelled",
]


class TaskStatus(str, Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


ResearchSyncJobStage = Literal[
    "queued",
    "catalog",
    "daily",
    "macro_source",
    "daily_history",
    "done",
]

ResearchSyncJobSourceStatus = Literal[
    "pending",
    "running",
    "ok",
    "skipped",
    "error",
    "cancelled",
]

ReportStatus = Literal[
    "completed",
    "partial",
    "cancelled",
]

PartialReason = Literal[
    "stage_failed",
    "evaluator_not_passed",
    "cancelled",
]

ReportContentScope = Literal["current_only",]

MarketDirection = Literal[
    "long",
    "short",
    "watch",
]

TradeDirection = Literal[
    "long",
    "short",
]

DirectionalBias = Literal[
    "bullish",
    "bearish",
    "neutral",
]

TradeBias = Literal[
    "long",
    "short",
    "neutral",
]

ExecutionPlanStatus = Literal[
    "actionable",
    "watch_only",
]

ExecutionPlanGrade = Literal[
    "A",
    "B",
    "C",
    "watch",
]

PlanSetup = Literal[
    "range_reversion",
    "trend_continuation",
    "breakout_retest",
    "failure_reversal",
    "canvas_level",
]

PlanTriggerState = Literal[
    "waiting",
    "triggered",
    "failed",
    "missed",
    "awaiting_retest",
]

PlanCurrentPricingState = Literal[
    "ok",
    "outside_entry_zone",
    "outside_risk_band",
    "target_reached",
    "stop_breached",
    "intrabar_stop_breached",
    "stop_too_close",
]

PlanTargetSource = Literal[
    "wide_structure",
    "reference_timeframe",
    "measured_move",
    "recognized_structure",
    "round_number",
    "range_structure",
    "canvas_asset",
]

PlanTargetRole = Literal[
    "tp1",
    "tp2",
    "runner",
]

PlanMapAlignment = Literal[
    "aligned",
    "conflicted",
    "unknown",
]

PlanRulingState = Literal[
    "actionable_selected",
    "resting_watch",
    "standby",
]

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

ReferenceAlignment = Literal[
    "aligned_bullish",
    "aligned_bearish",
    "mixed",
    "insufficient",
]

AlignmentSide = Literal[
    "higher",
    "lower",
]

EmaTopology = Literal[
    "bullish",
    "bearish",
    "mixed",
]

AlignmentVsMain = Literal[
    "aligned",
    "divergent",
    "neutral",
]

SegmentLocation = Literal[
    "inside",
    "at_upper_edge",
    "at_lower_edge",
    "above",
    "below",
    "unknown",
]

DepartureRetest = Literal[
    "none",
    "held",
    "failed",
    "unknown",
]

SignalCategory = Literal[
    "trend",
    "momentum",
    "structure",
    "volume",
    "sentiment",
]

SignalStrength = Literal[
    "strong",
    "moderate",
    "weak",
]

ReportOutcomeStatus = Literal[
    "not_applicable",
    "no_post_data",
    "data_gap",
    "awaiting_entry",
    "entered_open",
    "tp1_hit",
    "tp2_hit",
    "target_hit",
    "invalidated",
    "missed",
    "ambiguous_intrabar",
]

ModelConnectionStatus = Literal[
    "connected",
    "pending",
    "failed",
]

InvalidationDirection = Literal[
    "below",
    "above",
]

DegradationKind = Literal[
    "input",
    "content",
]

ResearchRunStatus = Literal[
    "running",
    "completed",
    "failed",
    "cancelled",
]

CompletenessStatus = Literal[
    "complete",
    "partial",
    "unavailable",
]

PricePositionSide = Literal[
    "above",
    "at",
    "below",
]

RuntimeMode = Literal[
    "live",
    "unknown",
]

VolumeProfileStatus = Literal[
    "ok",
    "no_data",
    "insufficient_bars",
]

VolumeProfileZoneKind = Literal[
    "poc",
    "hvn",
    "lvn",
    "normal",
]

VolumeBandKind = Literal[
    "hvn",
    "lvn",
]

SessionFlowStatus = Literal[
    "ok",
    "no_data",
    "missing_taker_volume",
]

SessionName = Literal[
    "asia",
    "europe",
    "us",
    "transition",
]

DominantFlowSide = Literal[
    "buy",
    "sell",
    "balanced",
]

HistoricalAnalogStatus = Literal[
    "ok",
    "no_data",
    "insufficient_history",
    "insufficient_samples",
]

MarketBreadthStatus = Literal[
    "ok",
    "not_scanned",
    "upstream_unavailable",
    "region_restricted",
    "rate_limited",
]

MarketBreadthTag = Literal[
    "leader",
    "resilient_divergence",
    "funding_squeeze",
    "watchlist_peer",
    "weak",
]

StrategicZoneRole = Literal[
    "support",
    "resistance",
    "accumulate",
    "no_chase_mid",
]

ResearchEvidenceKind = Literal[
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

ResearchEvidenceChartType = Literal[
    "none",
    "volume_profile",
    "session_flow",
    "correlation_shift",
    "option_wall",
    "breadth_rank",
    "review_comparison",
]

ResearchProvenanceSourceKind = Literal[
    "local_operator",
    "macro_cache",
    "deribit",
    "web",
    "external_sota",
]

DailyHistoryFillStatus = Literal[
    "ok",
    "upstream_unavailable",
    "already_sufficient",
]

LocalizedBias = Literal[
    "long",
    "short",
    "neutral",
    "watch",
]

UiPreferenceKey = Literal[
    "alert_sound_muted",
    "analysis_custom_indicators",
    "analysis_indicator_mode",
    "analysis_indicator_preset",
    "chart_indicators",
    "chart_layer_view",
    "chart_right_margin",
    "chat_tabs",
    "market_data_onboarding",
    "workspace_view",
]

DownloadDepthPreset = Literal[
    "1y",
    "3y",
    "all",
]

INDICATOR_PRESET_IDS: Final[tuple[IndicatorPresetId, ...]] = (
    "balanced",
    "trend_breakout",
    "range_reversion",
    "orderflow_pa",
)

TRADE_DIRECTION_VALUES: Final[tuple[str, ...]] = (
    "long",
    "short",
)

PRICE_ALERT_STATUS_VALUES: Final[tuple[str, ...]] = (
    "armed",
    "paused",
    "triggered",
    "triggered_offline",
)

RECOGNITION_SCALE_VALUES: Final[tuple[str, ...]] = (
    "standard",
    "macro",
)

RECOGNITION_CATEGORY_VALUES: Final[tuple[str, ...]] = (
    "trend_channel",
    "sr_fib",
    "classic_pattern",
    "signal_divergence",
)

POSITION_ACTION_VALUES: Final[tuple[str, ...]] = (
    "move_stop",
    "partial_take_profit",
    "scale_in",
)

ANALOG_PRESET_VALUES: Final[tuple[str, ...]] = (
    "extreme_oversold_volume",
    "extreme_overbought_volume",
    "deep_drawdown",
    "volatility_squeeze",
    "ma200_breakdown",
)
