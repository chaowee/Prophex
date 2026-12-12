// 由 `pnpm run contracts:generate` 从 FastAPI OpenAPI 自动生成，请勿手改。

import type {
  AnalysisTimeframe,
  PlanSetup,
  PriceAlertCondition,
  PriceAlertSourceKind,
  PriceAlertStatus,
  PriceAlertTriggerMode,
  PriceLadderRole,
  ReportOutcomeStatus,
  ReportUserDecisionStatus,
  SignalCategory,
  SignalDirection,
  SignalStrength,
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
  direction?: "long" | "short" | null;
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
  direction: SignalDirection;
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
  winner?: "long" | "short" | "neutral" | null;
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
  side: "above" | "at" | "below";
}

export interface ReportPositionResult {
  bias: "long" | "short" | "neutral";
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
  kind: "input" | "content";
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
