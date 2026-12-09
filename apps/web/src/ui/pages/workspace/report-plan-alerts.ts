import type { AnalysisTimeframe } from "@/generated/gateway-contracts";
import type { PriceAlertItem } from "@/generated/gateway-response-contracts";
import { createPriceAlert } from "@/ui/lib/alerts-client";

export type PlanAlertRole = "entry" | "invalidation";

/** 报告方案已设防的角色；只认仍处于 armed 的提醒。 */
export function armedPlanAlertRoles(
  alerts: readonly PriceAlertItem[],
  reportId: string | null | undefined,
): Set<string> {
  const roles = new Set<string>();
  if (!reportId) return roles;
  for (const item of alerts) {
    if (item.source_kind === "report_plan" && item.report_id === reportId && item.status === "armed") {
      roles.add(item.target_role ?? "");
    }
  }
  return roles;
}

/** 有失效位就要同时设防入场与失效两条；否则只设防入场。 */
export function requiredPlanAlertRoles(hasInvalidation: boolean): readonly PlanAlertRole[] {
  return hasInvalidation ? ["entry", "invalidation"] : ["entry"];
}

export function planAlertsArmed(
  alerts: readonly PriceAlertItem[],
  reportId: string | null | undefined,
  requiredRoles: readonly PlanAlertRole[],
): boolean {
  const armed = armedPlanAlertRoles(alerts, reportId);
  return Boolean(reportId) && requiredRoles.every((role) => armed.has(role));
}

/** 只补建尚未设防的角色，已设防的那条不重复创建。 */
export async function armPlanAlerts(input: {
  symbol: string;
  timeframe: AnalysisTimeframe;
  reportId: string;
  planId?: string | null;
  direction?: string | null;
  entryBounds: readonly [string, string];
  stopPrice: string | null;
  entryLabel: string;
  stopLabel: string;
  armedRoles: ReadonlySet<string>;
}): Promise<void> {
  const { entryBounds, stopPrice, armedRoles } = input;
  if (!armedRoles.has("entry")) {
    await createPriceAlert({
      symbol: input.symbol,
      timeframe: input.timeframe,
      source_kind: "report_plan",
      report_id: input.reportId,
      plan_id: input.planId ?? undefined,
      target_role: "entry",
      label: input.entryLabel,
      trigger_mode: "touch",
      condition: entryBounds[0] === entryBounds[1] ? "cross_any" : "enter_zone",
      price_low: entryBounds[0],
      price_high: entryBounds[1],
    });
  }
  const cleanStop = stopPrice?.replace(/,/g, "").trim() ?? "";
  const stopValue = Number(cleanStop);
  if (!cleanStop || !Number.isFinite(stopValue) || stopValue <= 0 || armedRoles.has("invalidation")) {
    return;
  }
  const stopCondition =
    input.direction === "long"
      ? "cross_down"
      : input.direction === "short"
        ? "cross_up"
        : stopValue <= Number(entryBounds[0])
          ? "cross_down"
          : "cross_up";
  await createPriceAlert({
    symbol: input.symbol,
    timeframe: input.timeframe,
    source_kind: "report_plan",
    report_id: input.reportId,
    plan_id: input.planId ?? undefined,
    target_role: "invalidation",
    label: input.stopLabel,
    trigger_mode: "touch",
    condition: stopCondition,
    price_low: cleanStop,
  });
}
