import {
  CONDITIONAL_PLAN_SETUPS as GENERATED_CONDITIONAL_PLAN_SETUPS,
  type OutputLanguage,
  type PlanRulingState,
} from "@/generated/gateway-contracts";
import { currentUiLanguage, translate } from "@/ui/lib/i18n/ui-language";
import type { ReportChartSuggestion } from "@/ui/domains/workspace/chart-panel";

import { formatReportNumber, formatReportRange, parseReportPriceRange } from "@/ui/domains/report/report-numbers";
import { planStopLevel } from "./report-plan-levels";
import { CONDITIONAL_NOT_TRIGGERED_NOTE } from "./report-quality-labels";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import type { ExecutionPlan, ExecutionPlans, PlanMap } from "@/generated/gateway-response-contracts";

/** 报告结论/方案只认这两个方向；`neutral`、观察都归到这里之外。 */
type PreviewSide = "long" | "short";

const CONDITIONAL_PLAN_SETUPS: ReadonlySet<string> = new Set(GENERATED_CONDITIONAL_PLAN_SETUPS);

function sideOf(value: string | null | undefined): PreviewSide | null {
  const normalized = value?.trim().toLowerCase();
  if (normalized === "long" || normalized === "偏多") return "long";
  if (normalized === "short" || normalized === "偏空") return "short";
  return null;
}

export function isPlanAwaitingTrigger(plan: ExecutionPlan | null | undefined, planMap?: PlanMap | null): boolean {
  if (planMap?.notes?.includes(CONDITIONAL_NOT_TRIGGERED_NOTE)) return true;
  if (plan?.setup && CONDITIONAL_PLAN_SETUPS.has(plan.setup) && plan.trigger_state !== "triggered") {
    return true;
  }
  return false;
}

/** 统一解析方案三态裁决，对缺失 `ruling_state` 的载荷按选定状态诚实推导。 */
export function resolveExecutionRulingState(plans: ExecutionPlans | null | undefined): PlanRulingState {
  if (!plans) return "standby";
  if (
    plans.ruling_state === "actionable_selected" ||
    plans.ruling_state === "resting_watch" ||
    plans.ruling_state === "standby"
  ) {
    return plans.ruling_state;
  }
  if (plans.selected_direction === "neutral" && !plans.selected_plan && !plans.plan_map) {
    return plans.resting_plan_id ? "resting_watch" : "standby";
  }
  const slots = [plans.long_plan, plans.short_plan].filter(Boolean) as ExecutionPlan[];
  const all = [...slots, ...(plans.candidates ?? [])];
  const selectedId = plans.plan_map?.plan_id ?? plans.selected_plan ?? null;
  const matched =
    (selectedId ? all.find((item) => item.plan_id === selectedId) : undefined) ??
    (sideOf(plans.selected_direction)
      ? all.find((item) => item.direction === sideOf(plans.selected_direction))
      : undefined);
  if (matched) {
    return matched.status === "actionable" && !isPlanAwaitingTrigger(matched, plans.plan_map)
      ? "actionable_selected"
      : "resting_watch";
  }
  return plans.resting_plan_id ? "resting_watch" : "standby";
}

/** 解析终审置空立即执行时保留的右侧条件观察预案（优先读取经 TP1 重算后的独立 `resting_plan`）。 */
export function resolveRestingWatchPlan(plans: ExecutionPlans | null | undefined): {
  plan: ExecutionPlan;
  planMap: PlanMap | null;
} | null {
  if (!plans) return null;
  const slots = [plans.long_plan, plans.short_plan].filter(Boolean) as ExecutionPlan[];
  const all = [...(plans.candidates ?? []), ...slots];
  const targetId = plans.resting_plan_id ?? plans.resting_plan_map?.plan_id ?? null;
  const plan = plans.resting_plan ?? (targetId ? all.find((item) => item.plan_id === targetId) : undefined);
  if (!plan) return null;
  const planMap =
    plans.resting_plan_map && (!plans.resting_plan_map.plan_id || plans.resting_plan_map.plan_id === plan.plan_id)
      ? plans.resting_plan_map
      : null;
  return { plan, planMap };
}

/**
 * 解析系统激活选定的执行方案：
 * 当裁决已显式判定为 `resting_watch` 或 `standby`（或 `selected_direction === "neutral"` 且未指定 `selected_plan`）时，
 * 绝不回退抓 `long_plan` / `short_plan` 冒充激活方案。
 */
export function resolveSelectedExecutionPlan(
  plans: ExecutionPlans | null | undefined,
  options?: { fallbackToFirstSlot?: boolean },
): {
  plans: ExecutionPlans;
  planMap: PlanMap | null;
  planId: string;
  plan: ExecutionPlan | undefined;
} | null {
  if (!plans) return null;
  if (
    !plans.selected_plan &&
    !plans.plan_map &&
    (plans.ruling_state === "resting_watch" ||
      plans.ruling_state === "standby" ||
      plans.selected_direction === "neutral")
  ) {
    return null;
  }

  const slots = [plans.long_plan, plans.short_plan].filter(Boolean) as ExecutionPlan[];
  const candidates = plans.candidates ?? [];
  const all = [...slots, ...candidates];
  const rawPlanMap = plans.plan_map ?? null;

  let plan: ExecutionPlan | undefined;
  if (rawPlanMap?.plan_id) {
    plan = all.find((item) => item.plan_id === rawPlanMap.plan_id);
  }
  if (!plan && plans.selected_plan) {
    plan = all.find((item) => item.plan_id === plans.selected_plan);
  }
  const selectedDirection = sideOf(plans.selected_direction);
  if (!plan && selectedDirection) {
    plan =
      all.find((item) => item.direction === selectedDirection && item.status === "actionable") ??
      all.find((item) => item.direction === selectedDirection);
  }
  if (!plan && options?.fallbackToFirstSlot) {
    plan =
      slots.find((item) => item.status === "actionable") ??
      candidates.find((item) => item.status === "actionable") ??
      slots[0] ??
      candidates[0];
  }

  const planMap =
    rawPlanMap && (!plan?.plan_id || !rawPlanMap.plan_id || rawPlanMap.plan_id === plan.plan_id)
      ? rawPlanMap
      : !plan && rawPlanMap
        ? rawPlanMap
        : null;
  const planId = planMap?.plan_id ?? plans.selected_plan ?? plan?.plan_id ?? plan?.direction ?? "";
  if (!planMap && !plan) return null;
  return { plans, planMap, planId, plan };
}

function selectedPlanOf(report: ReportRecordResponse | null | undefined) {
  return resolveSelectedExecutionPlan(report?.execution_plans);
}

/** 报告的主方向（偏多/偏空）：`summary.direction` 优先，其次仅读激活选定方案方向（中性观察预案不冒充主方向）。 */
export function reportPreviewSide(report: ReportRecordResponse | null | undefined): PreviewSide | null {
  const fromSummary = sideOf(report?.summary?.direction);
  if (fromSummary) return fromSummary;
  const selected = selectedPlanOf(report);
  if (selected) {
    return (
      sideOf(selected.plans.selected_direction) ??
      sideOf(selected.planMap?.direction) ??
      sideOf(selected.plan?.direction) ??
      null
    );
  }
  return sideOf(report?.execution_plans?.selected_direction) ?? null;
}

/**
 * 将激活选定的执行方案转为画布盈亏比方案框（入场 / 失效 / TP1）。
 *
 * 仅在方案处于激活执行且无需等待突破确认时输出方案框；右侧挂单观察与空仓观望不渲染成交框。
 */
export function planBoxSuggestionsFromReport(
  report: ReportRecordResponse | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): ReportChartSuggestion[] {
  const ruling = resolveExecutionRulingState(report?.execution_plans);
  if (!report || (report.execution_plans?.ruling_state && ruling !== "actionable_selected")) {
    return [];
  }
  const selected = selectedPlanOf(report);
  if (!selected) return [];
  const { plan, planMap, planId } = selected;
  if (isPlanAwaitingTrigger(plan, planMap)) return [];
  const direction = planMap?.direction ?? plan?.direction;
  if (direction !== "long" && direction !== "short") return [];
  const side: "long" | "short" = direction;
  const entry = planMap?.entry_price || plan?.entry_price_hint;
  const invalidation = planMap?.stop_loss || planStopLevel(plan);
  const tp1 = planMap?.targets.find((item) => item.role === "tp1")?.price;
  const target = planMap ? tp1 : (plan?.selected_target ?? plan?.targets[0]);
  if (!entry || !invalidation || !target) return [];

  const stamp = report.updated_at;
  const base = {
    report_id: report.report_id,
    symbol: report.symbol,
    report_version: stamp,
    side,
    object_kind: "horizontal_line" as const,
    style: {},
    status: "pending" as const,
    created_at: stamp,
    updated_at: stamp,
  };
  const item = (kind: ReportChartSuggestion["kind"], price: string, note: string): ReportChartSuggestion => ({
    ...base,
    suggestion_key: `plan_box:${report.report_id}:${planId}:${kind}`,
    kind,
    anchors: [{ time: stamp, price }],
    note,
    raw_value: { price },
  });
  return [
    item("entry", entry, `${translate("入场", language)} ${formatReportNumber(entry)}`),
    item("invalidation", invalidation, `${translate("失效", language)} ${formatReportNumber(invalidation)}`),
    item("target", target, `${translate(tp1 ? "TP1" : "目标", language)} ${formatReportNumber(target)}`),
  ];
}

/**
 * 当报告处于 `resting_watch`、`standby` 或等待条件触发而不渲染成交框时，
 * 向 K 线画布投射干净的虚线观察带与暂定失效线，不叠加长句文本遮挡 K 线。
 */
export function reportLevelPreviewSuggestions(
  report: ReportRecordResponse | null | undefined,
  language: OutputLanguage = currentUiLanguage(),
): ReportChartSuggestion[] {
  if (!report) return [];
  const boxItems = planBoxSuggestionsFromReport(report, language);
  if (boxItems.length > 0) return [];

  const plans = report.execution_plans;
  const selected = selectedPlanOf(report);
  const resting = resolveRestingWatchPlan(plans);
  const activeCandidate = selected?.plan ?? resting?.plan ?? null;
  const activeMap = selected?.planMap ?? resting?.planMap ?? null;
  const side: ReportChartSuggestion["side"] =
    activeCandidate?.direction === "long" || activeCandidate?.direction === "short"
      ? activeCandidate.direction
      : "none";

  const rawZone = activeCandidate?.entry_zone ?? report.structured_levels?.observation_zone ?? null;
  const rawStop =
    activeMap?.stop_loss ?? planStopLevel(activeCandidate) ?? report.structured_levels?.invalidation_level ?? null;

  const stamp = report.updated_at;
  const items: ReportChartSuggestion[] = [];
  const bounds = parseReportPriceRange(rawZone);
  if (bounds) {
    const [low, high] = bounds;
    items.push({
      report_id: report.report_id,
      suggestion_key: `report_level:${report.report_id}:observation_zone`,
      symbol: report.symbol,
      report_version: stamp,
      kind: "observation_zone",
      side,
      object_kind: low === high ? "horizontal_line" : "rectangle",
      anchors:
        low === high
          ? [{ time: stamp, price: low }]
          : [
              { time: stamp, price: low },
              { time: stamp, price: high },
            ],
      style: { dash: [5, 5] },
      note: `${translate("观察区", language)} ${formatReportRange(`${low} - ${high}`)}`,
      raw_value: { low, high, price: low },
      status: "pending",
      created_at: stamp,
      updated_at: stamp,
    });
  }

  const cleanStop = rawStop ? rawStop.replace(/,/g, "").trim() : null;
  if (cleanStop && Number.isFinite(Number(cleanStop)) && Number(cleanStop) > 0) {
    items.push({
      report_id: report.report_id,
      suggestion_key: `report_level:${report.report_id}:invalidation`,
      symbol: report.symbol,
      report_version: stamp,
      kind: "invalidation",
      side,
      object_kind: "horizontal_line",
      anchors: [{ time: stamp, price: cleanStop }],
      style: { dash: [5, 5] },
      note: `${translate("失效位", language)} ${formatReportNumber(cleanStop)}`,
      raw_value: { price: cleanStop },
      status: "pending",
      created_at: stamp,
      updated_at: stamp,
    });
  }

  return items;
}
