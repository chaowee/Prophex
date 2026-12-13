// 由 `pnpm run contracts:generate` 从 FastAPI OpenAPI 与 `shared_constants.json` 自动生成，请勿手改。

export type MarketDataSource = "live" | "cached" | "unavailable";
export type OutputLanguage = "zh-CN" | "en-US";
export type StatusCode =
  | "market_live"
  | "market_cached"
  | "market_unavailable"
  | "runtime_ok"
  | "runtime_attention"
  | "runtime_fail";
export type ChartAssetKind =
  | "horizontal_line"
  | "vertical_line"
  | "trend_line"
  | "ray"
  | "parallel_channel"
  | "anchored_vwap"
  | "rectangle"
  | "fibonacci_retracement"
  | "fibonacci_extension"
  | "text"
  | "arrow"
  | "marker"
  | "measure"
  | "risk_reward"
  | "harmonic"
  | "pattern_outline"
  | "gann_fan"
  | "fibonacci_fan"
  | "elliott_impulse"
  | "elliott_correction";
export type MarketLevelKind = "poc" | "vah" | "val";
export type ReportStatus = "completed" | "partial" | "cancelled";
export type ReportOutcomeStatus =
  | "not_applicable"
  | "no_post_data"
  | "data_gap"
  | "awaiting_entry"
  | "entered_open"
  | "tp1_hit"
  | "tp2_hit"
  | "target_hit"
  | "invalidated"
  | "missed"
  | "ambiguous_intrabar";
export type SignalCategory = "trend" | "momentum" | "structure" | "volume" | "sentiment";
export type SignalDirection = "bullish" | "bearish" | "neutral";
export type SignalStrength = "strong" | "moderate" | "weak";
export type PromptTemplateGroupId =
  | "core_analysis"
  | "debate_and_judge"
  | "final_convergence"
  | "trading_style"
  | "chat_assistant";
export type CoreWorkflowStep = "technical" | "sentiment" | "debate" | "judge" | "position";
export type RoleProfileId = "long_short_split";
export type PlanSetup =
  | "range_reversion"
  | "trend_continuation"
  | "breakout_retest"
  | "failure_reversal"
  | "canvas_level";
export type PlanRulingState = "actionable_selected" | "resting_watch" | "standby";
export type PlanTriggerState = "waiting" | "triggered" | "failed" | "missed" | "awaiting_retest";
export type PlanCurrentPricingState =
  | "ok"
  | "outside_risk_band"
  | "target_reached"
  | "stop_breached"
  | "intrabar_stop_breached"
  | "stop_too_close";
export type PlanTargetSource =
  | "wide_structure"
  | "reference_timeframe"
  | "measured_move"
  | "recognized_structure"
  | "round_number"
  | "range_structure"
  | "canvas_asset";
export type PlanTargetRole = "tp1" | "tp2" | "runner";
export type PlanMapAlignment = "aligned" | "conflicted" | "unknown";
export type PriceLadderRole =
  | "live_price"
  | "plan_entry"
  | "plan_stop"
  | "plan_tp1"
  | "plan_tp2"
  | "plan_runner"
  | "observation_zone"
  | "invalidation"
  | "poc_wall"
  | "hvn_band"
  | "box_upper"
  | "box_lower"
  | "recognized_sr"
  | "canvas_level";
export type ReferenceAlignment = "aligned_bullish" | "aligned_bearish" | "mixed" | "insufficient";
export type AlignmentSide = "higher" | "lower";
export type EmaTopology = "bullish" | "bearish" | "mixed";
export type AlignmentVsMain = "aligned" | "divergent" | "neutral";
export type IndicatorId =
  | "ma"
  | "ema"
  | "sma"
  | "vwap"
  | "boll"
  | "kc"
  | "dc"
  | "ichimoku"
  | "sar"
  | "bbi"
  | "superTrend"
  | "atr"
  | "dmi"
  | "trix"
  | "dma"
  | "macd"
  | "rsi"
  | "stochRsi"
  | "mfi"
  | "kdj"
  | "cci"
  | "wr"
  | "bias"
  | "roc"
  | "mtm"
  | "psy"
  | "cr"
  | "brar"
  | "emv"
  | "ao"
  | "volume"
  | "cvd"
  | "obv"
  | "vr"
  | "pvt";
export type IndicatorGroup = "trend" | "oscillator" | "volume";
export type IndicatorPane = "main" | "sub";
export type IndicatorMode = "preset" | "custom";
export type IndicatorPresetId = "balanced" | "trend_breakout" | "range_reversion" | "orderflow_pa";
export type WindowGapReason = "pending_fill" | "beyond_upstream" | "outside_auto_fill" | "upstream_empty";
export type PriceAlertSourceKind = "canvas_asset" | "report_plan" | "manual";
export type PriceAlertTriggerMode = "touch" | "close";
export type PriceAlertCondition = "cross_any" | "cross_up" | "cross_down" | "enter_zone";
export type PriceAlertStatus = "armed" | "paused" | "triggered" | "triggered_offline";
export type RecognitionCategory = "trend_channel" | "sr_fib" | "classic_pattern" | "signal_divergence";
export type RecognitionScale = "standard" | "macro";
export type RecognitionDirection = "bullish" | "bearish" | "neutral";
export type RecognitionState = "testing" | "active" | "breakout" | "retest" | "forming_prz";
export type RecognitionScanStatus = "ok" | "insufficient_bars" | "no_data";
export type RecognitionIntrabarStatus = "intact" | "breached" | "unknown";
export type HarmonicRatioKey = "ab_xa" | "bc_ab" | "cd_bc" | "ad_xa" | "cd_xc";
export type HarmonicFamily = "gartley" | "bat" | "butterfly" | "crab" | "deep_crab" | "shark" | "five_o" | "cypher";
export type ResearchLensId =
  | "panoramic_macro"
  | "macro_regime"
  | "structure_base_rate"
  | "market_rotation"
  | "report_review"
  | "custom_deep_dive";
export type ResearchDocumentStatus = "draft" | "finalized";
export type ResearchPulsePillar = "macro" | "structure" | "analogs" | "breadth";
export type StrategicGuardrailStatus = "active" | "inactive" | "price_invalidated" | "macro_invalidated" | "expired";
export type ReportUserDecisionStatus = "adopted" | "adjusted" | "skipped";
export type MacroRegimeLabel =
  | "crypto_independent"
  | "equity_risk_sync"
  | "gold_hedge_sync"
  | "cross_asset_drain"
  | "insufficient";
export type MacroPressureLabel = "tailwind" | "tightening" | "credit_stress" | "unknown";
export type ResearchUpstreamSource = "binance" | "deribit" | "fred" | "yahoo";
export type ResearchSourceHealth = "ok" | "cached" | "region_restricted" | "rate_limited" | "error" | "never_synced";
export type ResearchSyncJobKind = "macro" | "breadth" | "daily_history";
export type ResearchSyncJobStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type ResearchSyncJobStage = "queued" | "catalog" | "daily" | "macro_source" | "daily_history" | "done";
export type ResearchSyncJobSourceStatus = "pending" | "running" | "ok" | "skipped" | "error" | "cancelled";
export type AnalogPresetId =
  | "extreme_oversold_volume"
  | "extreme_overbought_volume"
  | "deep_drawdown"
  | "volatility_squeeze"
  | "ma200_breakdown";
export type PositionActionKind = "move_stop" | "partial_take_profit" | "scale_in";
export type NarrativeVerificationStatus = "confirmed" | "divergent" | "unverified";
export type EvidenceAlertSeverity = "info" | "warning" | "alert";

export const ANALYSIS_TIMEFRAMES = ["15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w"] as const;
export type AnalysisTimeframe = (typeof ANALYSIS_TIMEFRAMES)[number];

export const CANDLE_SIGNAL_NAMES = [
  "inside_bar",
  "outside_bar",
  "long_upper_wick",
  "long_lower_wick",
  "close_near_high",
  "close_near_low",
  "bullish_engulfing",
  "bearish_engulfing",
  "doji",
] as const;
export type CandleSignalName = (typeof CANDLE_SIGNAL_NAMES)[number];

export const MARKET_STREAM_CONNECTION_REASONS = ["invalid_subscription", "auth_failed", "server_busy"] as const;
export type MarketStreamConnectionReason = (typeof MARKET_STREAM_CONNECTION_REASONS)[number];

export const CHART_REQUEST_MIN_LIMIT = 100;
export const CHART_REQUEST_MAX_LIMIT = 1000;
export const WATCHLIST_MAX_SYMBOLS = 50;
export const GATEWAY_FIELD_BOUNDS = {
  queue_timeout_seconds: {
    min: 10,
    max: 3600,
  },
  provider_request_timeout_seconds: {
    min: 10,
    max: 86400,
  },
  analysis_global_timeout_seconds: {
    min: 120,
    max: 86400,
  },
  gateway_sync_interval_seconds: {
    min: 10,
    max: 300,
  },
} as const;

export const RETRACEMENT_LEVELS: readonly number[] = [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1];
export const EXTENSION_LEVELS: readonly number[] = [0, 0.618, 1, 1.618];
export const GANN_SLOPE_MULTIPLIERS: ReadonlyArray<{ label: string; multiplier: number }> = [
  { label: "1×8", multiplier: 0.125 },
  { label: "1×4", multiplier: 0.25 },
  { label: "1×3", multiplier: 0.3333333333333333 },
  { label: "1×2", multiplier: 0.5 },
  { label: "1×1", multiplier: 1 },
  { label: "2×1", multiplier: 2 },
  { label: "3×1", multiplier: 3 },
  { label: "4×1", multiplier: 4 },
  { label: "8×1", multiplier: 8 },
];
export const FIB_FAN_LEVELS: readonly number[] = [0.236, 0.382, 0.5, 0.618, 0.786, 1];

export const REQUIRED_ASSET_ANCHOR_COUNTS: Record<ChartAssetKind, number> = {
  horizontal_line: 1,
  vertical_line: 1,
  trend_line: 2,
  ray: 2,
  parallel_channel: 3,
  anchored_vwap: 1,
  rectangle: 2,
  fibonacci_retracement: 2,
  fibonacci_extension: 3,
  text: 1,
  arrow: 2,
  marker: 1,
  measure: 2,
  risk_reward: 3,
  harmonic: 5,
  pattern_outline: 4,
  gann_fan: 2,
  fibonacci_fan: 2,
  elliott_impulse: 5,
  elliott_correction: 3,
};

export const HARMONIC_BAND_TOLERANCE = 0.02;
export const HARMONIC_BANDS: Record<HarmonicFamily, Partial<Record<HarmonicRatioKey, readonly [number, number]>>> = {
  gartley: {
    ab_xa: [0.618, 0.618],
    bc_ab: [0.382, 0.886],
    cd_bc: [1.13, 2.618],
    ad_xa: [0.786, 0.786],
  },
  bat: {
    ab_xa: [0.382, 0.886],
    bc_ab: [0.382, 0.886],
    cd_bc: [1.618, 3.618],
    ad_xa: [0.886, 0.886],
  },
  butterfly: {
    ab_xa: [0.786, 0.786],
    bc_ab: [0.382, 0.886],
    cd_bc: [1.618, 2.618],
    ad_xa: [1.27, 1.27],
  },
  crab: {
    ab_xa: [0.382, 0.618],
    bc_ab: [0.382, 0.886],
    cd_bc: [2.618, 3.618],
    ad_xa: [1.618, 1.618],
  },
  deep_crab: {
    ab_xa: [0.886, 0.886],
    bc_ab: [0.382, 0.886],
    cd_bc: [2.618, 3.618],
    ad_xa: [1.618, 1.618],
  },
  shark: {
    bc_ab: [1.13, 1.618],
    cd_bc: [1.618, 2.24],
    ad_xa: [0.886, 1.13],
  },
  five_o: {
    ab_xa: [1.13, 1.618],
    bc_ab: [1.618, 2.24],
    ad_xa: [0.5, 0.5],
  },
  cypher: {
    ab_xa: [0.382, 0.786],
    bc_ab: [1.272, 1.414],
    cd_xc: [0.786, 0.786],
  },
};

export const ANALYSIS_REFERENCE_TIMEFRAME_MAP: Record<AnalysisTimeframe, AnalysisTimeframe[]> = {
  "1w": ["1d", "4h"],
  "3d": ["1w", "1d", "4h"],
  "1d": ["1w", "4h", "1h"],
  "12h": ["1d", "4h", "1h"],
  "8h": ["1d", "4h", "1h"],
  "6h": ["1d", "1h"],
  "4h": ["1d", "1h", "15m"],
  "2h": ["4h", "1h", "15m"],
  "1h": ["4h", "15m"],
  "30m": ["4h", "1h", "15m"],
  "15m": ["1h", "4h"],
};
export const ANALYSIS_OBJECTIVE_TIMEFRAME_MAP: Record<AnalysisTimeframe, AnalysisTimeframe | null> = {
  "15m": "1h",
  "30m": "1h",
  "1h": "4h",
  "2h": "4h",
  "4h": "1d",
  "6h": "1d",
  "8h": "1d",
  "12h": "1d",
  "1d": "1w",
  "3d": "1w",
  "1w": null,
};

export type TechnicalInputSection = "technical_appendix" | "market_facts";
export type TechnicalInputAudience = "technical" | "all";
export const TECHNICAL_INPUT_SPECS = [
  { key: "price_structure", section: "technical_appendix" },
  { key: "multi_window_structure", section: "technical_appendix" },
  { key: "indicator_readings", section: "technical_appendix" },
  { key: "divergence_readings", section: "technical_appendix" },
  { key: "candle_signals", section: "market_facts" },
] as const;
export const TECHNICAL_INPUT_AUDIENCE: Record<TechnicalInputSection, TechnicalInputAudience> = {
  technical_appendix: "technical",
  market_facts: "all",
};

export const DIGEST_UNCOVERED_SENTINEL = "uncovered";
export const OBSERVATION_ZONE_PLAN_BASIS = "execution_plan.entry_zone";
export const INVALIDATION_LEVEL_PLAN_BASIS = "execution_plan.invalidation_level";
