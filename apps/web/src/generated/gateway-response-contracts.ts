// 由 `pnpm run contracts:generate` 从 FastAPI OpenAPI 自动生成，请勿手改。

import type {
  AlignmentSide,
  AlignmentVsMain,
  AnalogPresetId,
  AnalysisStatus,
  AnalysisTimeframe,
  CandleSignalDirection,
  CandleSignalName,
  ChartAssetKind,
  CompletenessStatus,
  CoreWorkflowStep,
  CrowdingState,
  CrowdingVolatilityRegime,
  DailyHistoryFillStatus,
  DegradationKind,
  DepartureRetest,
  DirectionalBias,
  DivergenceKind,
  DominantFlowSide,
  DownloadDepthPreset,
  EmaTopology,
  EvidenceAlertSeverity,
  ExecutionPlanGrade,
  ExecutionPlanStatus,
  FlowState,
  HistoricalAnalogStatus,
  IndicatorDirection,
  IndicatorId,
  IndicatorMode,
  IndicatorPresetId,
  InvalidationDirection,
  LevelKind,
  LeverageRegime,
  MacroPressureLabel,
  MacroRegimeLabel,
  MarketBreadthStatus,
  MarketBreadthTag,
  MarketDataSource,
  MarketDirection,
  ModelConnectionStatus,
  NarrativeVerificationStatus,
  OutputLanguage,
  PartialReason,
  PercentileBasis,
  PlanCurrentPricingState,
  PlanMapAlignment,
  PlanRulingState,
  PlanSetup,
  PlanTargetRole,
  PlanTargetSource,
  PlanTriggerState,
  PositioningState,
  PriceAlertCondition,
  PriceAlertSourceKind,
  PriceAlertStatus,
  PriceAlertTriggerMode,
  PriceLadderRole,
  PricePositionSide,
  PriceScale,
  PromptTemplateGroupId,
  RecognitionCategory,
  RecognitionIntrabarStatus,
  RecognitionScale,
  RecognitionScanStatus,
  RecognitionState,
  ReferenceAlignment,
  ReportContentScope,
  ReportOutcomeStatus,
  ReportStatus,
  ReportUserDecisionStatus,
  ResearchDocumentStatus,
  ResearchEvidenceChartType,
  ResearchEvidenceKind,
  ResearchLensId,
  ResearchProvenanceSourceKind,
  ResearchPulsePillar,
  ResearchRunStatus,
  ResearchSourceHealth,
  ResearchSyncJobKind,
  ResearchSyncJobSourceStatus,
  ResearchSyncJobStage,
  ResearchSyncJobStatus,
  ResearchUpstreamSource,
  RoleProfileId,
  RuntimeMode,
  SegmentLocation,
  SessionFlowStatus,
  SessionName,
  SignalCategory,
  SignalStrength,
  SpotPerpFlowState,
  StatusCode,
  StrategicGuardrailStatus,
  StrategicZoneRole,
  TaskStatus,
  ThinkingLevel,
  TradeBias,
  TradeDirection,
  VisibilityMode,
  VolumeBandKind,
  VolumeProfileStatus,
  VolumeProfileZoneKind,
  WindowGapReason,
} from "./gateway-contracts";

export interface PriceAlertItem {
  alert_id: string;
  symbol: string;
  timeframe: AnalysisTimeframe;
  source_kind: PriceAlertSourceKind;
  asset_id?: string | null;
  report_id?: string | null;
  plan_id?: string | null;
  target_role?: string | null;
  label: string;
  trigger_mode: PriceAlertTriggerMode;
  condition: PriceAlertCondition;
  price_low: string;
  price_high: string;
  status: PriceAlertStatus;
  acknowledged: boolean;
  last_seen_price?: string | null;
  triggered_price?: string | null;
  triggered_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ReportPlanOutcomeResponse {
  report_id: string;
  symbol: string;
  timeframe?: string | null;
  plan_id?: string | null;
  direction?: TradeDirection | null;
  setup?: PlanSetup | null;
  status: ReportOutcomeStatus;
  invalidation_before_entry: boolean;
  tp1_reached: boolean;
  entry_zone?: string | null;
  entry_price?: string | null;
  invalidation_level?: string | null;
  tp1_price?: string | null;
  tp2_price?: string | null;
  runner_price?: string | null;
  as_of?: string | null;
  evaluated_through?: string | null;
  bars_evaluated: number;
  entry_triggered_at?: string | null;
  resolved_at?: string | null;
  latest_price?: string | null;
  realized_r?: string | null;
  blended_realized_r?: string | null;
  blended_split_weights?: number[] | null;
  unrealized_r?: string | null;
  mfe_r?: string | null;
  mae_r?: string | null;
  note_code?: string | null;
}

export interface SignalEventResponse {
  indicator: string;
  category: SignalCategory;
  direction: DirectionalBias;
  strength?: SignalStrength | null;
  value?: string | null;
  basis: string;
  timeframe: string;
}

export interface PersonaViewPointResponse {
  point: string;
  evidence?: string | null;
}

export interface PersonaViewResponse {
  persona: string;
  direction: string;
  confidence?: number | null;
  summary_short?: string | null;
  key_points: PersonaViewPointResponse[];
  risks: string[];
  cited_asset_ids?: string[];
  winner?: TradeBias | null;
  selected_plan?: string | null;
  reasoning?: string | null;
  bull_fatal_flaw?: string | null;
  bear_fatal_flaw?: string | null;
}

export interface ReportDigestSections {
  market_structure?: string[] | null;
  flow_and_positioning?: string[] | null;
  ic_verdict?: string[] | null;
  execution_and_risk?: string[] | null;
  historical_comparison_summary?: string | null;
}

export interface PriceLadderItemResponse {
  price: string;
  range_text?: string | null;
  roles: PriceLadderRole[];
  label_hint?: string | null;
  distance_pct?: number | null;
  side: PricePositionSide;
}

export interface ReportPositionResult {
  bias: TradeBias;
  entry_price_hint?: string | null;
  stop_loss_hint?: string | null;
  target_price_hint?: string | null;
  risk_per_unit?: string | null;
  rr?: string | null;
  watch_only_reason?: string | null;
  account_capital: string;
  risk_per_trade: string;
  max_loss_amount: string;
  suggested_notional: string;
  suggested_size: string;
  summary: string;
}

export interface ReportBackgroundProvenance {
  timeframe: string;
  roles: string[];
  as_of?: string | null;
  data_source: string;
}

export interface ReportDegradation {
  stage_id: string;
  kind: DegradationKind;
  reason?: string | null;
  missing_sources: number;
  wait_ms?: number | null;
  timeframe?: string | null;
}

export interface ReportRecognizedStructureEntry {
  item_id: string;
  category: string;
  family: string;
  direction: string;
  state?: string | null;
  title: string;
  freshness_label?: string | null;
  bars_ago?: number;
  score?: number | null;
  reference_price?: string | null;
  confluence_note?: string | null;
}

export interface ReportUserDecisionResponse {
  report_id: string;
  status: ReportUserDecisionStatus;
  note?: string | null;
  updated_at: string;
}

export interface AlignmentReading {
  alignment: ReferenceAlignment;
  score: number | null;
  detail: AlignmentTimeframe[];
}

export interface AlignmentTimeframe {
  timeframe: string;
  side: AlignmentSide;
  ema_topology: EmaTopology;
  alignment_vs_main: AlignmentVsMain;
}

export interface AnalysisReport {
  report_id: string;
  task_id: string;
  symbol: string;
  document_no: string | null;
  status: ReportStatus;
  output_language: OutputLanguage;
  content_scope: ReportContentScope | null;
  created_at: string;
  updated_at: string;
  summary: ReportSummary | null;
  digest: ReportDigestSections | null;
  structured_levels: StructuredLevels | null;
  price_ladder: PriceLadderItemResponse[];
  signal_events: SignalEventResponse[];
  persona_views: PersonaViewResponse[];
  sentiment_states: SentimentStates | null;
  execution_plans: ExecutionPlans | null;
  segment_context: SegmentContext | null;
  timeframe_alignment: TimeframeAlignment | null;
  position_result: ReportPositionResult | null;
  quality_score: QualityScore | null;
  quality_issues: QualityIssue[];
  data_quality: ReportDataQuality | null;
  derivatives_context: DerivativeMarketContext | null;
  reference: ReportReference | null;
  partial_reason: PartialReason | null;
  failed_stage: string | null;
  degraded_stages: string[];
  provenance: ReportInputProvenance | null;
  live_price: string | null;
  live_price_at: string | null;
  older_report_id: string | null;
  newer_report_id: string | null;
  strategic_anchor_id: string | null;
  strategic_anchor_title: string | null;
  strategic_anchor_bias: string | null;
  strategic_tension: string | null;
  user_decision: ReportUserDecisionResponse | null;
}

export interface ChartAnchor {
  time: string | null;
  price: string | null;
}

export interface ChartAssetCreateRequest {
  symbol: string;
  asset_id: string | null;
  kind: ChartAssetKind;
  anchors: ChartAnchor[];
  style: Record<string, unknown>;
  note: string | null;
  visibility_mode: VisibilityMode;
  visibility_timeframes: string[];
  visibility_start_at: string | null;
  visibility_end_at: string | null;
}

export interface ChartAssetPayload {
  kind: ChartAssetKind;
  anchors: ChartAnchor[];
  style: Record<string, unknown>;
  note: string | null;
  visibility_mode: VisibilityMode;
  visibility_timeframes: string[];
  visibility_start_at: string | null;
  visibility_end_at: string | null;
}

export interface ChartAssetResponse {
  kind: ChartAssetKind;
  anchors: ChartAnchor[];
  style: Record<string, unknown>;
  note: string | null;
  visibility_mode: VisibilityMode;
  visibility_timeframes: string[];
  visibility_start_at: string | null;
  visibility_end_at: string | null;
  asset_id: string;
  symbol: string;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  version: number;
}

export interface ChartAssetRestoreResponse {
  kind: ChartAssetKind;
  anchors: ChartAnchor[];
  style: Record<string, unknown>;
  note: string | null;
  visibility_mode: VisibilityMode;
  visibility_timeframes: string[];
  visibility_start_at: string | null;
  visibility_end_at: string | null;
  asset_id: string;
  symbol: string;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
  version: number;
  restored_paused_alerts: number;
}

export interface ChartAssetUpdateRequest {
  kind: ChartAssetKind;
  anchors: ChartAnchor[];
  style: Record<string, unknown>;
  note: string | null;
  visibility_mode: VisibilityMode;
  visibility_timeframes: string[];
  visibility_start_at: string | null;
  visibility_end_at: string | null;
  version: number | null;
}

export interface ChartToolPreferenceRequest {
  style: Record<string, unknown>;
}

export interface ChartToolPreferenceResponse {
  style: Record<string, unknown>;
  tool: ChartAssetKind;
  updated_at: string;
}

export interface ChatAttachmentModel {
  attachment_id: string;
  mime: string;
  width: number;
  height: number;
  bytes: number;
  name: string;
}

export interface ChatContextBreakdown {
  system_tokens: number;
  tools_tokens: number;
  message_tokens: number;
  other_tokens: number;
}

export interface ChatContextMeasured {
  seq: number | null;
  turn_id: string | null;
  step: number | null;
  prompt_tokens: number;
  cache_hit_tokens: number | null;
  cache_miss_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
}

export interface ChatContextUsage {
  model: string;
  context_window: number;
  max_output_tokens: number;
  projection_threshold_tokens: number | null;
  projected_tokens: number;
  percent: number;
  basis: "provider+delta";
  breakdown: ChatContextBreakdown;
  cache_hit_pct: number | null;
  measured: ChatContextMeasured;
}

export interface ChatDeleteResponse {
  deleted: boolean;
}

export interface ChatMessageEditRequest {
  content: string;
  workspace_symbol: string | null;
  workspace_timeframe: string | null;
}

export interface ChatMessagePostRequest {
  content: string;
  referenced_report_ids: string[];
  attachment_ids: string[];
  language: string | null;
  workspace_symbol: string | null;
  workspace_timeframe: string | null;
}

export interface ChatMessagesResponse {
  items: (
    | ChatUiUserMessage
    | ChatUiAssistantMessage
    | ChatUiCompactionSeparator
    | ChatUiGenerating
    | ChatUiErrorItem
    | ChatUiTurnNotice
  )[];
  referenced_reports: Record<string, string>;
  retryable_turn_id: string | null;
  context: ChatContextUsage | null;
}

export interface ChatModelSettings {
  model: string;
  thinking_level: ThinkingLevel;
}

export interface ChatSessionCreateRequest {
  session_id: string | null;
  title: string | null;
  model: string | null;
  web_enabled: boolean | null;
}

export interface ChatSessionModel {
  session_id: string;
  title: string;
  model: string;
  web_enabled: boolean;
  has_active_turn: boolean;
  created_at: string;
  updated_at: string;
}

export interface ChatSessionPatchRequest {
  title: string | null;
  model: string | null;
  web_enabled: boolean | null;
}

export interface ChatStopResponse {
  stopped: boolean;
}

export interface ChatToolTraceItem {
  call_id: string;
  name: string;
  arguments_summary: string;
  is_error: boolean;
  as_of: string | null;
  source: string | null;
  truncated: boolean;
  result_preview: string | null;
}

export interface ChatUiAssistantMessage {
  kind: "assistant";
  seq: number;
  message_id: string;
  turn_id: string;
  text: string;
  thinking: string | null;
  tool_trace: ChatToolTraceItem[];
  finish_reason: string | null;
  partial: boolean;
}

export interface ChatUiCompactionSeparator {
  kind: "compaction";
  seq: number;
  summary: string;
  shadowed_count: number;
}

export interface ChatUiErrorItem {
  kind: "error";
  seq: number;
  turn_id: string | null;
  code: string;
  message: string;
}

export interface ChatUiGenerating {
  kind: "generating";
  seq: number;
  turn_id: string;
  model: string | null;
  text: string;
  thinking: string;
  text_revision: number;
  thinking_revision: number;
}

export interface ChatUiTurnNotice {
  kind: "turn_notice";
  seq: number;
  turn_id: string;
  status: "cancelled" | "interrupted";
  message: string;
}

export interface ChatUiUserMessage {
  kind: "user";
  seq: number;
  message_id: string;
  turn_id: string;
  content: string;
  referenced_report_ids: string[];
  attachments: ChatAttachmentModel[];
  edited: boolean;
}

export interface CrossAssetCorrelationItem {
  asset_id: string;
  label: string;
  corr_recent_20d: number | null;
  corr_baseline_120d: number | null;
  shift: number | null;
  drawdown_from_high_pct: number | null;
}

export interface CyclePositionSummary {
  symbol: string;
  close: number | null;
  ma200: number | null;
  ma200_deviation_pct: number | null;
  drawdown_from_high_pct: number | null;
  realized_vol_20d_pct: number | null;
  realized_vol_90d_pct: number | null;
  bars_covered: number;
}

export interface DailyHistoryFillResponse {
  symbol: string;
  status: DailyHistoryFillStatus;
  bars_stored: number;
  history_days_covered: number;
  detail: string | null;
}

export interface DataEnvelope_AnalysisReport_ {
  data: AnalysisReport;
}

export interface DataEnvelope_ChartAssetResponse_ {
  data: ChartAssetResponse;
}

export interface DataEnvelope_ChartAssetRestoreResponse_ {
  data: ChartAssetRestoreResponse;
}

export interface DataEnvelope_ChartToolPreferenceResponse_ {
  data: ChartToolPreferenceResponse;
}

export interface DataEnvelope_ChatAttachmentModel_ {
  data: ChatAttachmentModel;
}

export interface DataEnvelope_ChatDeleteResponse_ {
  data: ChatDeleteResponse;
}

export interface DataEnvelope_ChatMessagesResponse_ {
  data: ChatMessagesResponse;
}

export interface DataEnvelope_ChatSessionModel_ {
  data: ChatSessionModel;
}

export interface DataEnvelope_ChatStopResponse_ {
  data: ChatStopResponse;
}

export interface DataEnvelope_DebugIndicatorsResponse_ {
  data: DebugIndicatorsResponse;
}

export interface DataEnvelope_DiagnosticsSummary_ {
  data: DiagnosticsSummary;
}

export interface DataEnvelope_MarketChartResponse_ {
  data: MarketChartResponse;
}

export interface DataEnvelope_MarketDataEarliestKnownProbe_ {
  data: MarketDataEarliestKnownProbe;
}

export interface DataEnvelope_MarketDownloadJob_ {
  data: MarketDownloadJob;
}

export interface DataEnvelope_MarketStorageReport_ {
  data: MarketStorageReport;
}

export interface DataEnvelope_MarketStoreDeleteResult_ {
  data: MarketStoreDeleteResult;
}

export interface DataEnvelope_MarketSymbolDetail_ {
  data: MarketSymbolDetail;
}

export interface DataEnvelope_MigrationsStatus_ {
  data: MigrationsStatus;
}

export interface DataEnvelope_NetworkReconnectResponse_ {
  data: NetworkReconnectResponse;
}

export interface DataEnvelope_PriceAlertAcknowledgeAllResponse_ {
  data: PriceAlertAcknowledgeAllResponse;
}

export interface DataEnvelope_PriceAlertResponse_ {
  data: PriceAlertItem;
}

export interface DataEnvelope_RecognitionScanResponse_ {
  data: RecognitionScanResponse;
}

export interface DataEnvelope_ReportDeleteResponse_ {
  data: ReportDeleteResponse;
}

export interface DataEnvelope_ReportPlanOutcome_ {
  data: ReportPlanOutcomeResponse;
}

export interface DataEnvelope_ReportUserDecision_ {
  data: ReportUserDecisionResponse;
}

export interface DataEnvelope_ResearchCockpitResponse_ {
  data: ResearchCockpitResponse;
}

export interface DataEnvelope_ResearchContextBundleResponse_ {
  data: ResearchContextBundleResponse;
}

export interface DataEnvelope_ResearchDeleteResponse_ {
  data: ResearchDeleteResponse;
}

export interface DataEnvelope_ResearchDocument_ {
  data: ResearchDocument;
}

export interface DataEnvelope_ResearchRunStatusResponse_ {
  data: ResearchRunStatusResponse;
}

export interface DataEnvelope_ResearchSyncJob_ {
  data: ResearchSyncJob;
}

export interface DataEnvelope_RuntimeEventList_ {
  data: RuntimeEventList;
}

export interface DataEnvelope_RuntimeStatus_ {
  data: RuntimeStatus;
}

export interface DataEnvelope_SettingsData_ {
  data: SettingsData;
}

export interface DataEnvelope_StrategicAnchorCard_ {
  data: StrategicAnchorCard;
}

export interface DataEnvelope_TaskCreateResponse_ {
  data: TaskCreateResponse;
}

export interface DataEnvelope_Task_ {
  data: Task;
}

export interface DataEnvelope_TraySummaryResponse_ {
  data: TraySummaryResponse;
}

export interface DataEnvelope_UiPreferenceRecord_ {
  data: UiPreferenceRecord;
}

export interface DataEnvelope_Union_MarketDownloadJob__NoneType__ {
  data: MarketDownloadJob | null;
}

export interface DataEnvelope_Union_ResearchRunStatusResponse__NoneType__ {
  data: ResearchRunStatusResponse | null;
}

export interface DataEnvelope_Union_ResearchSyncJob__NoneType__ {
  data: ResearchSyncJob | null;
}

export interface DataEnvelope_Union_Task__NoneType__ {
  data: Task | null;
}

export interface DataEnvelope_bool_ {
  data: boolean;
}

export interface DebugIndicatorCoverage {
  key: string;
  compared: string[];
  excluded_detail: string | null;
}

export interface DebugIndicatorEntry {
  value: number | null;
  previous_value: number | null;
  min_value: number | null;
  max_value: number | null;
  valid_bars: number;
  warmup_bars: number;
  status: "ready" | "warming_up";
}

export interface DebugIndicatorsResponse {
  symbol: string;
  timeframe: string;
  indicator_mode: IndicatorMode;
  candle_count: number;
  last_bar_ts: string | null;
  ready_count: number;
  warming_up_count: number;
  indicators: Record<string, DebugIndicatorEntry>;
  coverage: DebugIndicatorCoverage[];
}

export interface DeepSeekModelSettings_Input {
  provider_id: "deepseek";
  model: string;
  runtime_status: ModelConnectionStatus;
  api_key_present: boolean;
  api_key: string | null;
  available_models: string[];
  error_message: string | null;
  last_checked_at: string | null;
  base_url: string;
  thinking_level: ThinkingLevel;
  output_format: "json";
}

export interface DeepSeekModelSettings_Output {
  provider_id: "deepseek";
  model: string;
  runtime_status: ModelConnectionStatus;
  api_key_present: boolean;
  api_key: string | null;
  available_models: string[];
  error_message: string | null;
  last_checked_at: string | null;
  base_url: string;
  thinking_level: ThinkingLevel;
  output_format: "json";
}

export interface DeribitOptionWallSnapshot {
  currency: string;
  status: ResearchSourceHealth;
  captured_at: string | null;
  underlying_price: number | null;
  total_call_oi: number;
  total_put_oi: number;
  put_call_ratio: number | null;
  avg_mark_iv: number | null;
  top_put_strikes: OptionStrikeWall[];
  top_call_strikes: OptionStrikeWall[];
  strike_distribution: OptionStrikeWall[];
  major_expiries: OptionExpirySummary[];
  error_detail: string | null;
}

export interface DerivativeMarketContext {
  symbol: string;
  collected_at: string;
  funding_observation_window: string;
  open_interest_observation_windows: Record<string, string>;
  premium_observation_window: string;
  funding_rate: string | null;
  funding_rate_previous: string | null;
  funding_rate_24h_mean: string | null;
  funding_rate_24h_change_bps: string | null;
  funding_rate_change_bps: string | null;
  open_interest: string | null;
  open_interest_previous: string | null;
  open_interest_change_pct: string | null;
  open_interest_horizons: Record<string, string>;
  coin_open_interest: string | null;
  coin_open_interest_previous: string | null;
  coin_open_interest_change_pct: string | null;
  coin_open_interest_horizons: Record<string, string>;
  spot_perp_context: SpotPerpFlowContext | null;
  price_change_horizons: Record<string, string>;
  global_long_short_ratio: string | null;
  global_long_short_ratio_previous: string | null;
  global_long_short_ratio_window_percentile: string | null;
  top_trader_long_short_account_ratio: string | null;
  top_trader_long_short_position_ratio: string | null;
  top_trader_long_short_position_ratio_window_percentile: string | null;
  taker_buy_sell_ratio_1h: string | null;
  taker_buy_sell_ratio_1h_window_percentile: string | null;
  taker_buy_sell_ratio: string | null;
  mark_price: string | null;
  index_price: string | null;
  premium_index: string | null;
  premium_index_24h_mean: string | null;
  premium_index_24h_change_bps: string | null;
  premium_index_trend: IndicatorDirection | "unavailable";
  global_long_short_ratio_change_pct: string | null;
  taker_buy_sell_ratio_change_pct: string | null;
  funding_window_mean: string | null;
  open_interest_window_mean: string | null;
  global_long_short_ratio_window_mean: string | null;
  taker_buy_sell_ratio_window_mean: string | null;
  sentiment_direction: DirectionalBias;
  sentiment_direction_capped: boolean;
  crowding_high_pct: string | null;
  crowding_low_pct: string | null;
  realized_vol_percentile: string | null;
  crowding_volatility_regime: CrowdingVolatilityRegime | null;
  crowding_state: CrowdingState | null;
  crowding_basis: PercentileBasis | null;
  crowding_sample_size: number | null;
  sentiment_data_completeness: number | null;
  sentiment_collection_status: CompletenessStatus;
  sentiment_missing_sources: string[];
  sentiment_wait_ms: number | null;
  sentiment_evidence: string[];
  sentiment_debug: Record<string, string>;
}

export interface DiagnosticCheck {
  check_id: string;
  status: "ok" | "attention" | "fail";
  detail: string;
  checked_at?: string | null;
  reason?: string | null;
}

export interface DiagnosticsExportResponse {
  ok: boolean;
  message: string;
  file_path: string;
}

export interface DiagnosticsSummary {
  overall_status: "ok" | "attention" | "fail";
  updated_at: string | null;
  checks: DiagnosticCheck[];
  market_egress?: MarketEgressSnapshot | null;
}

export interface DivergenceOpposesPenaltyReason {
  kind: "divergence_opposes_direction";
  divergence_kind: DivergenceKind;
  indicator: string;
  bars_ago: number;
}

export interface ExecutionPlan {
  direction: TradeDirection;
  plan_id: string | null;
  setup: PlanSetup | null;
  entry_zone: string | null;
  entry_price_hint: string | null;
  stop_loss: string | null;
  invalidation_level: string | null;
  targets: string[];
  target_refs: PlanTargetRef[];
  selected_target: string | null;
  rr: string | null;
  grade: ExecutionPlanGrade;
  status: ExecutionPlanStatus;
  trigger_price: string | null;
  trigger_state: PlanTriggerState | null;
  current_price: string | null;
  current_rr: string | null;
  current_grade: ExecutionPlanGrade | null;
  current_pricing_state: PlanCurrentPricingState | null;
  structure_penalty: ExecutionPlanStructurePenalty | null;
  rationale: string | null;
  watch_only_reason: string | null;
}

export interface ExecutionPlanStructurePenalty {
  action: "downgrade" | "caution";
  from_grade: ExecutionPlanGrade;
  to_grade: ExecutionPlanGrade;
  reasons: (
    | StopDistancePenaltyReason
    | TargetInsideBandPenaltyReason
    | TargetCrossesPocPenaltyReason
    | DivergenceOpposesPenaltyReason
  )[];
}

export interface ExecutionPlans {
  long_plan: ExecutionPlan | null;
  short_plan: ExecutionPlan | null;
  selected_direction: TradeBias;
  ruling_state: PlanRulingState;
  candidates: ExecutionPlan[];
  selected_plan: string | null;
  plan_map: PlanMap | null;
  resting_plan_id: string | null;
  resting_plan: ExecutionPlan | null;
  resting_plan_map: PlanMap | null;
}

export interface HTTPValidationError {
  detail: ValidationError[];
}

export interface HistoricalAnalogMatch {
  trigger_date: string;
  trigger_close: number;
  return_7d_pct: number | null;
  return_30d_pct: number | null;
  return_90d_pct: number | null;
  retested_within_30d: boolean | null;
  mae_30d_pct: number | null;
  mfe_90d_pct: number | null;
  failed_90d: boolean;
}

export interface HistoricalAnalogSummary {
  symbol: string;
  preset: AnalogPresetId;
  rule_description: string;
  status: HistoricalAnalogStatus;
  history_days_covered: number;
  min_history_days_required: number;
  sample_count: number;
  min_samples_required: number;
  win_rate_30d_pct: number | null;
  win_rate_90d_pct: number | null;
  median_return_30d_pct: number | null;
  median_return_90d_pct: number | null;
  retest_rate_30d_pct: number | null;
  median_mae_30d_pct: number | null;
  median_mfe_90d_pct: number | null;
  failed_sample_dates: string[];
  matches: HistoricalAnalogMatch[];
  as_of: string | null;
}

export interface IndicatorSpec {
  type: IndicatorId;
  params: number[];
}

export interface ListEnvelope_ChartAssetResponse_ {
  items: ChartAssetResponse[];
  total: number;
}

export interface ListEnvelope_ChartToolPreferenceResponse_ {
  items: ChartToolPreferenceResponse[];
  total: number;
}

export interface ListEnvelope_ChatSessionModel_ {
  items: ChatSessionModel[];
  total: number;
}

export interface ListEnvelope_MarketDataCoverage_ {
  items: MarketDataCoverage[];
  total: number;
}

export interface ListEnvelope_MarketSymbolListItem_ {
  items: MarketSymbolListItem[];
  total: number;
}

export interface ListEnvelope_PriceAlertResponse_ {
  items: PriceAlertItem[];
  total: number;
}

export interface ListEnvelope_ReportListItem_ {
  items: ReportListItem[];
  total: number;
}

export interface ListEnvelope_ResearchDocumentSummaryItem_ {
  items: ResearchDocumentSummaryItem[];
  total: number;
}

export interface ListEnvelope_StrategicAnchorCard_ {
  items: StrategicAnchorCard[];
  total: number;
}

export interface ListEnvelope_SystemLogEntry_ {
  items: SystemLogEntry[];
  total: number;
}

export interface ListEnvelope_UiPreferenceRecord_ {
  items: UiPreferenceRecord[];
  total: number;
}

export interface MacroMetricReading {
  series_id: string;
  source: ResearchUpstreamSource;
  label: string;
  latest_date: string | null;
  value: string | null;
  change_20d: string | null;
  percentile_252d: number | null;
  unit: string | null;
}

export interface MacroRegimeSnapshot {
  as_of: string;
  regime: MacroRegimeLabel;
  pressure: MacroPressureLabel;
  summary: string;
  metrics: MacroMetricReading[];
  correlations: CrossAssetCorrelationItem[];
  sources: MacroSourceStatusItem[];
  data_gaps: string[];
}

export interface MacroSourceStatusItem {
  source: ResearchUpstreamSource;
  health: ResearchSourceHealth;
  last_success_at: string | null;
  latest_data_date: string | null;
  last_error_code: string | null;
  last_error_detail: string | null;
  cooldown_until: string | null;
}

export interface MarketBadge {
  label: string;
  value: string;
}

export interface MarketBreadthCandidate {
  symbol: string;
  in_watchlist: boolean;
  last_price: number;
  change_24h_pct: number;
  quote_volume_24h: number;
  funding_rate: number | null;
  rs_7d_vs_btc_pct: number | null;
  rs_30d_vs_btc_pct: number | null;
  rvol_20d: number | null;
  above_ma20: boolean | null;
  above_ma50: boolean | null;
  divergence_note: string | null;
  spot_perp_state: string | null;
  tag: MarketBreadthTag;
}

export interface MarketBreadthSummary {
  status: MarketBreadthStatus;
  captured_at: string | null;
  universe_size: number;
  advancing_pct: number | null;
  median_change_24h_pct: number | null;
  median_funding_rate: number | null;
  btc_volume_share_pct: number | null;
  above_ma20_pct: number | null;
  regime_note: string | null;
  candidates: MarketBreadthCandidate[];
  error_detail: string | null;
}

export interface MarketChartCoverage {
  missing: MarketChartGap[];
}

export interface MarketChartGap {
  start: string;
  missing: number;
  reason: WindowGapReason;
}

export interface MarketChartPoint {
  ts: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string;
  quote_volume: string | null;
  trade_count: number | null;
  taker_buy_base_volume: string | null;
  taker_buy_quote_volume: string | null;
}

export interface MarketChartResponse {
  symbol: string;
  timeframe: string;
  points: MarketChartPoint[];
  data_source: MarketDataSource;
  market_available: boolean;
  status_message: string | null;
  status_code: StatusCode | null;
  snapshot_at: string | null;
  refreshed_at: string | null;
  coverage: MarketChartCoverage | null;
}

export interface MarketDataCoverage {
  symbol: string;
  file_bytes: number | null;
  timeframes: MarketDataCoverageEntry[];
}

export interface MarketDataCoverageEntry {
  timeframe: string;
  covered_from: number | null;
  covered_to: number | null;
  missing_bars: number | null;
  upstream_empty_bars: number | null;
  earliest_known_epoch: number | null;
  window_depth: MarketDataWindowDepth | null;
}

export interface MarketDataDepth {
  preset: DownloadDepthPreset | null;
  bars: number | null;
  start_epoch: number | null;
}

export interface MarketDataEarliestKnownProbe {
  symbol: string;
  timeframe: string;
  probed: boolean;
  probed_earliest_epoch: number | null;
  earliest_known_epoch: number | null;
}

export interface MarketDataEarliestKnownRequest {
  symbol: string;
  timeframe: string;
}

export interface MarketDataWindowDepth {
  requested_bars: number;
  available_bars: number;
  unreachable_bars: number;
  upstream_empty_bars: number;
}

export interface MarketDownloadEntry {
  symbol: string;
  timeframe: string;
  status: "pending" | "running" | "done" | "failed";
  start_epoch: number;
  end_epoch: number;
  covered_from: number | null;
  covered_to: number | null;
  missing_bars: number;
  fetched_bars: number;
  error: string | null;
}

export interface MarketDownloadJob {
  job_id: string;
  status: "pending" | "running" | "done" | "failed" | "cancelled";
  entries: MarketDownloadEntry[];
  created_at: string;
  updated_at: string;
}

export interface MarketDownloadRequest {
  symbols: string[];
  timeframes: string[];
  depth: MarketDataDepth;
}

export interface MarketEgressSnapshot {
  mode: "direct" | "proxy";
  proxy_url: string | null;
}

export interface MarketLevel {
  label: string;
  value: string;
}

export interface MarketLevelReadout {
  kind: LevelKind;
  price: string;
  time: string;
  window_start: string | null;
  window_end: string | null;
  window_bars: number | null;
  value_area_pct: number | null;
  state: string | null;
}

export interface MarketSnapshot {
  price: string;
  badges: MarketBadge[];
  levels: MarketLevel[];
}

export interface MarketStorageReport {
  total_bytes: number;
  free_bytes: number | null;
  threshold_bytes: number;
  low_space: boolean | null;
  stores: MarketStoreEntry[];
}

export interface MarketStoreDeleteResult {
  symbol: string;
  reclaimed_bytes: number;
}

export interface MarketStoreEntry {
  symbol: string;
  bytes: number;
  in_watchlist: boolean;
}

export interface MarketSymbolDetail {
  symbol: string;
  header: MarketSymbolHeader;
  market: MarketSnapshot;
  data_source: MarketDataSource;
  market_available: boolean;
  status_message: string | null;
  status_code: StatusCode | null;
  snapshot_at: string | null;
  refreshed_at: string | null;
}

export interface MarketSymbolHeader {
  title: string;
  meta: string;
}

export interface MarketSymbolListItem {
  symbol: string;
  price: string;
  change_24h: string;
  analysis_status: AnalysisStatus;
  direction: MarketDirection | null;
  last_conclusion_at: string | null;
  data_source: MarketDataSource;
  market_available: boolean;
  status_message: string | null;
  status_code: StatusCode | null;
}

export interface MigrationsStatus {
  app_version: string;
  schema_version: number;
  status: "up_to_date" | "migration_failed";
  last_migrated_at: string;
  message: string;
}

export interface ModelProbeRequest {
  model: string | null;
  base_url: string | null;
  thinking_level: ThinkingLevel | null;
  api_key: string | null;
}

export interface NetworkReconnectResponse {
  proxy: string;
  proxy_generation: number;
  egress_changed: boolean;
  market_status: "ok" | "attention" | "fail";
  market_detail: string;
  market_retry_after_seconds: number | null;
  model_status: string;
  model_error: string | null;
}

export interface ObjectiveCandleSignal {
  name: CandleSignalName;
  active: boolean;
  direction: CandleSignalDirection;
}

export interface ObjectiveFactsEnvelope {
  items: ObjectiveFactsLaneResponse[];
  unavailable: AnalysisTimeframe[];
}

export interface ObjectiveFactsLaneResponse {
  timeframe: AnalysisTimeframe;
  as_of: string | null;
  data_source: MarketDataSource;
  levels: MarketLevelReadout[];
  unavailable_levels: LevelKind[];
  candle_signals: ObjectiveCandleSignal[];
}

export interface OperationResponse {
  ok: boolean;
  message: string;
}

export interface OptionExpirySummary {
  expiry_date: string;
  total_oi: number;
  call_oi: number;
  put_oi: number;
}

export interface OptionStrikeWall {
  strike: number;
  call_oi: number;
  put_oi: number;
  total_oi: number;
}

export interface PlanMap {
  plan_id: string;
  direction: TradeDirection;
  management_timeframe: string;
  objective_timeframe: string | null;
  entry_price: string | null;
  stop_loss: string | null;
  targets: PlanMapTarget[];
  alignment: PlanMapAlignment;
  notes: string[];
}

export interface PlanMapTarget {
  role: PlanTargetRole;
  price: string;
  source: PlanTargetSource;
  timeframe: string | null;
  rr: string | null;
  note: string | null;
}

export interface PlanTargetRef {
  price: string;
  source: PlanTargetSource;
  timeframe: string | null;
  note: string | null;
}

export interface PositionInputs {
  account_capital: string;
  risk_per_trade: string | null;
}

export interface PriceAlertAcknowledgeAllResponse {
  acknowledged_count: number;
}

export interface PriceAlertCreateRequest {
  symbol: string;
  timeframe: AnalysisTimeframe;
  source_kind: PriceAlertSourceKind;
  asset_id: string | null;
  report_id: string | null;
  plan_id: string | null;
  target_role: string | null;
  label: string;
  trigger_mode: PriceAlertTriggerMode;
  condition: PriceAlertCondition;
  price_low: string;
  price_high: string | null;
}

export interface PromptTemplateSettings {
  template_id: string;
  group: PromptTemplateGroupId;
  title: string;
  description: string;
  boundary_copy: string;
  default_template: string;
}

export interface QualityIssue {
  type: string;
  severity: string;
  detail: string;
  location: string | null;
}

export interface QualityScore {
  overall: number;
  dimensions: Record<string, number>;
}

export interface RecognitionItem {
  item_id: string;
  category: RecognitionCategory;
  family: string;
  direction: DirectionalBias;
  state: RecognitionState;
  title: string;
  freshness_label: string;
  evidence: string;
  confluence_note: string | null;
  bars_ago: number;
  score: number;
  focus_start_time: string;
  focus_end_time: string;
  reference_price: string | null;
  intrabar_status: RecognitionIntrabarStatus;
  intrabar_note: string | null;
  preview_draft: ChartAssetPayload;
  adopt_draft: ChartAssetPayload;
}

export interface RecognitionScanResponse {
  symbol: string;
  timeframe: string;
  scale: RecognitionScale;
  status: RecognitionScanStatus;
  as_of: string | null;
  bars_scanned: number;
  min_bars_required: number;
  items: RecognitionItem[];
}

export interface ReferenceTimeframePosition {
  timeframe: string;
  location: SegmentLocation;
}

export interface ReportCanvasCitation {
  persona: string;
  via: ("structured" | "evidence")[];
}

export interface ReportCanvasEvidence {
  entries: ReportCanvasEvidenceEntry[];
  uncited_asset_ids: string[];
}

export interface ReportCanvasEvidenceEntry {
  asset_id: string;
  kind: string;
  readout: "fibonacci" | "geometry" | "none";
  readout_status: "ok" | "partial" | "unavailable" | null;
  unavailable_reason: string | null;
  projected: boolean;
  time_span_collapsed: boolean;
  anchor_count: number;
  note: string | null;
  reference_price: string | null;
  range_text: string | null;
  readout_summary: string | null;
  citations: ReportCanvasCitation[];
}

export interface ReportChartContentAccount {
  total: number;
}

export interface ReportDataQuality {
  status: CompletenessStatus;
  completeness: number | null;
  missing_sources: string[];
}

export interface ReportDeleteResponse {
  report_id: string;
  deleted: boolean;
}

export interface ReportInputProvenance {
  primary_timeframe: string | null;
  reference_timeframes: string[];
  objective_timeframe: string | null;
  indicator_mode: IndicatorMode | null;
  indicator_preset: IndicatorPresetId | null;
  indicators_used: string[];
  technical_input_keys: string[];
  chart_content: ReportChartContentAccount;
  backgrounds: ReportBackgroundProvenance[];
  degradations: ReportDegradation[];
  canvas_evidence: ReportCanvasEvidence;
  recognized_structures: ReportRecognizedStructureEntry[] | null;
  strategic_anchor_id: string | null;
  strategic_anchor_title: string | null;
  strategic_anchor_invalidated_reason: string | null;
}

export interface ReportListItem {
  report_id: string;
  task_id: string;
  symbol: string;
  document_no: string | null;
  output_language: OutputLanguage;
  status: ReportStatus;
  created_at: string;
  updated_at: string;
  summary: ReportSummary | null;
  data_quality: ReportDataQuality | null;
  reference_report_id: string | null;
  selected_plan_setup: PlanSetup | null;
  selected_plan_grade: ExecutionPlanGrade | null;
  ruling_state: PlanRulingState | null;
  user_decision_status: ReportUserDecisionStatus | null;
}

export interface ReportOutcomeAggregate {
  as_of: string;
  symbol_filter: string | null;
  total_reports: number;
  evaluated_reports: number;
  overall: ReportReviewBucketStats;
  by_timeframe: ReportReviewBucketStats[];
  by_setup_source: ReportReviewBucketStats[];
  by_confidence_band: ReportReviewBucketStats[];
  by_user_decision: ReportReviewBucketStats[];
}

export interface ReportReference {
  report_id: string;
  comparison_summary: string | null;
}

export interface ReportReviewBucketStats {
  bucket: string;
  total: number;
  evaluated: number;
  triggered: number;
  wins: number;
  losses: number;
  missed: number;
  ambiguous: number;
  win_rate_pct: number | null;
  avg_realized_r: number | null;
  avg_blended_r: number | null;
  avg_mfe_r: number | null;
  avg_mae_r: number | null;
}

export interface ReportSummary {
  direction: string;
  confidence: string;
  thesis: string;
  primary_timeframe: string | null;
  reference_timeframes: string[];
}

export interface ReportUserDecisionUpsertRequest {
  status: ReportUserDecisionStatus;
  note: string | null;
}

export interface ResearchCockpitResponse {
  as_of: string;
  symbol: string;
  macro: MacroRegimeSnapshot;
  cycle_position: CyclePositionSummary | null;
  volume_profile: VolumeProfileSummary;
  session_flow: SessionFlowSummary;
  historical_analogs: HistoricalAnalogSummary;
  option_wall: DeribitOptionWallSnapshot;
  market_breadth: MarketBreadthSummary;
  report_review: ReportOutcomeAggregate | null;
  active_anchor: StrategicAnchorCard | null;
  tripped_anchor_notice: string | null;
  suggested_topics: ResearchSuggestedTopic[];
}

export interface ResearchComparisonRow {
  subject: string;
  stage: string;
  key_levels: string;
  stance: string;
}

export interface ResearchContextBundleResponse {
  generated_at: string;
  scope: string;
  benchmark_symbol: string;
  snapshot_dir: string;
  markdown: string;
  payload: Record<string, unknown>;
}

export interface ResearchCoordinateItem {
  kind: "macro" | "volume_profile" | "historical_analogs" | "invalidation";
  value: string;
}

export interface ResearchDeleteResponse {
  research_id: string;
  deleted: boolean;
}

export interface ResearchDocument {
  research_id: string;
  document_no: string | null;
  lens: ResearchLensId;
  symbol: string | null;
  reference_report_id: string | null;
  output_language: OutputLanguage;
  title: string;
  question: string;
  status: ResearchDocumentStatus;
  web_enabled: boolean;
  executive_summary: string;
  sections: ResearchSection[];
  comparison_table: ResearchComparisonRow[];
  counter_evidence: string[];
  evidence_cards: ResearchEvidenceCard[];
  coordinates: ResearchCoordinateItem[];
  drill_rounds: ResearchDrillRound[];
  next_branches: ResearchDrillBranch[];
  provenance: ResearchProvenanceEntry[];
  audit_warnings: string[];
  anchor: StrategicAnchorCard | null;
  created_at: string;
  updated_at: string;
}

export interface ResearchDocumentSummaryItem {
  research_id: string;
  document_no: string | null;
  lens: ResearchLensId;
  symbol: string | null;
  title: string;
  status: ResearchDocumentStatus;
  anchor_active: boolean;
  guardrail_status: StrategicGuardrailStatus | null;
  updated_at: string;
}

export interface ResearchDrillBranch {
  branch_id: string;
  label: string;
  rationale: string;
  suggested_prompt: string;
  suggested_operators: string[];
}

export interface ResearchDrillRound {
  round_id: string;
  created_at: string;
  target_card_id: string | null;
  user_prompt: string;
  mode: string;
  finding_summary: string;
  added_cards: ResearchEvidenceCard[];
  next_branches: ResearchDrillBranch[];
  merged: boolean;
}

export interface ResearchEvidenceCard {
  card_id: string;
  kind: ResearchEvidenceKind;
  title: string;
  summary: string;
  severity: EvidenceAlertSeverity;
  alert_badge: string | null;
  as_of: string | null;
  source_label: string;
  facts: string[];
  chart_type: ResearchEvidenceChartType;
  chart_data: Record<string, unknown>;
}

export interface ResearchImportRequest {
  title: string;
  executive_summary: string;
  sections: ResearchImportSectionInput[];
  comparison_table: ResearchComparisonRow[];
  counter_evidence: string[];
  anchor: StrategicAnchorImportInput | null;
  source_model: string;
  symbol: string | null;
  lens: ResearchLensId;
  question: string | null;
  output_language: OutputLanguage;
  activate_anchor: boolean;
}

export interface ResearchImportSectionInput {
  heading: string;
  body: string;
  cited_card_ids: string[];
}

export interface ResearchProvenanceEntry {
  source_kind: ResearchProvenanceSourceKind;
  label: string;
  url: string | null;
  published_at: string | null;
  retrieved_at: string;
  stale_warning: boolean;
  narrative_verification: NarrativeVerificationStatus | null;
  verification_note: string | null;
}

export interface ResearchRunRequest {
  lens: ResearchLensId;
  symbol: string | null;
  question: string | null;
  reference_report_id: string | null;
  analog_preset: AnalogPresetId;
  lookback_days: number;
  web_enabled: boolean;
  output_language: OutputLanguage;
}

export interface ResearchRunStatusResponse {
  run_id: string;
  status: ResearchRunStatus;
  stage: string;
  detail: string | null;
  research_id: string | null;
  error: string | null;
  started_at: string;
  updated_at: string;
}

export interface ResearchSection {
  section_id: string;
  heading: string;
  body: string;
  cited_card_ids: string[];
}

export interface ResearchSuggestedTopic {
  topic_id: string;
  pillar: ResearchPulsePillar;
  title: string;
  rationale: string;
  lens: ResearchLensId;
  prompt: string;
}

export interface ResearchSyncJob {
  job_id: string;
  kind: ResearchSyncJobKind;
  symbol: string | null;
  force: boolean;
  status: ResearchSyncJobStatus;
  stage: ResearchSyncJobStage;
  detail: string | null;
  progress: ResearchSyncJobProgress;
  sources: ResearchSyncJobSource[];
  result: ResearchSyncJobResult | null;
  error_code: string | null;
  error_detail: string | null;
  started_at: string;
  updated_at: string;
}

export interface ResearchSyncJobProgress {
  done: number;
  total: number;
}

export interface ResearchSyncJobRequest {
  kind: ResearchSyncJobKind;
  symbol: string | null;
  force: boolean;
}

export interface ResearchSyncJobResult {
  macro_sources: MacroSourceStatusItem[] | null;
  breadth: MarketBreadthSummary | null;
  daily_history: DailyHistoryFillResponse | null;
}

export interface ResearchSyncJobSource {
  source: string;
  status: ResearchSyncJobSourceStatus;
  detail: string | null;
  error_code: string | null;
}

export interface RuntimeCapabilities {
  settings_payload_unrecoverable: boolean;
  chat_vision_models?: string[];
}

export interface RuntimeEvent {
  seq: number;
  event_type: string;
  task_id: string;
  session_id: string;
  created_at: string;
  payload: Record<string, unknown>;
}

export interface RuntimeEventList {
  items: RuntimeEvent[];
  total: number;
}

export interface RuntimeStatus {
  app_name: string;
  version: string;
  environment: string;
  runtime_mode: RuntimeMode;
  readiness_status: "ok" | "attention" | "fail" | "unknown";
  started_at: string;
  state_dir: string;
  discovery_file: string;
  database_file: string;
  schema_version: number;
  migration_status: string;
  token_required: boolean;
  status_code: StatusCode | null;
}

export interface SegmentBox {
  window: number;
  lower: string | null;
  upper: string | null;
  width_atr: string | null;
  touches: number | null;
}

export interface SegmentContext {
  timeframe: string;
  box: SegmentBox | null;
  location: SegmentLocation;
  departure: SegmentDeparture | null;
  reference_positions: ReferenceTimeframePosition[];
  poc_wall_price: string | null;
  vah_price: string | null;
  val_price: string | null;
  high_volume_zones: VolumeZoneItem[];
  low_volume_zones: VolumeZoneItem[];
  notes: string[];
}

export interface SegmentDeparture {
  direction: TradeDirection;
  bars: number;
  atr_multiple: string | null;
  extreme: string | null;
  close_beyond: boolean;
  retest: DepartureRetest;
  retest_bars: number | null;
}

export interface SentimentStates {
  classified_by: "Sentiment";
  leverage_regime: LeverageRegime;
  crowding_state: CrowdingState;
  positioning_state: PositioningState;
  flow_state: FlowState;
}

export interface SessionFlowBucket {
  session: SessionName;
  label: string;
  utc_hours: string;
  bars: number;
  buy_base: number;
  sell_base: number;
  net_base: number;
  net_quote: number;
  buy_ratio: number | null;
}

export interface SessionFlowSummary {
  symbol: string;
  timeframe: string;
  status: SessionFlowStatus;
  lookback_days: number;
  bars_scanned: number;
  taker_coverage_pct: number;
  start_at: string | null;
  end_at: string | null;
  dominant_session: string | null;
  dominant_side: DominantFlowSide;
  sessions: SessionFlowBucket[];
}

export interface SettingsActionResponse {
  ok: boolean;
  message: string;
  section_id: string;
  runtime: DeepSeekModelSettings_Output;
  available_models: string[];
}

export interface SettingsData {
  model: DeepSeekModelSettings_Output;
  prompt_templates: PromptTemplateSettings[];
  system: SystemSettings;
  workflow_defaults: WorkflowDefaults;
  trading_profile: TradingProfileSettings;
  chat_model: ChatModelSettings;
  capabilities?: RuntimeCapabilities;
}

export interface SettingsUpdateRequest {
  model: DeepSeekModelSettings_Input;
  prompt_templates: PromptTemplateSettings[];
  system: SystemSettings;
  workflow_defaults: WorkflowDefaults;
  trading_profile: TradingProfileSettings;
  chat_model: ChatModelSettings;
}

export interface ShutdownResponse {
  ok: boolean;
  accepted: boolean;
}

export interface SpotPerpFlowContext {
  spot_available: boolean;
  timeframe: string | null;
  window_bars: number | null;
  spot_taker_buy_ratio: string | null;
  perp_taker_buy_ratio: string | null;
  taker_buy_spread: string | null;
  spot_to_perp_volume_ratio: string | null;
  flow_divergence_state: SpotPerpFlowState;
}

export interface StageProgress {
  completed_stages: number;
  total_stages: number;
  current_index: number;
  current_label: string | null;
  active_labels: string[];
  current_note: string | null;
  current_started_at: string | null;
  current_elapsed_ms: number;
  last_completed_label: string | null;
  completed_labels: string[];
  degraded_labels: string[];
}

export interface StopDistancePenaltyReason {
  kind: "stop_distance";
  side: "too_tight" | "too_wide";
  atr_multiple: string;
}

export interface StrategicAnchorCard {
  anchor_id: string;
  research_id: string;
  symbol: string | null;
  title: string;
  regime_label: string;
  strategic_bias: DirectionalBias;
  thesis: string;
  key_zones: StrategicZoneBand[];
  upcoming_risk_events: string[];
  invalidation_price: string | null;
  invalidation_direction: InvalidationDirection | null;
  invalidation_macro_rule: string | null;
  invalidation_summary: string;
  expires_at: string | null;
  is_active: boolean;
  guardrail_status: StrategicGuardrailStatus;
  guardrail_reason: string | null;
  updated_at: string;
}

export interface StrategicAnchorImportInput {
  title: string;
  regime_label: string;
  strategic_bias: DirectionalBias;
  thesis: string;
  key_zones: StrategicZoneBand[];
  upcoming_risk_events: string[];
  invalidation_price: string | null;
  invalidation_direction: InvalidationDirection | null;
  invalidation_macro_rule: string | null;
  invalidation_summary: string;
  expires_days: number;
}

export interface StrategicAnchorUpdateRequest {
  title: string | null;
  strategic_bias: DirectionalBias | null;
  thesis: string | null;
  key_zones: StrategicZoneBand[] | null;
  invalidation_price: string | null;
  invalidation_direction: InvalidationDirection | null;
  invalidation_macro_rule: string | null;
  invalidation_summary: string | null;
  expires_at: string | null;
  is_active: boolean | null;
}

export interface StrategicZoneBand {
  role: StrategicZoneRole;
  label: string;
  price_low: string;
  price_high: string;
}

export interface StructuredLevels {
  observation_zone: string | null;
  invalidation_level: string | null;
  target_level: string | null;
  entry_hint: string | null;
  observation_zone_basis: string | null;
  observation_zone_role: string | null;
  invalidation_level_basis: string | null;
  invalidation_level_role: string | null;
  target_level_basis: string | null;
  target_level_role: string | null;
  entry_hint_basis: string | null;
  entry_hint_role: string | null;
}

export interface SystemLogEntry {
  ts: string;
  level: string;
  source: string;
  message: string;
  task_id: string | null;
  persona: string | null;
  symbol: string | null;
  report_id: string | null;
  request_id: string | null;
  context?: Record<string, string>;
}

export interface SystemSettings {
  language: OutputLanguage;
  gateway_sync_interval_seconds: number;
}

export interface TargetCrossesPocPenaltyReason {
  kind: "target_crosses_poc";
  poc_price: string;
}

export interface TargetInsideBandPenaltyReason {
  kind: "target_inside_band";
  side: "resistance" | "support";
  target_price: string;
  band_low: string;
  band_high: string;
}

export interface Task {
  task_id: string;
  symbol: string;
  output_language: OutputLanguage;
  status: TaskStatus;
  workflow_snapshot: WorkflowConfig;
  active_stage: string | null;
  stage_progress: StageProgress;
  error: string | null;
  report_id: string | null;
  created_at: string;
  updated_at: string;
  queued_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  cancel_requested_at: string | null;
  restart_count: number;
  queue_position: number | null;
  queue_capacity: number;
  estimated_wait_seconds: number | null;
  risk_per_trade: string | null;
}

export interface TaskCreateRequest {
  symbol: string;
  output_language: OutputLanguage;
  timeframe: AnalysisTimeframe;
  reference_timeframes: AnalysisTimeframe[];
  objective_timeframe: AnalysisTimeframe | null;
  workflow: WorkflowConfig;
  indicator_mode: IndicatorMode;
  indicator_preset: IndicatorPresetId | null;
  custom_indicators: IndicatorSpec[] | null;
  price_scale: PriceScale;
  reference_report_id: string | null;
  position_inputs: PositionInputs | null;
  risk_per_trade: number | string | null;
}

export interface TaskCreateResponse {
  task_id: string;
  output_language: OutputLanguage;
  status: TaskStatus;
  workflow_snapshot: WorkflowConfig;
}

export interface TimeframeAlignment {
  higher: AlignmentReading;
  lower: AlignmentReading;
}

export interface TradingProfileSettings {
  risk_per_trade_percent: string;
}

export interface TraySummaryCopy {
  tooltip_starting: string;
  tooltip_idle: string;
  tooltip_unread: string;
  tooltip_armed: string;
  status_starting: string;
  status_unread: string;
  status_no_armed: string;
  status_monitoring: string;
  status_waiting: string;
  menu: TraySummaryMenuCopy;
  notifications: TraySummaryNotificationCopy;
}

export interface TraySummaryMenuCopy {
  open: string;
  sound_on: string;
  sound_off: string;
  open_data: string;
  quit: string;
  latest: string;
  ack_all: string;
}

export interface TraySummaryNotificationCopy {
  alert_title: string;
  alert_offline_title: string;
  alert_body: string;
  offline_title: string;
  offline_body: string;
  tray_title: string;
  tray_body: string;
  watchdog_title: string;
  watchdog_body: string;
}

export interface TraySummaryResponse {
  language: string;
  sound_muted: boolean;
  armed_count: number;
  unread_count: number;
  offline_unread_ids: string[];
  latest_unread: TrayUnreadAlertBrief | null;
  tray_copy: TraySummaryCopy;
}

export interface TrayUnreadAlertBrief {
  alert_id: string;
  symbol: string;
  label: string;
  price: string;
}

export interface UiPreferenceRecord {
  key: string;
  payload: unknown;
  updated_at: string;
}

export interface UiPreferenceUpdateRequest {
  payload: unknown;
}

export interface ValidationError {
  loc: (string | number)[];
  msg: string;
  type: string;
  input: unknown;
  ctx: Record<string, unknown>;
}

export interface VolumeProfileBucket {
  price_low: number;
  price_high: number;
  price_mid: number;
  base_volume: number;
  quote_volume: number;
  share_pct: number;
  zone: VolumeProfileZoneKind;
}

export interface VolumeProfileSummary {
  symbol: string;
  timeframe: string;
  status: VolumeProfileStatus;
  lookback_days: number;
  bars_scanned: number;
  start_at: string | null;
  end_at: string | null;
  current_price: number | null;
  poc_price: number | null;
  vah_price: number | null;
  val_price: number | null;
  hvn_bands: VolumeProfileZoneBand[];
  lvn_bands: VolumeProfileZoneBand[];
  current_in_lvn: boolean;
  buckets: VolumeProfileBucket[];
}

export interface VolumeProfileZoneBand {
  kind: VolumeBandKind;
  price_low: number;
  price_high: number;
  volume_share_pct: number;
  avg_bucket_volume: number;
}

export interface VolumeZoneItem {
  range: string;
  share_pct: number | null;
  density_ratio: number | null;
}

export interface WatchlistAddRequest {
  symbol: string;
}

export interface WatchlistReorderRequest {
  symbols: string[];
}

export interface WorkflowConfig {
  core_steps: CoreWorkflowStep[];
  role_profile_id: RoleProfileId | null;
  debate_rounds: number;
  include_evaluator: boolean;
}

export interface WorkflowDefaults {
  provider_request_timeout_seconds: number;
  analysis_global_timeout_seconds: number;
  queue_timeout_seconds: number;
}
