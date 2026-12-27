import type { OutputLanguage } from "@/generated/gateway-contracts";
import { formatDirectionLabel } from "@/ui/lib/presentation";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { parseReportPriceRange } from "@/ui/domains/report/report-numbers";
import {
  isPlanAwaitingTrigger,
  resolveExecutionRulingState,
  resolveRestingWatchPlan,
  resolveSelectedExecutionPlan,
} from "./report-plan-box";
import { planStopLevel } from "./report-plan-levels";
import { formatPlanRulingState, formatPlanSetup } from "./report-quality-labels";
import type { ExecutionPlan, ExecutionPlans, PlanMap } from "@/generated/gateway-response-contracts";

export interface ProjectionPlanState {
  rulingState: ReturnType<typeof resolveExecutionRulingState>;
  activePlan: ExecutionPlan | null;
  activeMap: PlanMap | null;
  isRestingMode: boolean;
}

export function resolveProjectionPlan(plans: ExecutionPlans | null): ProjectionPlanState {
  const rulingState = resolveExecutionRulingState(plans);
  const selected = resolveSelectedExecutionPlan(plans, { fallbackToFirstSlot: true });
  const resting = !selected ? resolveRestingWatchPlan(plans) : null;
  const activePlan = selected?.plan ?? resting?.plan ?? null;
  const activeMap = selected?.planMap ?? resting?.planMap ?? null;
  const isRestingMode = !selected && Boolean(resting);
  return { rulingState, activePlan, activeMap, isRestingMode };
}

export interface ProjectionLevelsState {
  rawZone: string | null;
  rawStop: string | null;
  tp1: NonNullable<PlanMap["targets"]>[number] | null;
  fallbackTarget: string | null;
  hasProjectableLevels: boolean;
  entryBounds: ReturnType<typeof parseReportPriceRange>;
  hasValidStop: boolean;
}

export function resolveProjectionLevels(
  report: ReportRecordResponse | null,
  activePlan: ExecutionPlan | null,
  activeMap: PlanMap | null,
): ProjectionLevelsState {
  const rawZone = activePlan?.entry_zone ?? report?.structured_levels?.observation_zone ?? null;
  const rawStop =
    activeMap?.stop_loss ?? planStopLevel(activePlan) ?? report?.structured_levels?.invalidation_level ?? null;
  const tp1 = activeMap?.targets.find((item) => item.role === "tp1") ?? null;
  const fallbackTarget = !activeMap ? (activePlan?.selected_target ?? activePlan?.targets[0] ?? null) : null;
  const hasProjectableLevels = Boolean(rawZone || rawStop || tp1 || fallbackTarget);
  const entryBounds = parseReportPriceRange(rawZone, activePlan?.entry_price_hint);
  const cleanStop = rawStop ? rawStop.replace(/,/g, "").trim() : null;
  const hasValidStop = Boolean(cleanStop && Number.isFinite(Number(cleanStop)) && Number(cleanStop) > 0);
  return { rawZone, rawStop, tp1, fallbackTarget, hasProjectableLevels, entryBounds, hasValidStop };
}

export function formatProjectionTitle({
  rulingState,
  activePlan,
  isRestingMode,
  language,
  t,
}: {
  rulingState: ProjectionPlanState["rulingState"];
  activePlan: ExecutionPlan | null;
  isRestingMode: boolean;
  language: OutputLanguage;
  t: (key: string, params?: Record<string, string | number>) => string;
}): string {
  let cardTitle = formatPlanRulingState(rulingState, language);
  if (activePlan) {
    const dir = formatDirectionLabel(activePlan.direction, language);
    const setup = formatPlanSetup(activePlan.setup, language);
    cardTitle = isRestingMode
      ? `${t("右侧观察")} · ${dir}${setup ? ` · ${setup}` : ""}`
      : `${dir}${setup ? ` · ${setup}` : ""}`;
  }
  return cardTitle;
}

export function computeProjectionAwaiting(
  activePlan: ExecutionPlan | null,
  activeMap: PlanMap | null,
  isRestingMode: boolean,
): { isConditionalAwaiting: boolean; awaitingEntry: boolean } {
  const isConditionalAwaiting = isPlanAwaitingTrigger(activePlan, activeMap);
  return { isConditionalAwaiting, awaitingEntry: isRestingMode || isConditionalAwaiting };
}
