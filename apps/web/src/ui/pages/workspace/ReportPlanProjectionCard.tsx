import type { AnalysisTimeframe } from "@/generated/gateway-contracts";
import { usePriceAlerts } from "@/ui/lib/alerts-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { useChartLayerView, writeLayersHidden } from "@/ui/domains/workspace/chart-panel/chart-layers-hidden";
import { usePlanAlertArming } from "@/ui/domains/workspace/use-plan-alert-arming";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { armedPlanAlertRoles, armPlanAlerts, planAlertsArmed, requiredPlanAlertRoles } from "./report-plan-alerts";
import { ReportProjectionCardBody, ReportProjectionHead } from "./report-plan-projection-parts";
import {
  computeProjectionAwaiting,
  formatProjectionTitle,
  resolveProjectionLevels,
  resolveProjectionPlan,
} from "./report-plan-projection-model";

/**
 * 右栏单源方案投影卡：直接读取当前选中报告的确定性执行/观察预案，
 * 提供画布预览开关与一键触价设防，与整页报告票据严格同源。
 */
export function ReportPlanProjectionCard({
  report,
  hasReports,
  isLoadingReportDetail = false,
  previewEnabled,
  onTogglePreview,
  sourceNote = null,
  sourceReportId = null,
  onOpenReport,
}: {
  report: ReportRecordResponse | null;
  hasReports: boolean;
  isLoadingReportDetail?: boolean;
  previewEnabled: boolean;
  onTogglePreview: () => void;
  sourceNote?: string | null;
  sourceReportId?: string | null;
  onOpenReport?: (reportId: string) => void;
}) {
  const t = useT();
  const language = useUiLanguage();
  const layerView = useChartLayerView();
  const alerts = usePriceAlerts();

  const { rulingState, activePlan, activeMap, isRestingMode } = resolveProjectionPlan(report?.execution_plans ?? null);
  const { isConditionalAwaiting, awaitingEntry } = computeProjectionAwaiting(activePlan, activeMap, isRestingMode);
  const levels = resolveProjectionLevels(report, activePlan, activeMap);
  const armedRoles = armedPlanAlertRoles(alerts, report?.report_id);
  const requiredRoles = requiredPlanAlertRoles(levels.hasValidStop);
  const planArmed = planAlertsArmed(alerts, report?.report_id, requiredRoles);
  const canArm = Boolean(report && levels.entryBounds && (activePlan?.status === "actionable" || isRestingMode));
  const { arming, armError, handleArm } = usePlanAlertArming({
    canArm,
    planArmed,
    resetKey: report?.report_id,
    executeArm: async () => {
      if (!report || !levels.entryBounds) return;
      const tf = (activeMap?.management_timeframe ??
        report.provenance?.primary_timeframe ??
        report.summary?.primary_timeframe ??
        "1h") as AnalysisTimeframe;
      await armPlanAlerts({
        symbol: report.symbol,
        timeframe: tf,
        reportId: report.report_id,
        planId: activePlan?.plan_id,
        direction: activePlan?.direction,
        entryBounds: levels.entryBounds,
        stopPrice: levels.rawStop,
        entryLabel: awaitingEntry ? t("右侧观察区") : t("方案入场区"),
        stopLabel: t("方案失效位"),
        armedRoles,
      });
    },
  });

  if (!hasReports) return null;

  const effectivePreviewOn = previewEnabled && !layerView.hidden;
  const cardTitle = formatProjectionTitle({
    rulingState,
    activePlan,
    isRestingMode,
    language,
    t,
  });
  const isPendingLoad = !report && isLoadingReportDetail;

  const handleTogglePreview = () => {
    if (layerView.hidden) {
      writeLayersHidden(false);
      if (!previewEnabled) onTogglePreview();
      return;
    }
    onTogglePreview();
  };

  return (
    <section
      className={isPendingLoad ? "report-projection-rail report-projection-rail--loading" : "report-projection-rail"}
      aria-label={t("方案投影")}
      data-testid="report-projection-rail"
    >
      <ReportProjectionHead
        arming={arming}
        canArm={canArm}
        effectivePreviewOn={effectivePreviewOn}
        hasProjectableLevels={levels.hasProjectableLevels}
        layersHidden={layerView.hidden}
        onArm={() => void handleArm()}
        onOpenReport={onOpenReport}
        onTogglePreview={handleTogglePreview}
        planArmed={planArmed}
        report={report}
        sourceNote={sourceNote}
        sourceReportId={sourceReportId}
      />
      <ReportProjectionCardBody
        armError={armError}
        awaitingEntry={awaitingEntry}
        cardTitle={cardTitle}
        isConditionalAwaiting={isConditionalAwaiting}
        isLoadingReportDetail={isLoadingReportDetail}
        levels={levels}
        report={report}
        rulingState={rulingState}
      />
    </section>
  );
}
