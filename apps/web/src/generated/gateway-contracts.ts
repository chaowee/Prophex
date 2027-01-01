// 由 `pnpm run contracts:generate` 从 FastAPI OpenAPI 与 `shared_constants.json` 自动生成，请勿手改。

export type AnalysisStatus = "idle" | "running" | "ready";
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
export type VisibilityMode = "all" | "timeframe_restricted";
export type CoreWorkflowStep = "technical" | "sentiment" | "debate" | "judge" | "position";
export type RoleProfileId = "long_short_split";
export type PromptTemplateGroupId =
  | "core_analysis"
  | "debate_and_judge"
  | "final_convergence"
  | "trading_style"
  | "chat_assistant";
export type ThinkingLevel = "off" | "low" | "high" | "max";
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
export type IndicatorDirection = "rising" | "falling" | "flat";
export type LeverageRegime =
  | "long_buildup"
  | "short_buildup"
  | "short_covering"
  | "long_liquidation"
  | "mixed"
  | "unknown";
export type CrowdingState = "crowded_longs" | "crowded_shorts" | "balanced" | "unknown";
export type CrowdingVolatilityRegime = "low" | "normal" | "high";
export type PercentileBasis = "rolling_percentile" | "fixed_threshold_fallback";
export type PositioningState =
  | "public_long"
  | "public_short"
  | "top_trader_long"
  | "top_trader_short"
  | "divergent"
  | "balanced"
  | "unknown";
export type FlowState = "aggressive_buying" | "aggressive_selling" | "balanced" | "unknown";
export type SpotPerpFlowState =
  | "spot_leading_buy"
  | "spot_leading_sell"
  | "perp_leverage_buy"
  | "perp_leverage_sell"
  | "aligned_buy"
  | "aligned_sell"
  | "balanced"
  | "unavailable";
export type MacdZeroAxis = "above_zero" | "below_zero" | "at_zero" | "unknown";
export type MacdCrossSignal = "bullish_cross" | "bearish_cross" | "none" | "unknown";
export type MacdHistogramState = "expanding" | "contracting" | "flat" | "unknown";
export type RsiZone = "overbought" | "oversold" | "upper_neutral" | "mid_neutral" | "lower_neutral" | "unknown";
export type RsiRegime = "bull_range" | "bear_range" | "neutral_range" | "unknown";
export type AdxStrength = "range_like" | "building" | "strong" | "very_strong" | "unknown";
export type IndicatorBias = "bullish" | "bearish" | "neutral" | "unknown";
export type BollingerBandwidthState = "squeeze" | "contracting" | "normal" | "expanding" | "unknown";
export type DivergenceKind = "bullish_regular" | "bearish_regular";
export type DivergencePairingMode = "adjacent" | "nearest_match";
export type StructureState =
  | "breakout_attempt"
  | "breakdown_attempt"
  | "compression"
  | "rising_structure"
  | "falling_structure"
  | "transition"
  | "range"
  | "unknown";
export type StructureRole = "near" | "mid" | "major" | "macro";
export type FormingBarStructureBreach = "above_resistance" | "below_support" | "none";
export type FormingBarShockDirection = "bullish" | "bearish" | "none";
export type PriceVsAverage = "above" | "below" | "at" | "unknown";
export type MaFanOrder = "stacked_up" | "stacked_down" | "mixed" | "unknown";
export type SwingLabel = "HH" | "HL" | "LH" | "LL";
export type CandleSignalDirection = "up" | "down" | "none";
export type LevelKind = "poc" | "vah" | "val";
export type WindowGapReason = "pending_fill" | "beyond_upstream" | "outside_auto_fill" | "upstream_empty";
export type PriceAlertSourceKind = "canvas_asset" | "report_plan" | "manual";
export type PriceAlertTriggerMode = "touch" | "close";
export type PriceAlertCondition = "cross_any" | "cross_up" | "cross_down" | "enter_zone";
export type PriceAlertStatus = "armed" | "paused" | "triggered" | "triggered_offline";
export type RecognitionCategory = "trend_channel" | "sr_fib" | "classic_pattern" | "signal_divergence";
export type RecognitionScale = "standard" | "macro";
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
export type AnalogPresetId =
  | "extreme_oversold_volume"
  | "extreme_overbought_volume"
  | "deep_drawdown"
  | "volatility_squeeze"
  | "ma200_breakdown";
export type PositionActionKind = "move_stop" | "partial_take_profit" | "scale_in";
export type NarrativeVerificationStatus = "confirmed" | "divergent" | "unverified";
export type EvidenceAlertSeverity = "info" | "warning" | "alert";
export type ResearchSyncJobKind = "macro" | "breadth" | "daily_history";
export type ResearchSyncJobStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type TaskStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type ResearchSyncJobStage = "queued" | "catalog" | "daily" | "macro_source" | "daily_history" | "done";
export type ResearchSyncJobSourceStatus = "pending" | "running" | "ok" | "skipped" | "error" | "cancelled";
export type ReportStatus = "completed" | "partial" | "cancelled";
export type PartialReason = "stage_failed" | "evaluator_not_passed" | "cancelled";
export type ReportContentScope = "current_only";
export type MarketDirection = "long" | "short" | "watch";
export type TradeDirection = "long" | "short";
export type DirectionalBias = "bullish" | "bearish" | "neutral";
export type TradeBias = "long" | "short" | "neutral";
export type ExecutionPlanStatus = "actionable" | "watch_only";
export type ExecutionPlanGrade = "A" | "B" | "C" | "watch";
export type PlanSetup =
  | "range_reversion"
  | "trend_continuation"
  | "breakout_retest"
  | "failure_reversal"
  | "canvas_level";
export type PlanTriggerState = "waiting" | "triggered" | "failed" | "missed" | "awaiting_retest";
export type PlanCurrentPricingState =
  | "ok"
  | "outside_entry_zone"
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
export type PlanRulingState = "actionable_selected" | "resting_watch" | "standby";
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
export type SegmentLocation = "inside" | "at_upper_edge" | "at_lower_edge" | "above" | "below" | "unknown";
export type DepartureRetest = "none" | "held" | "failed" | "unknown";
export type SignalCategory = "trend" | "momentum" | "structure" | "volume" | "sentiment";
export type SignalStrength = "strong" | "moderate" | "weak";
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
export type ModelConnectionStatus = "connected" | "pending" | "failed";
export type InvalidationDirection = "below" | "above";
export type DegradationKind = "input" | "content";
export type ResearchRunStatus = "running" | "completed" | "failed" | "cancelled";
export type CompletenessStatus = "complete" | "partial" | "unavailable";
export type PricePositionSide = "above" | "at" | "below";
export type RuntimeMode = "live" | "unknown";
export type VolumeProfileStatus = "ok" | "no_data" | "insufficient_bars";
export type VolumeProfileZoneKind = "poc" | "hvn" | "lvn" | "normal";
export type VolumeBandKind = "hvn" | "lvn";
export type SessionFlowStatus = "ok" | "no_data" | "missing_taker_volume";
export type SessionName = "asia" | "europe" | "us" | "transition";
export type DominantFlowSide = "buy" | "sell" | "balanced";
export type HistoricalAnalogStatus = "ok" | "no_data" | "insufficient_history" | "insufficient_samples";
export type MarketBreadthStatus = "ok" | "not_scanned" | "upstream_unavailable" | "region_restricted" | "rate_limited";
export type MarketBreadthTag = "leader" | "resilient_divergence" | "funding_squeeze" | "watchlist_peer" | "weak";
export type StrategicZoneRole = "support" | "resistance" | "accumulate" | "no_chase_mid";
export type ResearchEvidenceKind =
  | "macro_regime"
  | "volume_profile"
  | "session_flow"
  | "historical_analogs"
  | "option_wall"
  | "market_breadth"
  | "report_review"
  | "report_diff"
  | "web_evidence"
  | "user_note";
export type ResearchEvidenceChartType =
  | "none"
  | "volume_profile"
  | "session_flow"
  | "correlation_shift"
  | "option_wall"
  | "breadth_rank"
  | "review_comparison";
export type ResearchProvenanceSourceKind = "local_operator" | "macro_cache" | "deribit" | "web" | "external_sota";
export type DailyHistoryFillStatus = "ok" | "upstream_unavailable" | "already_sufficient";
export type LocalizedBias = "long" | "short" | "neutral" | "watch";
export type UiPreferenceKey =
  | "alert_sound_muted"
  | "analysis_custom_indicators"
  | "analysis_indicator_mode"
  | "analysis_indicator_preset"
  | "chart_indicators"
  | "chart_layer_view"
  | "chart_right_margin"
  | "chat_tabs"
  | "market_data_onboarding"
  | "workspace_view";
export type DownloadDepthPreset = "1y" | "3y" | "all";
export type PriceScale = "linear" | "log";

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

export const TASK_STATUSES = ["queued", "running", "completed", "failed", "cancelled"] as const;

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
export const ASSET_NOTE_MAX_LENGTH = 2000;
export const ALERTABLE_ASSET_KINDS: readonly ChartAssetKind[] = ["horizontal_line", "rectangle", "anchored_vwap"];

export const MIN_PLAN_RR = 1.2;
export const TRADING_RISK_MIN_PCT = 0.01;
export const TRADING_RISK_MAX_PCT = 100;
export const TRADING_RISK_DEFAULT_PCT = 5;
export const CONDITIONAL_PLAN_SETUPS: readonly PlanSetup[] = ["breakout_retest", "failure_reversal"];
export const WORKFLOW_DEFAULT_SECONDS = {
  queue_timeout_seconds: 60,
  provider_request_timeout_seconds: 1800,
  analysis_global_timeout_seconds: 7200,
  gateway_sync_interval_seconds: 30,
} as const;
export const MARKET_DATA_BARS_MIN = 2;
export const MARKET_DATA_BARS_MAX = 1000000;
export const MARKET_DATA_DEPTH_PRESETS = ["1y", "3y", "all"] as const;
export const CHAT_ATTACHMENT_MAX_BYTES = 8388608;
export const CHAT_ATTACHMENT_MAX_PER_MESSAGE = 4;
export const CHAT_ATTACHMENT_MAX_TOTAL_BYTES = 20971520;
export const CHAT_ATTACHMENT_MIME_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;
export const UI_PREFERENCE_KEYS = [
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
] as const;
export const MAX_ANALYSIS_CUSTOM_INDICATORS = 16;
export const WARMUP_CONVERGENCE_MULTIPLIER = 3;
export const RESEARCH_BREADTH_BULL_MIN_PCT = 65;
export const RESEARCH_BREADTH_BEAR_MAX_PCT = 35;
export const RESEARCH_MIN_ANALOG_HISTORY_DAYS = 365;
export const RESEARCH_MIN_ANALOG_SAMPLE_COUNT = 5;
export const RESEARCH_MACRO_SYNC_FRESH_HOURS = 12;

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
export const TIMEFRAME_MS_BY_ID: Record<AnalysisTimeframe, number> = {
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
};
export const TIMEFRAME_GRID_ORIGIN_MS: Record<AnalysisTimeframe, number> = {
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
};

export type TechnicalInputSection = "technical_appendix" | "market_facts";
export type TechnicalInputAudience = "technical" | "all";
export const TECHNICAL_INPUT_SPECS = [
  {
    key: "price_structure",
    section: "technical_appendix",
    family: "structure",
    label: "价格与波动底座",
    members: "收盘基准价、止损标尺 ATR(14) 与 ATR%、结构状态、抗插针支撑区/阻力区",
  },
  {
    key: "multi_window_structure",
    section: "technical_appendix",
    family: "structure",
    label: "多窗口结构",
    members: "20/50/100/200 窗口区间、位置、突破状态与交替摆动链 HH/HL/LH/LL",
  },
  {
    key: "indicator_readings",
    section: "technical_appendix",
    family: "trend",
    label: "激活技术指标",
    members: "随「流派预设」四套组合或「自定义方案」自选指标与参数动态注入（支持 0 指标裸 K）",
  },
  {
    key: "divergence_readings",
    section: "technical_appendix",
    family: "momentum",
    label: "同源常规背离",
    members: "对本次激活且支持背离的振荡/量流序列按同源参数检测紧邻与就近匹配常规背离",
  },
  {
    key: "candle_signals",
    section: "market_facts",
    family: "pattern",
    label: "K 线形态",
    members: "内包/外包、长影、吞没、收近高低、十字星",
  },
] as const;
export const TECHNICAL_INPUT_AUDIENCE: Record<TechnicalInputSection, TechnicalInputAudience> = {
  technical_appendix: "technical",
  market_facts: "all",
};

export const DIGEST_UNCOVERED_SENTINEL = "uncovered";
export const OBSERVATION_ZONE_PLAN_BASIS = "execution_plan.entry_zone";
export const INVALIDATION_LEVEL_PLAN_BASIS = "execution_plan.invalidation_level";
