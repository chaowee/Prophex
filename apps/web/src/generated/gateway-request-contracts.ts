// 由 `pnpm run contracts:generate` 从 FastAPI OpenAPI 自动生成，请勿手改。

import type {
  AnalysisTimeframe,
  CoreWorkflowStep,
  IndicatorId,
  IndicatorMode,
  IndicatorPresetId,
  OutputLanguage,
  PriceAlertCondition,
  PriceAlertSourceKind,
  PriceAlertTriggerMode,
  PriceScale,
  RoleProfileId,
} from "./gateway-contracts";

export interface IndicatorSpecInput {
  type: IndicatorId;
  params?: number[];
}

export interface PositionInputsPayload {
  account_capital: string;
  risk_per_trade?: string | null;
}

export interface WorkflowConfigPayload {
  core_steps?: CoreWorkflowStep[];
  role_profile_id?: RoleProfileId | null;
  debate_rounds?: number;
  include_evaluator?: boolean;
}

export interface CreateTaskPayload {
  symbol: string;
  output_language?: OutputLanguage;
  timeframe?: AnalysisTimeframe;
  reference_timeframes?: AnalysisTimeframe[];
  objective_timeframe?: AnalysisTimeframe | null;
  workflow: WorkflowConfigPayload;
  indicator_mode?: IndicatorMode;
  indicator_preset?: IndicatorPresetId | null;
  custom_indicators?: IndicatorSpecInput[] | null;
  price_scale?: PriceScale;
  reference_report_id?: string | null;
  position_inputs?: PositionInputsPayload | null;
  risk_per_trade?: number | string | null;
}

export interface PriceAlertCreatePayload {
  symbol: string;
  timeframe?: AnalysisTimeframe;
  source_kind?: PriceAlertSourceKind;
  asset_id?: string | null;
  report_id?: string | null;
  plan_id?: string | null;
  target_role?: string | null;
  label: string;
  trigger_mode?: PriceAlertTriggerMode;
  condition?: PriceAlertCondition;
  price_low: string;
  price_high?: string | null;
}
