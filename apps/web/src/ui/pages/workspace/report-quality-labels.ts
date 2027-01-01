/**
 * 报告页的固定词表：这些键由网关写死，是内部字段名——照原样摆上屏就是"中英文混杂"。
 * 未知键、未知档位一律原样显示：不替它编一个中文名。
 *
 * 独立成模块而不是放在组件文件里：组件文件导出非组件会触发 `react-refresh/only-export-components`。
 */

import type {
  AlignmentSide,
  AlignmentVsMain,
  EmaTopology,
  OutputLanguage,
  PlanCurrentPricingState,
  PlanMapAlignment,
  PlanRulingState,
  PlanSetup,
  PlanTargetRole,
  PlanTargetSource,
  PlanTriggerState,
  PriceLadderRole,
  ReferenceAlignment,
} from "@/generated/gateway-contracts";
import { currentUiLanguage, translate } from "@/ui/lib/i18n/ui-language";
import { formatPersonaLabel } from "@/ui/lib/presentation";

/** 评分维度（`pop_validator_service` 只写这三个键）。 */
const QUALITY_DIMENSION_LABELS: Record<string, string> = {
  consistency: "一致性",
  data_accuracy: "数据准确性",
  actionability: "可执行性",
};

/** 执行方案评级（`deterministic/plans.grade_plan`）：A/B/C 是**可执行**的三档强弱，`watch` 不是字母而是"不满足可执行条件"。 */
const PLAN_GRADE_LABELS: Record<string, string> = {
  A: "可执行·强",
  B: "可执行·中",
  C: "可执行·弱",
  watch: "仅观察",
};

/** 执行方案类型：由网关的 `PlanSetup` 写死；未知值原样透出。 */
const PLAN_SETUP_LABELS: Record<PlanSetup, string> = {
  range_reversion: "区间回踩",
  trend_continuation: "趋势承接",
  breakout_retest: "突破回抽",
  failure_reversal: "失败反转",
  canvas_level: "画布关键位",
};

export function formatPlanSetup(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (!value) return null;
  return translate(PLAN_SETUP_LABELS[value as PlanSetup] ?? value, language);
}

/** 目标来源：由网关的 `PlanTargetSource` 写死；未知值原样透出。 */
const PLAN_TARGET_SOURCE_LABELS: Record<PlanTargetSource, string> = {
  wide_structure: "宽结构",
  reference_timeframe: "参考周期",
  measured_move: "箱体量度",
  recognized_structure: "识别结构",
  round_number: "整数关",
  range_structure: "区间结构",
  canvas_asset: "画布图层",
};

export function formatPlanTargetSource(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (!value) return null;
  return translate(PLAN_TARGET_SOURCE_LABELS[value as PlanTargetSource] ?? value, language);
}

/** 目标角色：由网关的 `PlanTargetRole` 写死；未知值原样透出。 */
const PLAN_TARGET_ROLE_LABELS: Record<PlanTargetRole, string> = {
  tp1: "TP1",
  tp2: "TP2",
  runner: "延伸",
};

export function formatPlanTargetRole(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (!value) return null;
  return translate(PLAN_TARGET_ROLE_LABELS[value as PlanTargetRole] ?? value, language);
}

/** 管理周期与目标周期的方向关系；未知值原样透出。 */
const PLAN_MAP_ALIGNMENT_LABELS: Record<PlanMapAlignment, string> = {
  aligned: "目标周期同向",
  conflicted: "目标周期反向",
  unknown: "目标周期未判定",
};

export function formatPlanMapAlignment(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (!value) return null;
  return translate(PLAN_MAP_ALIGNMENT_LABELS[value as PlanMapAlignment] ?? value, language);
}

/** 条件单未确认成交：网关 plan_map.notes 用这个码说明三档为什么没有 RR。 */
export const CONDITIONAL_NOT_TRIGGERED_NOTE = "conditional_not_triggered";

/** 目标地图的缺口说明：说人话；认不出的码原样留着。 */
const PLAN_MAP_NOTE_LABELS: Record<string, string> = {
  [CONDITIONAL_NOT_TRIGGERED_NOTE]: "条件单未确认成交：没有成交价，目标盈亏比暂不计算。",
  no_objective_timeframe: "已是最高分析周期：没有目标周期，只给 TP1。",
  objective_timeframe_unavailable: "目标周期行情没取到：本次只给 TP1。",
  insufficient_plan_levels: "方案缺少入场或止损，算不出目标 RR。",
  no_tp1: "没有找到可用的第一止盈结构。",
  no_tp2_beyond_tp1: "目标周期上没有比 TP1 更远的结构位。",
  no_runner_beyond_tp2: "宽阶梯上没有比 TP2 更远的结构位。",
  no_runner_beyond_tp1: "宽阶梯上没有比 TP1 更远的结构位。",
  objective_opposes_plan_direction: "目标周期方向与方案相反：TP2 照给，执行时降低强度。",
};

export function formatPlanMapNote(value: string, language: OutputLanguage = currentUiLanguage()): string {
  return translate(PLAN_MAP_NOTE_LABELS[value] ?? value, language);
}

/** 箱体结构：位置与回抽状态的固定说法；未知值原样透出。 */
const SEGMENT_LOCATION_LABELS: Record<string, string> = {
  inside: "箱内",
  at_upper_edge: "贴上沿",
  at_lower_edge: "贴下沿",
  above: "箱外上方",
  below: "箱外下方",
  unknown: "未判定",
};

const DEPARTURE_RETEST_OUTCOME: Record<string, string> = {
  none: "未回抽",
  held: "守住",
  failed: "失败",
  unknown: "未评估",
};

export function formatSegmentLocation(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  if (!value) return translate("未判定", language);
  return translate(SEGMENT_LOCATION_LABELS[value] ?? value, language);
}

/** 箱体结构的「回抽」行只要结果词（失败/守住），标签已经在 dt 里。 */
export function formatDepartureRetestOutcome(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  if (!value) return translate("未评估", language);
  return translate(DEPARTURE_RETEST_OUTCOME[value] ?? value, language);
}

/** 离开箱体的收盘位置：收盘后是否还在箱外。 */
export function formatDepartureClose(closeBeyond: boolean, language: OutputLanguage = currentUiLanguage()): string {
  return translate(closeBeyond ? "仍在箱外" : "回到箱内", language);
}

/** 多周期读数：参考周期按分析周期分两侧（更高档＝背景，更低档＝时机）。 */
const REFERENCE_ALIGNMENT_LABELS: Record<ReferenceAlignment, string> = {
  aligned_bullish: "一致偏多",
  aligned_bearish: "一致偏空",
  mixed: "分歧",
  insufficient: "未判定",
};

const ALIGNMENT_SIDE_LABELS: Record<AlignmentSide, string> = {
  higher: "高周期背景",
  lower: "低周期时机",
};

const EMA_TOPOLOGY_LABELS: Record<EmaTopology, string> = {
  bullish: "多头",
  bearish: "空头",
  mixed: "混排",
};

const ALIGNMENT_VS_MAIN_LABELS: Record<AlignmentVsMain, string> = {
  aligned: "同向",
  divergent: "反向",
  neutral: "中性",
};

/** 这一侧参考周期彼此一致吗；未知值原样透出，不替网关编一个说法。 */
export function formatReferenceAlignment(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  if (!value) return translate("未判定", language);
  return translate(REFERENCE_ALIGNMENT_LABELS[value as ReferenceAlignment] ?? value, language);
}

export function formatAlignmentSide(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (!value) return null;
  return translate(ALIGNMENT_SIDE_LABELS[value as AlignmentSide] ?? value, language);
}

export function formatEmaTopology(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  if (!value) return translate("未判定", language);
  return translate(EMA_TOPOLOGY_LABELS[value as EmaTopology] ?? value, language);
}

export function formatAlignmentVsMain(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  if (!value) return translate("未判定", language);
  return translate(ALIGNMENT_VS_MAIN_LABELS[value as AlignmentVsMain] ?? value, language);
}

/** 条件单触发状态：由网关的 `PlanTriggerState` 写死；未知值原样透出。 */
const PLAN_TRIGGER_STATE_LABELS: Record<PlanTriggerState, string> = {
  waiting: "等待触发",
  awaiting_retest: "已突破待回抽",
  triggered: "已触发",
  failed: "前提已破",
  missed: "错过回抽",
};

export function formatPlanTriggerState(
  value: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (!value) return null;
  return translate(PLAN_TRIGGER_STATE_LABELS[value as PlanTriggerState] ?? value, language);
}

const CURRENT_PRICING_STATE_LABELS: Record<Exclude<PlanCurrentPricingState, "ok">, string> = {
  outside_entry_zone: "待回踩观察",
  outside_risk_band: "不在风险带内",
  target_reached: "现价已过目标",
  stop_breached: "现价已破止损",
  intrabar_stop_breached: "盘中影线已触损（待收盘确认）",
  stop_too_close: "距止损过近（噪声区）",
};

export function formatCurrentPricingState(
  value: PlanCurrentPricingState | string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (!value || value === "ok") return null;
  return translate(CURRENT_PRICING_STATE_LABELS[value as Exclude<PlanCurrentPricingState, "ok">] ?? value, language);
}

/** 执行方案里的字段路径（Evaluator 的 location 会走到这一层）。 */
const PLAN_FIELD_LABELS: Record<string, string> = {
  long_plan: "偏多方案",
  short_plan: "偏空方案",
  plan_id: "方案身份",
  setup: "方案类型",
  entry_zone: "入场区",
  entry_hint: "参考入场价",
  entry_price_hint: "参考入场价",
  stop_loss: "止损",
  invalidation_level: "失效位",
  observation_zone: "观察区",
  target_level: "结构目标位",
  thesis: "核心论点",
  targets: "目标",
  target_refs: "目标来源",
  price: "价位",
  source: "来源",
  timeframe: "周期",
  note: "说明",
  notes: "说明",
  selected_target: "执行目标（TP1）",
  plan_map: "目标地图",
  role: "角色",
  alignment: "周期关系",
  management_timeframe: "管理周期",
  objective_timeframe: "目标周期",
  entry_price: "入场价",
  trigger_price: "触发价",
  trigger_state: "触发状态",
  rr: "盈亏比",
  grade: "参考价评级",
  current_price: "现价",
  current_rr: "现价盈亏比",
  current_grade: "现价评级",
};

/** 方案三态裁决：严格区分激活执行、右侧条件观察与空仓观望。 */
const PLAN_RULING_STATE_LABELS: Record<PlanRulingState, string> = {
  actionable_selected: "激活执行",
  resting_watch: "右侧挂单观察",
  standby: "空仓观望",
};

export function formatPlanRulingState(
  value: PlanRulingState | string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string {
  if (!value) return translate("空仓观望", language);
  return translate(PLAN_RULING_STATE_LABELS[value as PlanRulingState] ?? value, language);
}

/** 空间价位尺角色标签。 */
const PRICE_LADDER_ROLE_LABELS: Record<PriceLadderRole, string> = {
  live_price: "当前价",
  plan_entry: "入场观察带",
  plan_stop: "失效止损",
  plan_tp1: "TP1",
  plan_tp2: "TP2",
  plan_runner: "延伸目标",
  observation_zone: "观察区",
  invalidation: "失效位",
  poc_wall: "突出筹码峰",
  hvn_band: "高量筹码簇",
  box_upper: "箱体上沿",
  box_lower: "箱体下沿",
  recognized_sr: "结构关键位",
  canvas_level: "画布关键位",
};

export function formatPriceLadderRole(
  role: PriceLadderRole | string,
  language: OutputLanguage = currentUiLanguage(),
): string {
  return translate(PRICE_LADDER_ROLE_LABELS[role as PriceLadderRole] ?? role, language);
}

/** 报告成品槽位（Evaluator 与确定性复核引用成品时写的字段路径前缀）。 */
const REPORT_SLOT_LABELS: Record<string, string> = {
  final_report: "终稿报告",
  final_report_summary: "结论摘要",
  final_report_digest: "报告正文",
  final_report_structured_levels: "关键价位",
  final_report_execution_plans: "执行方案",
  final_report_position_result: "仓位换算",
  execution_plans: "执行方案",
  // 装配层的确定性处置按**槽位根名**写 location——根名的集合是网关的
  // `models/reports.QUALITY_LOCATION_ROOTS`，两侧由 `gate:contract` 逐条对账。
  summary: "结论摘要",
  digest: "报告正文",
  structured_levels: "关键价位",
};

/** 终稿四章（`ReportDigest` 的键）：审计位置标签翻译为章节人话。 */
const DIGEST_SECTION_LABELS: Record<string, string> = {
  market_structure: "盘面结构与筹码地形",
  flow_and_positioning: "资金流与衍生品仓位",
  ic_verdict: "多空交锋与终审取舍",
  execution_and_risk: "执行剧本与失效风控",
  historical_comparison_summary: "历史对比段",
};

/** 不可执行方案的原因（确定性方案层写的是英文短串）：说人话；认不出的原样留着。 */
const WATCH_REASON_LABELS: Record<string, string> = {
  "insufficient price or structure window": "价位或结构窗口不足，给不出可执行方案。",
  "invalid stop distance": "止损距离不成立，给不出可执行方案。",
  "grade downgraded to watch": "条件不足以支撑执行，降为仅观察。",
  "no wide target data": "没有可用的宽目标数据，趋势方案暂不可评估。",
  "no wide target beyond the near range": "近端区间之外没有可用的宽目标。",
  "no structural invalidation within the ATR band": "ATR 带内没有结构性失效位。",
  "no range edge": "区间边界不成立，条件方案无法定义。",
  "no range invalidation": "区间失效位不成立，条件方案无法定义。",
  "no opposite range edge": "对侧区间边界不成立，反转目标无法定义。",
  "ATR unavailable": "ATR 缺失，条件方案无法定义。",
  await_breakout_retest: "等待收盘越过边界，并在回抽时不收回。",
  await_retest_hold: "已收盘突破边界，等待回抽确认守住。",
  await_failure_reversal: "等待离开失败、价格收回原区间。",
  breakout_retest_failed: "突破已跌回区间，回抽失败。",
  breakout_retest_missed: "突破后未在观察窗内回抽。",
  failure_reversal_invalidated: "离开没有失败，反转前提已破。",
  trigger_state_unavailable: "没有可用的 K 线，触发状态未评估。",
};

const PERSONA_HEADS = ["Technical", "Sentiment", "Long", "Short", "Judge", "FinalReporter", "Evaluator"];

export function formatQualityDimension(dimension: string, language: OutputLanguage = currentUiLanguage()): string {
  return translate(QUALITY_DIMENSION_LABELS[dimension] ?? dimension, language);
}

export function formatPlanGrade(grade: string, language: OutputLanguage = currentUiLanguage()): string {
  return translate(PLAN_GRADE_LABELS[grade] ?? grade, language);
}

export function formatWatchReason(reason: string, language: OutputLanguage = currentUiLanguage()): string {
  const fixed = WATCH_REASON_LABELS[reason];
  if (fixed) return translate(fixed, language);
  const belowMin = /^RR below ([\d.]+)$/.exec(reason);
  return belowMin?.[1] ? translate("赔率低于系统门槛 {minimum}。", language, { minimum: belowMin[1] }) : reason;
}

/** 正文节名 + 人类可读条目序号（未知字段保持原样方括号索引）。 */
function formatSectionPart(part: string, language: OutputLanguage): string {
  const match = /^([A-Za-z_]+)(?:\[(\d+)\]|(\[.*\]))?$/.exec(part);
  if (!match) return part;
  const key = match[1] ?? "";
  const label = DIGEST_SECTION_LABELS[key];
  if (!label) return part;
  const translated = translate(label, language);
  if (match[2] !== undefined) {
    return `${translated}${translate("（第 {index} 条）", language, { index: Number(match[2]) + 1 })}`;
  }
  return `${translated}${match[3] ?? ""}`;
}

/**
 * 审计问题的位置（Evaluator 写的是形如 `final_report_digest.risk_points[1]` 的字段路径）：
 * 认得出的角色/槽位/正文节都翻译成人话，其余部分原样留着。
 */
export function formatIssueLocation(
  location: string | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  if (!location) return null;
  const [head = "", ...rest] = location.split(".");
  const headLabel = PERSONA_HEADS.includes(head)
    ? formatPersonaLabel(head, language)
    : translate(REPORT_SLOT_LABELS[head] ?? head, language);
  if (rest.length === 0) return headLabel;
  return [
    headLabel,
    ...rest.map(
      (part) =>
        translate(PLAN_FIELD_LABELS[part] ?? REPORT_SLOT_LABELS[part] ?? "", language) ||
        formatSectionPart(part, language),
    ),
  ].join(" · ");
}
