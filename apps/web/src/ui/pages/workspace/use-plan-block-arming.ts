import { useEffect, useState } from "react";

import type { AnalysisTimeframe } from "@/generated/gateway-contracts";
import { usePriceAlerts } from "@/ui/lib/alerts-client";
import { formatErrorFact, gatewayErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import type { ExecutionPlan, PlanMap } from "@/generated/gateway-response-contracts";
import { parseReportPriceRange } from "@/ui/domains/report/report-numbers";

import { armedPlanAlertRoles, armPlanAlerts, planAlertsArmed, requiredPlanAlertRoles } from "./report-plan-alerts";

interface UsePlanBlockArmingOptions {
  activePlan: ExecutionPlan | null;
  activeMap: PlanMap | null;
  symbol?: string;
  reportId?: string;
  timeframe?: string | null;
  isRestingMode: boolean;
  resolvedStop: string | null;
}

export function usePlanBlockArming({
  activePlan,
  activeMap,
  symbol,
  reportId,
  timeframe,
  isRestingMode,
  resolvedStop,
}: UsePlanBlockArmingOptions) {
  const t = useT();
  const alerts = usePriceAlerts();
  const [arming, setArming] = useState(false);
  const [armError, setArmError] = useState<string | null>(null);
  const entryBounds = activePlan ? parseReportPriceRange(activePlan.entry_zone, activePlan.entry_price_hint) : null;
  const stopText = resolvedStop?.replace(/,/g, "").trim() ?? "";
  const stopValue = stopText ? Number(stopText) : Number.NaN;
  const hasInvalidationAlert = Number.isFinite(stopValue) && stopValue > 0;
  const armedRoles = armedPlanAlertRoles(alerts, reportId);
  const requiredRoles = requiredPlanAlertRoles(hasInvalidationAlert);
  const planArmed = planAlertsArmed(alerts, reportId, requiredRoles);
  const canArmPlan = Boolean(
    symbol && reportId && entryBounds && activePlan && (activePlan.status === "actionable" || isRestingMode),
  );

  useEffect(() => {
    setArmError(null);
  }, [activePlan?.plan_id]);

  const handleArmPlan = async () => {
    if (!activePlan || !symbol || !reportId || !entryBounds || arming || planArmed) return;
    setArming(true);
    setArmError(null);
    const tf = (activeMap?.management_timeframe ?? timeframe ?? "1h") as AnalysisTimeframe;
    try {
      await armPlanAlerts({
        symbol,
        timeframe: tf,
        reportId,
        planId: activePlan.plan_id,
        direction: activePlan.direction,
        entryBounds,
        stopPrice: resolvedStop,
        entryLabel: isRestingMode ? t("右侧观察区") : t("方案入场区"),
        stopLabel: t("方案失效位"),
        armedRoles,
      });
    } catch (error) {
      setArmError(formatErrorFact(gatewayErrorFact(error, "方案设防")));
    } finally {
      setArming(false);
    }
  };

  return { arming, armError, hasInvalidationAlert, planArmed, canArmPlan, handleArmPlan };
}
