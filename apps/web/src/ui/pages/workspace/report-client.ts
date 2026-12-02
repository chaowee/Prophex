import type {
  IndicatorMode,
  IndicatorPresetId,
  OutputLanguage,
  PlanMapAlignment,
  PlanRulingState,
  PlanTargetRole,
  PriceLadderRole,
  ReportOutcomeStatus,
  ReportStatus,
  SignalCategory,
  SignalDirection,
  SignalStrength,
} from "@/generated/gateway-contracts";
import { fetchGatewayJson } from "@/ui/lib/gateway-client";
import { buildQuery } from "@/ui/lib/query-utils";

export interface SignalEventResponse {
  indicator: string;
  category: SignalCategory;
  direction: SignalDirection;
  strength: SignalStrength | null;
  value?: string | null;
  basis: string;
  timeframe: string;
}

export interface PersonaViewResponse {
  persona: string;
  direction: string;
  confidence?: number | null;
  summary_short?: string | null;
  key_points: Array<{ point: string; evidence?: string | null }>;
  risks: string[];
  cited_asset_ids?: string[];
  winner?: string | null;
  selected_plan?: string | null;
  reasoning?: string | null;
}

/**
 * 终稿报告的四章战术备忘录与历史对比段。
 *
 * 四章均为 `string[]`（网关把模型偶发写成的段落包成单元素列表）；历史对比段为单字符串。
 * 某一章没有上游依据时，模型按契约写 `uncovered` 哨兵字符串——界面显示为"本节上游未覆盖"，不直接露出英文原词。
 */
export interface ReportDigestSections {
  market_structure?: string[] | null;
  flow_and_positioning?: string[] | null;
  ic_verdict?: string[] | null;
  execution_and_risk?: string[] | null;
  historical_comparison_summary?: string | null;
}

/** 系统算出的执行方案（上屏）：入场区/止损/目标/盈亏比/评级。 */
export interface ReportExecutionPlan {
  direction: string;
  /** 方案身份与类型：旧报告没有，界面按缺省处理。 */
  plan_id?: string | null;
  setup?: string | null;
  entry_zone: string;
  entry_price_hint: string;
  /** 后端两格都可为 null（旧/降级方案）；失效位优先读 `invalidation_level`。 */
  stop_loss?: string | null;
  invalidation_level?: string | null;
  targets: string[];
  /** 与 targets 逐档对齐的来源；旧报告没有。 */
  target_refs?: Array<{
    price: string;
    source: string;
    timeframe?: string | null;
    note?: string | null;
  }>;
  /** 系统执行目标（TP1）；旧报告里它可能是 Judge 的选择。 */
  selected_target?: string | null;
  /** 条件单在触发前没有可成交价，网关给 null；界面显示 "—"。 */
  rr?: string | null;
  grade: string;
  status: string;
  /** 条件单的触发价与状态；非条件单、或这次没有快照可评估时为空。 */
  trigger_price?: string | null;
  trigger_state?: string | null;
  /** 按分析开始时冻结的实时价重算的同一组止损/目标；现价取不到时三格都是空。旧报告没有这三格。 */
  current_price?: string | null;
  current_rr?: string | null;
  current_grade?: string | null;
  rationale?: string | null;
  watch_only_reason?: string | null;
}

/** 目标地图里的一档：结构目标 + 它自己的 RR；没有分批权重。 */
export interface ReportPlanMapTarget {
  role: PlanTargetRole | string;
  price: string;
  source: string;
  timeframe?: string | null;
  rr?: string | null;
  note?: string | null;
}

/** 方案目标地图；缺席时界面退回平铺目标行。 */
export interface ReportPlanMap {
  plan_id: string;
  direction: string;
  management_timeframe: string;
  objective_timeframe?: string | null;
  entry_price?: string | null;
  stop_loss?: string | null;
  targets: ReportPlanMapTarget[];
  alignment: PlanMapAlignment | string;
  notes?: string[];
}

export interface ReportExecutionPlans {
  ruling_state?: PlanRulingState;
  long_plan?: ReportExecutionPlan | null;
  short_plan?: ReportExecutionPlan | null;
  selected_direction: string;
  selected_plan?: string | null;
  resting_plan_id?: string | null;
  resting_plan?: ReportExecutionPlan | null;
  resting_plan_map?: ReportPlanMap | null;
  /** 完整候选菜单：供展开对比与审计。 */
  candidates?: ReportExecutionPlan[];
  /** 激活选定方案的目标角色。 */
  plan_map?: ReportPlanMap | null;
}

/** 服务端按价格降序聚合的空间价位尺刻度。 */
export interface PriceLadderItemResponse {
  price: string;
  range_text?: string | null;
  roles: PriceLadderRole[];
  label_hint?: string | null;
  distance_pct?: number | null;
  side: "above" | "at" | "below";
}

/** 多周期读数：参考周期按分析周期分两侧，各自算一致性。词表在 `report-quality-labels.ts`。 */
interface ReportAlignmentTimeframe {
  timeframe: string;
  side: string;
  ema_topology: string;
  alignment_vs_main: string;
}

interface ReportAlignmentReading {
  /** 这一侧的参考周期彼此一致吗（不是"与主周期同向"）。 */
  alignment: string;
  /** 这一侧有几档与主周期同向；没有可投票的档时为 null。 */
  score?: number | null;
  detail: ReportAlignmentTimeframe[];
}

interface ReportTimeframeAlignment {
  higher: ReportAlignmentReading;
  lower: ReportAlignmentReading;
}

interface ReportChartContentAccount {
  total: number;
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

interface ReportCanvasCitation {
  persona: string;
  via: Array<"structured" | "evidence">;
}

export interface ReportCanvasEvidenceEntry {
  asset_id: string;
  kind: string;
  readout: "fibonacci" | "geometry" | "none";
  readout_status?: "ok" | "partial" | "unavailable" | null;
  unavailable_reason?: string | null;
  projected: boolean;
  time_span_collapsed: boolean;
  /** 旧报告没有这三格；缺省时不写「0 个锚点」，也不伪造摘要。 */
  anchor_count?: number | null;
  note?: string | null;
  readout_summary?: string | null;
  reference_price?: string | null;
  range_text?: string | null;
  citations: ReportCanvasCitation[];
}

interface ReportCanvasEvidence {
  entries: ReportCanvasEvidenceEntry[];
  uncited_asset_ids: string[];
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

/** 报告的制作溯源：这一次分析实际收到了什么。 */
export interface ReportInputProvenance {
  primary_timeframe?: string | null;
  reference_timeframes: string[];
  /** 这一次 TP2 读的那一档；旧记录没有这一格。 */
  objective_timeframe?: string | null;
  indicator_mode?: IndicatorMode | null;
  indicator_preset?: IndicatorPresetId | string | null;
  indicators_used?: string[];
  technical_input_keys: string[];
  /** 旧报告的 provenance 只有结构授权账，没有这一格：缺省时界面说「未记录」。 */
  chart_content?: ReportChartContentAccount;
  backgrounds: ReportBackgroundProvenance[];
  degradations: ReportDegradation[];
  /** 画布证据台账：每条资产的读数状态与角色引用；旧报告没有这一格。 */
  canvas_evidence?: ReportCanvasEvidence | null;
  /** 主周期确定性引擎扫描注入的结构与共振带；旧报告未记录时为 null/undefined。 */
  recognized_structures?: ReportRecognizedStructureEntry[] | null;
}

/** 系统按本金与单笔风险折算出的仓位结果。 */
export interface ReportPositionResult {
  bias: "long" | "short" | "neutral" | string;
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

export interface ReportRecordResponse {
  report_id: string;
  task_id: string;
  symbol: string;
  status: ReportStatus;
  output_language: OutputLanguage;
  /** 报告内容边界：current_only = facts/thesis 按契约只写本次分析；缺失/null = 未知。 */
  content_scope?: "current_only" | null;
  created_at: string;
  updated_at: string;
  summary?: { direction: string; confidence: string; thesis: string; primary_timeframe?: string | null } | null;
  /** 终稿四章备忘录；缺席时正文卡不出现。 */
  digest?: ReportDigestSections | null;
  /** 系统算出的执行与观察预案（含三态裁决语义）。 */
  execution_plans?: ReportExecutionPlans | null;
  /** 服务端由高到低聚合的空间价位尺。 */
  price_ladder?: PriceLadderItemResponse[];
  /** 列表项与详情共用的方案三态裁决。 */
  ruling_state?: PlanRulingState | null;
  /** 箱体结构：箱体/位置/离开箱体/参考周期位置；旧报告没有。 */
  segment_context?: {
    timeframe: string;
    box?: {
      window: number;
      lower?: string | null;
      upper?: string | null;
      width_atr?: string | null;
      touches?: number | null;
    } | null;
    location: string;
    departure?: {
      direction: string;
      bars: number;
      atr_multiple?: string | null;
      extreme?: string | null;
      close_beyond: boolean;
      retest: string;
      retest_bars?: number | null;
    } | null;
    reference_positions: Array<{ timeframe: string; location: string }>;
    poc_wall_price?: string | null;
    vah_price?: string | null;
    val_price?: string | null;
    high_volume_zones?: Array<{ range: string; share_pct?: number | null }>;
    low_volume_zones?: Array<{ range: string; density_ratio?: number | null }>;
    notes?: string[];
  } | null;
  /** 多周期读数：高周期背景 / 低周期时机；旧报告没有。 */
  timeframe_alignment?: ReportTimeframeAlignment | null;
  structured_levels?: Record<string, string | null> | null;
  signal_events?: SignalEventResponse[];
  persona_views?: PersonaViewResponse[];
  /** 评估（Evaluator 的产出）：报告页的「评估」那一块读它。没有评估就整块不出现。 */
  quality_score?: { overall: number; dimensions: Record<string, number> } | null;
  quality_issues?: Array<{ type: string; severity: string; detail: string; location?: string | null }>;
  data_quality?: {
    status: "complete" | "partial" | "unavailable";
    completeness?: number | null;
    missing_sources: string[];
  } | null;
  derivatives_context?: {
    funding_observation_window: string;
    open_interest_observation_windows: Record<string, string>;
    premium_observation_window: string;
    funding_rate?: string | null;
    funding_rate_change_bps?: string | null;
    /** 情绪图表的三个分位读数与常态带：运行时已有，旧报告可能整格缺席。 */
    global_long_short_ratio?: string | null;
    global_long_short_ratio_window_percentile?: string | null;
    top_trader_long_short_position_ratio?: string | null;
    top_trader_long_short_position_ratio_window_percentile?: string | null;
    taker_buy_sell_ratio_1h?: string | null;
    taker_buy_sell_ratio_1h_window_percentile?: string | null;
    crowding_low_pct?: string | null;
    crowding_high_pct?: string | null;
    open_interest_horizons: Record<string, string>;
    coin_open_interest?: string | null;
    coin_open_interest_change_pct?: string | null;
    coin_open_interest_horizons?: Record<string, string>;
    spot_perp_context?: {
      spot_available: boolean;
      timeframe?: string;
      window_bars?: number | null;
      spot_taker_buy_ratio?: string | null;
      perp_taker_buy_ratio?: string | null;
      taker_buy_spread?: string | null;
      spot_to_perp_volume_ratio?: string | null;
      flow_divergence_state?: string;
    } | null;
    premium_index?: string | null;
    premium_index_trend: string;
    premium_index_24h_change_bps?: string | null;
    sentiment_collection_status: "complete" | "partial" | "unavailable";
    sentiment_direction_capped?: boolean | null;
  } | null;
  /**
   * 四状态的判定值：Sentiment 角色的结构化结论，与采集侧的
   * `derivatives_context` 分区。旧载荷没有它（null）——页面如实念「未判定」。
   */
  sentiment_states?: {
    classified_by?: string;
    leverage_regime?: string;
    crowding_state?: string;
    positioning_state?: string;
    flow_state?: string;
  } | null;
  reference?: { report_id: string; comparison_summary?: string | null } | null;
  position_result?: ReportPositionResult | null;
  /** 列表项专有（详情里是 `reference`）：这份报告承接的是哪一份；没有就是 null。 */
  reference_report_id?: string | null;
  /** 列表项携带的选定方案类型与参考价评级摘要；旧列表行或无选定方案时为空。 */
  selected_plan_setup?: string | null;
  selected_plan_grade?: string | null;
  /**
   * 「部分结果」的原因。`stage_failed` 时 `failed_stage` 给阶段 id（英文常量，
   * 中文由 `formatStageLabel` 映射）；旧载荷两个字段都没有——那时页面只说状态词，
   * 不许替它编一个原因。
   */
  partial_reason?: "stage_failed" | "evaluator_not_passed" | "cancelled" | null;
  failed_stage?: string | null;
  /** 这一次分析里被标降级的阶段（阶段 id 英文常量）：页头如实说"可信度打折"。 */
  degraded_stages?: string[];
  /** 这一次分析实际收到的输入与结构授权账；旧报告没有这一格。 */
  provenance?: ReportInputProvenance | null;
  /** 按下分析那一刻冻结的实时价及其时刻；方案卡的"现价"三格以它为基准。旧报告没有。 */
  live_price?: string | null;
  live_price_at?: string | null;
  /** 同交易对相邻报告 id（按 updated_at DESC, report_id DESC 实时解析）。 */
  older_report_id?: string | null;
  newer_report_id?: string | null;
}

interface ReportListOptions {
  limit?: number;
  offset?: number;
  symbol?: string;
}

/**
 * 报告列表一页：`items` 之外还带**真总数**（网关的 `total` 与列表同源：只数解得出来的行）。
 * 分页靠 `offset` + 这个总数；调用方据此说"已载入 N 份（共 M 份）"，而不是拿已载入数冒充总数。
 */
export interface ReportListPage {
  items: ReportRecordResponse[];
  total: number;
}

export async function loadReports(options: ReportListOptions = {}): Promise<ReportListPage> {
  const response = await fetchGatewayJson<{ items: ReportRecordResponse[]; total: number }>(
    `/api/v1/reports${buildQuery(options)}`,
  );
  return { items: response.items, total: response.total };
}

export async function loadReportDetail(
  reportId: string,
  options: { signal?: AbortSignal } = {},
): Promise<ReportRecordResponse> {
  const response = await fetchGatewayJson<{ data: ReportRecordResponse }>(
    `/api/v1/reports/${encodeURIComponent(reportId)}`,
    options,
  );
  return response.data;
}

export interface ReportPlanOutcomeResponse {
  report_id: string;
  symbol: string;
  timeframe?: string | null;
  plan_id?: string | null;
  direction?: string | null;
  setup?: string | null;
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
  unrealized_r?: string | null;
  mfe_r?: string | null;
  mae_r?: string | null;
  note_code?: string | null;
}

export async function loadReportOutcome(
  reportId: string,
  options: { signal?: AbortSignal } = {},
): Promise<ReportPlanOutcomeResponse> {
  const response = await fetchGatewayJson<{ data: ReportPlanOutcomeResponse }>(
    `/api/v1/reports/${encodeURIComponent(reportId)}/outcome`,
    options,
  );
  return response.data;
}

export async function deleteReport(reportId: string): Promise<void> {
  await fetchGatewayJson<{ data: { report_id: string; deleted: boolean } }>(
    `/api/v1/reports/${encodeURIComponent(reportId)}`,
    { method: "DELETE" },
  );
}
