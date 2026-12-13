import type {
  AnalogPresetId,
  EvidenceAlertSeverity,
  MacroPressureLabel,
  MacroRegimeLabel,
  NarrativeVerificationStatus,
  OutputLanguage,
  ResearchDocumentStatus,
  ResearchLensId,
  ResearchPulsePillar,
  ResearchSourceHealth,
  ResearchSyncJobKind,
  ResearchSyncJobSourceStatus,
  ResearchSyncJobStage,
  ResearchSyncJobStatus,
  ResearchUpstreamSource,
  StrategicGuardrailStatus,
} from "@/generated/gateway-contracts";

export const RESEARCH_SOURCE_HEALTH_LABELS: Record<ResearchSourceHealth, string> = {
  ok: "已同步",
  cached: "本地缓存",
  region_restricted: "当前出口受限",
  rate_limited: "限流冷却中",
  error: "同步异常",
  never_synced: "尚未同步",
};

export const RESEARCH_SYNC_JOB_SOURCE_LABELS: Record<ResearchSyncJobSourceStatus, string> = {
  pending: "等待",
  running: "进行中",
  ok: "完成",
  skipped: "已是最新",
  error: "失败",
  cancelled: "已取消",
};

export const RESEARCH_SYNC_JOB_KIND_LABELS: Record<ResearchSyncJobKind, string> = {
  macro: "外部源同步",
  breadth: "全市场广度扫描",
  daily_history: "1D 全历史补齐",
};

export interface MacroSourceStatusItem {
  source: ResearchUpstreamSource;
  health: ResearchSourceHealth;
  last_success_at?: string | null;
  latest_data_date?: string | null;
  last_error_code?: string | null;
  last_error_detail?: string | null;
  cooldown_until?: string | null;
}

export interface MacroMetricReading {
  series_id: string;
  source: ResearchUpstreamSource;
  label: string;
  latest_date?: string | null;
  value?: string | null;
  change_20d?: string | null;
  percentile_252d?: number | null;
  unit?: string | null;
}

export interface CrossAssetCorrelationItem {
  asset_id: string;
  label: string;
  corr_recent_20d?: number | null;
  corr_baseline_120d?: number | null;
  shift?: number | null;
  drawdown_from_high_pct?: number | null;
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

export interface CyclePositionSummary {
  symbol: string;
  close?: number | null;
  ma200?: number | null;
  ma200_deviation_pct?: number | null;
  drawdown_from_high_pct?: number | null;
  realized_vol_20d_pct?: number | null;
  realized_vol_90d_pct?: number | null;
  bars_covered: number;
}

export interface OptionStrikeWall {
  strike: number;
  call_oi: number;
  put_oi: number;
  total_oi: number;
}

export interface OptionExpirySummary {
  expiry_date: string;
  call_oi: number;
  put_oi: number;
  total_oi: number;
}

export interface DeribitOptionWallSnapshot {
  currency: string;
  status: ResearchSourceHealth;
  captured_at?: string | null;
  underlying_price?: number | null;
  total_call_oi: number;
  total_put_oi: number;
  put_call_ratio?: number | null;
  avg_mark_iv?: number | null;
  top_call_strikes: OptionStrikeWall[];
  top_put_strikes: OptionStrikeWall[];
  major_expiries: OptionExpirySummary[];
  error_detail?: string | null;
}

export interface VolumeProfileBucket {
  price_low: number;
  price_high: number;
  price_mid: number;
  base_volume: number;
  quote_volume: number;
  share_pct: number;
  zone: "poc" | "hvn" | "lvn" | "normal";
}

export interface VolumeZoneBand {
  price_low: number;
  price_high: number;
  volume_share_pct: number;
  kind: "hvn" | "lvn";
}

export interface VolumeProfileSummary {
  symbol: string;
  timeframe: string;
  lookback_days: number;
  bars_scanned: number;
  status: "ok" | "no_data" | "insufficient_bars";
  start_at?: string | null;
  end_at?: string | null;
  poc_price?: number | null;
  vah_price?: number | null;
  val_price?: number | null;
  current_price?: number | null;
  current_in_lvn: boolean;
  hvn_bands: VolumeZoneBand[];
  lvn_bands: VolumeZoneBand[];
  buckets: VolumeProfileBucket[];
}

export interface SessionFlowRow {
  session: "asia" | "europe" | "us" | "transition";
  label: string;
  utc_hours: string;
  bars: number;
  buy_base: number;
  sell_base: number;
  net_base: number;
  net_quote: number;
  buy_ratio?: number | null;
}

export interface SessionFlowSummary {
  symbol: string;
  timeframe: string;
  lookback_days: number;
  bars_scanned: number;
  taker_coverage_pct: number;
  status: "ok" | "no_data" | "missing_taker_volume";
  start_at?: string | null;
  end_at?: string | null;
  dominant_session?: string | null;
  dominant_side: "buy" | "sell" | "balanced";
  sessions: SessionFlowRow[];
}

export interface HistoricalAnalogSummary {
  symbol: string;
  preset: AnalogPresetId;
  rule_description: string;
  status: "ok" | "no_data" | "insufficient_history" | "insufficient_samples";
  history_days_covered: number;
  min_history_days_required: number;
  sample_count: number;
  min_samples_required: number;
  win_rate_30d_pct?: number | null;
  median_return_30d_pct?: number | null;
  win_rate_90d_pct?: number | null;
  median_return_90d_pct?: number | null;
  retest_rate_30d_pct?: number | null;
  median_mae_30d_pct?: number | null;
  median_mfe_90d_pct?: number | null;
  failed_sample_dates: string[];
  as_of?: string | null;
}

export interface MarketBreadthCandidate {
  symbol: string;
  in_watchlist: boolean;
  last_price: number;
  change_24h_pct: number;
  quote_volume_24h: number;
  funding_rate?: number | null;
  rs_7d_vs_btc_pct?: number | null;
  rs_30d_vs_btc_pct?: number | null;
  rvol_20d?: number | null;
  above_ma20?: boolean | null;
  above_ma50?: boolean | null;
  spot_perp_state?: string | null;
  divergence_note?: string | null;
  tag: "leader" | "resilient_divergence" | "funding_squeeze" | "watchlist_peer" | "weak";
}

export interface MarketBreadthSummary {
  status: "ok" | "not_scanned" | "upstream_unavailable" | "region_restricted" | "rate_limited";
  captured_at?: string | null;
  universe_size: number;
  advancing_pct?: number | null;
  median_change_24h_pct?: number | null;
  median_funding_rate?: number | null;
  btc_volume_share_pct?: number | null;
  above_ma20_pct?: number | null;
  regime_note?: string | null;
  error_detail?: string | null;
  candidates: MarketBreadthCandidate[];
}

export interface StrategicZoneBand {
  role: "support" | "resistance" | "accumulate" | "no_chase_mid";
  label: string;
  price_low: string;
  price_high: string;
}

export interface StrategicAnchorCard {
  anchor_id: string;
  research_id: string;
  symbol?: string | null;
  title: string;
  regime_label: string;
  strategic_bias: "bullish" | "bearish" | "neutral";
  thesis: string;
  key_zones: StrategicZoneBand[];
  upcoming_risk_events: string[];
  invalidation_price?: string | null;
  invalidation_direction?: "below" | "above" | null;
  invalidation_macro_rule?: string | null;
  invalidation_summary: string;
  expires_at?: string | null;
  is_active: boolean;
  guardrail_status: StrategicGuardrailStatus;
  guardrail_reason?: string | null;
  updated_at: string;
}

export interface ResearchEvidenceCard {
  card_id: string;
  kind:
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
  title: string;
  summary: string;
  severity: EvidenceAlertSeverity;
  alert_badge?: string | null;
  as_of?: string | null;
  source_label: string;
  facts: string[];
  chart_type:
    | "none"
    | "volume_profile"
    | "session_flow"
    | "correlation_shift"
    | "option_wall"
    | "breadth_rank"
    | "review_comparison";
  chart_data: Record<string, unknown>;
}

export interface ResearchDrillBranch {
  branch_id: string;
  label: string;
  rationale: string;
  suggested_prompt: string;
  suggested_operators: string[];
}

export interface ResearchProvenanceEntry {
  source_kind: "local_operator" | "macro_cache" | "deribit" | "web" | "external_sota";
  label: string;
  url?: string | null;
  published_at?: string | null;
  retrieved_at: string;
  stale_warning: boolean;
  narrative_verification?: NarrativeVerificationStatus | null;
  verification_note?: string | null;
}

export interface ResearchSection {
  section_id: string;
  heading: string;
  body: string;
  cited_card_ids: string[];
}

export interface ResearchDrillRound {
  round_id: string;
  created_at: string;
  target_card_id?: string | null;
  user_prompt: string;
  mode: string;
  finding_summary: string;
  added_cards: ResearchEvidenceCard[];
  next_branches: ResearchDrillBranch[];
  merged: boolean;
}

export interface ResearchComparisonRow {
  subject: string;
  stage: string;
  key_levels: string;
  stance: string;
}

export interface ResearchDocument {
  research_id: string;
  document_no?: string | null;
  lens: ResearchLensId;
  symbol?: string | null;
  reference_report_id?: string | null;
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
  drill_rounds: ResearchDrillRound[];
  next_branches: ResearchDrillBranch[];
  provenance: ResearchProvenanceEntry[];
  audit_warnings: string[];
  anchor?: StrategicAnchorCard | null;
  created_at: string;
  updated_at: string;
}

export interface ResearchDocumentSummaryItem {
  research_id: string;
  document_no?: string | null;
  lens: ResearchLensId;
  symbol?: string | null;
  title: string;
  status: ResearchDocumentStatus;
  anchor_active: boolean;
  guardrail_status?: StrategicGuardrailStatus | null;
  updated_at: string;
}

export interface ResearchSuggestedTopic {
  topic_id: string;
  pillar: ResearchPulsePillar;
  title: string;
  rationale: string;
  lens: ResearchLensId;
  prompt: string;
}

export interface ResearchCockpitResponse {
  as_of: string;
  symbol: string;
  macro: MacroRegimeSnapshot;
  cycle_position?: CyclePositionSummary | null;
  volume_profile: VolumeProfileSummary;
  session_flow: SessionFlowSummary;
  historical_analogs: HistoricalAnalogSummary;
  option_wall: DeribitOptionWallSnapshot;
  market_breadth: MarketBreadthSummary;
  active_anchor?: StrategicAnchorCard | null;
  tripped_anchor_notice?: string | null;
  suggested_topics: ResearchSuggestedTopic[];
}

export interface ResearchContextBundleResponse {
  generated_at: string;
  scope: string;
  benchmark_symbol: string;
  snapshot_dir: string;
  markdown: string;
  payload: Record<string, unknown>;
}

export interface ResearchRunStatusResponse {
  run_id: string;
  status: "running" | "completed" | "failed" | "cancelled";
  stage: string;
  detail?: string | null;
  research_id?: string | null;
  error?: string | null;
  started_at: string;
  updated_at: string;
}

export interface DailyHistoryFillResponse {
  symbol: string;
  status: "ok" | "upstream_unavailable" | "already_sufficient";
  bars_stored: number;
  history_days_covered: number;
  detail?: string | null;
}

export interface ResearchSyncJobProgress {
  done: number;
  total: number;
}

export interface ResearchSyncJobSource {
  source: string;
  status: ResearchSyncJobSourceStatus;
  detail?: string | null;
  error_code?: string | null;
}

export interface ResearchSyncJobResult {
  macro_sources?: MacroSourceStatusItem[] | null;
  breadth?: MarketBreadthSummary | null;
  daily_history?: DailyHistoryFillResponse | null;
}

export interface ResearchSyncJob {
  job_id: string;
  kind: ResearchSyncJobKind;
  symbol?: string | null;
  force: boolean;
  status: ResearchSyncJobStatus;
  stage: ResearchSyncJobStage;
  detail?: string | null;
  progress: ResearchSyncJobProgress;
  sources: ResearchSyncJobSource[];
  result?: ResearchSyncJobResult | null;
  error_code?: string | null;
  error_detail?: string | null;
  started_at: string;
  updated_at: string;
}
