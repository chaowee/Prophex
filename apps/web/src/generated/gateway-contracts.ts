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
export type PlanTriggerState = "waiting" | "triggered" | "failed" | "missed";
export type PlanTargetSource =
  | "wide_structure"
  | "reference_timeframe"
  | "measured_move"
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
export type PriceAlertStatus = "armed" | "triggered" | "triggered_offline";
export type RecognitionCategory = "trend_channel" | "sr_fib" | "classic_pattern" | "signal_divergence";
export type RecognitionScale = "standard" | "macro";
export type RecognitionDirection = "bullish" | "bearish" | "neutral";
export type RecognitionState = "testing" | "active" | "breakout" | "retest" | "forming_prz";
export type RecognitionScanStatus = "ok" | "insufficient_bars" | "no_data";
export type HarmonicRatioKey = "ab_xa" | "bc_ab" | "cd_bc" | "ad_xa" | "cd_xc";
export type HarmonicFamily = "gartley" | "bat" | "butterfly" | "crab" | "deep_crab" | "shark" | "five_o" | "cypher";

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

export const INDICATOR_MAX_PARAM = 2000;
export interface IndicatorCatalogSpec {
  readonly id: IndicatorId;
  readonly label: string;
  readonly group: IndicatorGroup;
  readonly pane: IndicatorPane;
  readonly min_params: number;
  readonly max_params: number;
  readonly float_slots: readonly number[];
  readonly max_float: number | null;
  readonly default_params: readonly number[];
  readonly supports_divergence: boolean;
}
const INDICATOR_CATALOG_ROWS: ReadonlyArray<
  readonly [
    IndicatorId,
    string,
    IndicatorGroup,
    IndicatorPane,
    number,
    number,
    readonly number[],
    number | null,
    readonly number[],
    boolean,
  ]
> = [
  ["ma", "MA", "trend", "main", 1, 8, [], null, [20, 60, 120], false],
  ["ema", "EMA", "trend", "main", 1, 8, [], null, [20, 50, 144, 169, 200], false],
  ["sma", "SMA", "trend", "main", 2, 2, [], null, [12, 2], false],
  ["vwap", "VWAP", "trend", "main", 2, 2, [1], 50, [20, 2], false],
  ["boll", "BOLL", "trend", "main", 2, 2, [1], 50, [20, 2], false],
  ["kc", "KC", "trend", "main", 2, 2, [1], 50, [20, 1.5], false],
  ["dc", "DC", "trend", "main", 1, 1, [], null, [20], false],
  ["ichimoku", "Ichimoku", "trend", "main", 3, 3, [], null, [9, 26, 52], false],
  ["sar", "SAR", "trend", "main", 3, 3, [0, 1, 2], 100, [2, 2, 20], false],
  ["bbi", "BBI", "trend", "main", 4, 4, [], null, [3, 6, 12, 24], false],
  ["superTrend", "SuperTrend", "trend", "main", 2, 2, [1], 50, [10, 3], false],
  ["atr", "ATR", "trend", "sub", 1, 1, [], null, [14], false],
  ["dmi", "DMI", "trend", "sub", 2, 2, [], null, [14, 6], false],
  ["trix", "TRIX", "trend", "sub", 2, 2, [], null, [12, 9], false],
  ["dma", "DMA", "trend", "sub", 3, 3, [], null, [10, 50, 10], false],
  ["macd", "MACD", "oscillator", "sub", 3, 3, [], null, [12, 26, 9], true],
  ["rsi", "RSI", "oscillator", "sub", 1, 3, [], null, [14], true],
  ["stochRsi", "StochRSI", "oscillator", "sub", 4, 4, [], null, [14, 14, 3, 3], true],
  ["mfi", "MFI", "oscillator", "sub", 1, 1, [], null, [14], true],
  ["kdj", "KDJ", "oscillator", "sub", 3, 3, [], null, [9, 3, 3], true],
  ["cci", "CCI", "oscillator", "sub", 1, 1, [], null, [20], true],
  ["wr", "WR", "oscillator", "sub", 1, 6, [], null, [6, 10, 14], false],
  ["bias", "BIAS", "oscillator", "sub", 1, 6, [], null, [6, 12, 24], false],
  ["roc", "ROC", "oscillator", "sub", 2, 2, [], null, [12, 6], false],
  ["mtm", "MTM", "oscillator", "sub", 2, 2, [], null, [12, 6], false],
  ["psy", "PSY", "oscillator", "sub", 2, 2, [], null, [12, 6], false],
  ["cr", "CR", "oscillator", "sub", 5, 5, [], null, [26, 10, 20, 40, 60], false],
  ["brar", "BRAR", "oscillator", "sub", 1, 1, [], null, [26], false],
  ["emv", "EMV", "oscillator", "sub", 2, 2, [], null, [14, 9], false],
  ["ao", "AO", "oscillator", "sub", 2, 2, [], null, [5, 34], false],
  ["volume", "VOL", "volume", "sub", 0, 6, [], null, [5, 10, 20], false],
  ["cvd", "CVD", "volume", "sub", 0, 1, [], null, [20], true],
  ["obv", "OBV", "volume", "sub", 0, 1, [], null, [30], true],
  ["vr", "VR", "volume", "sub", 2, 2, [], null, [26, 6], true],
  ["pvt", "PVT", "volume", "sub", 0, 0, [], null, [], true],
];
export const INDICATOR_CATALOG: readonly IndicatorCatalogSpec[] = INDICATOR_CATALOG_ROWS.map(
  ([id, label, group, pane, min_params, max_params, float_slots, max_float, default_params, supports_divergence]) => ({
    id,
    label,
    group,
    pane,
    min_params,
    max_params,
    float_slots,
    max_float,
    default_params,
    supports_divergence,
  }),
);
export const PRESET_INDICATORS: ReadonlyArray<{ readonly type: IndicatorId; readonly params: readonly number[] }> = [
  { type: "ema", params: [20, 50, 144, 169, 200] },
  { type: "vwap", params: [20, 2] },
  { type: "boll", params: [20, 2] },
  { type: "kc", params: [20, 1.5] },
  { type: "macd", params: [12, 26, 9] },
  { type: "rsi", params: [14] },
  { type: "dmi", params: [14, 6] },
  { type: "cvd", params: [20] },
];
export const INDICATOR_PRESETS: Record<
  IndicatorPresetId,
  ReadonlyArray<{ readonly type: IndicatorId; readonly params: readonly number[] }>
> = {
  balanced: [
    { type: "ema", params: [20, 50, 144, 169, 200] },
    { type: "vwap", params: [20, 2] },
    { type: "boll", params: [20, 2] },
    { type: "kc", params: [20, 1.5] },
    { type: "macd", params: [12, 26, 9] },
    { type: "rsi", params: [14] },
    { type: "dmi", params: [14, 6] },
    { type: "cvd", params: [20] },
  ],
  trend_breakout: [
    { type: "ema", params: [20, 50, 144, 169, 200] },
    { type: "superTrend", params: [10, 3] },
    { type: "dc", params: [20] },
    { type: "atr", params: [14] },
    { type: "dmi", params: [14, 6] },
    { type: "macd", params: [12, 26, 9] },
    { type: "obv", params: [30] },
  ],
  range_reversion: [
    { type: "vwap", params: [20, 2] },
    { type: "boll", params: [20, 2] },
    { type: "rsi", params: [14] },
    { type: "stochRsi", params: [14, 14, 3, 3] },
    { type: "mfi", params: [14] },
    { type: "cci", params: [20] },
    { type: "cvd", params: [20] },
  ],
  orderflow_pa: [
    { type: "ema", params: [20, 200] },
    { type: "vwap", params: [20, 2] },
    { type: "cvd", params: [20] },
    { type: "obv", params: [30] },
  ],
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
