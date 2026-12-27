import { useEffect, useState } from "react";

import type { AnalysisTimeframe } from "@/generated/gateway-contracts";
import { formatErrorFact, gatewayErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { parseReportPriceRange } from "@/ui/domains/report/report-numbers";
import { armPlanAlerts } from "./report-plan-alerts";
import type { ExecutionPlan, PlanMap } from "@/generated/gateway-response-contracts";

export function useReportProjectionArming({
  report,
  activePlan,
  activeMap,
  entryBounds,
  rawStop,
  awaitingEntry,
  armedRoles,
  planArmed,
}: {
  report: ReportRecordResponse | null;
  activePlan: ExecutionPlan | null;
  activeMap: PlanMap | null;
  entryBounds: ReturnType<typeof parseReportPriceRange>;
  rawStop: string | null;
  awaitingEntry: boolean;
  armedRoles: ReadonlySet<string>;
  planArmed: boolean;
}) {
  const t = useT();
  const [arming, setArming] = useState(false);
  const [armError, setArmError] = useState<string | null>(null);

  useEffect(() => {
    setArmError(null);
  }, [report?.report_id]);

  const handleArm = async () => {
    if (!report || !entryBounds || arming || planArmed) return;
    setArming(true);
    setArmError(null);
    const tf = (activeMap?.management_timeframe ??
      report.provenance?.primary_timeframe ??
      report.summary?.primary_timeframe ??
      "1h") as AnalysisTimeframe;
    try {
      await armPlanAlerts({
        symbol: report.symbol,
        timeframe: tf,
        reportId: report.report_id,
        planId: activePlan?.plan_id,
        direction: activePlan?.direction,
        entryBounds,
        stopPrice: rawStop,
        entryLabel: awaitingEntry ? t("右侧观察区") : t("方案入场区"),
        stopLabel: t("方案失效位"),
        armedRoles,
      });
    } catch (error) {
      setArmError(formatErrorFact(gatewayErrorFact(error, "方案设防")));
    } finally {
      setArming(false);
    }
  };

  return { arming, armError, handleArm };
}
