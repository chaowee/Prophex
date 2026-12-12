import { useEffect, useState } from "react";
import { Bell, Check, Eye } from "lucide-react";

import type { AnalysisTimeframe } from "@/generated/gateway-contracts";
import { usePriceAlerts } from "@/ui/lib/alerts-client";
import { formatErrorFact, gatewayErrorFact } from "@/ui/lib/gateway-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatDirectionLabel } from "@/ui/lib/presentation";
import { useChartLayerView, writeLayersHidden } from "@/ui/patterns/chart-panel/chart-layers-hidden";
import { Button } from "@/ui/primitives/button/Button";

import type { ReportRecordResponse } from "./report-client";
import { formatReportNumber, formatReportRange, parseReportPriceRange } from "./report-numbers";
import { armedPlanAlertRoles, armPlanAlerts, planAlertsArmed, requiredPlanAlertRoles } from "./report-plan-alerts";
import {
  isPlanAwaitingTrigger,
  resolveExecutionRulingState,
  resolveRestingWatchPlan,
  resolveSelectedExecutionPlan,
} from "./report-plan-box";
import { planStopLevel } from "./report-plan-levels";
import { formatPlanRulingState, formatPlanSetup } from "./report-quality-labels";
import { formatRrTag } from "./report-structure-labels";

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
  const [arming, setArming] = useState(false);
  const [armError, setArmError] = useState<string | null>(null);

  useEffect(() => {
    setArmError(null);
  }, [report?.report_id]);

  if (!hasReports) return null;

  const plans = report?.execution_plans ?? null;
  const rulingState = resolveExecutionRulingState(plans);
  const selected = resolveSelectedExecutionPlan(plans, { fallbackToFirstSlot: true });
  const resting = !selected ? resolveRestingWatchPlan(plans) : null;
  const activePlan = selected?.plan ?? resting?.plan ?? null;
  const activeMap = selected?.planMap ?? resting?.planMap ?? null;
  const isRestingMode = !selected && Boolean(resting);
  const isConditionalAwaiting = isPlanAwaitingTrigger(activePlan, activeMap);
  const awaitingEntry = isRestingMode || isConditionalAwaiting;

  const rawZone = activePlan?.entry_zone ?? report?.structured_levels?.observation_zone ?? null;
  const rawStop =
    activeMap?.stop_loss ?? planStopLevel(activePlan) ?? report?.structured_levels?.invalidation_level ?? null;
  const tp1 = activeMap?.targets.find((item) => item.role === "tp1") ?? null;
  const fallbackTarget = !activeMap ? (activePlan?.selected_target ?? activePlan?.targets[0] ?? null) : null;
  const hasProjectableLevels = Boolean(rawZone || rawStop || tp1 || fallbackTarget);

  const entryBounds = parseReportPriceRange(rawZone, activePlan?.entry_price_hint);
  const cleanStop = rawStop ? rawStop.replace(/,/g, "").trim() : null;
  const hasValidStop = Boolean(cleanStop && Number.isFinite(Number(cleanStop)) && Number(cleanStop) > 0);
  const armedRoles = armedPlanAlertRoles(alerts, report?.report_id);
  const requiredRoles = requiredPlanAlertRoles(hasValidStop);
  const planArmed = planAlertsArmed(alerts, report?.report_id, requiredRoles);
  const canArm = Boolean(report && entryBounds && (activePlan?.status === "actionable" || isRestingMode));

  const handleTogglePreview = () => {
    if (layerView.hidden) {
      writeLayersHidden(false);
      if (!previewEnabled) onTogglePreview();
      return;
    }
    onTogglePreview();
  };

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

  const effectivePreviewOn = previewEnabled && !layerView.hidden;

  let cardTitle = formatPlanRulingState(rulingState, language);
  if (activePlan) {
    const dir = formatDirectionLabel(activePlan.direction, language);
    const setup = formatPlanSetup(activePlan.setup, language);
    cardTitle = isRestingMode
      ? `${t("右侧观察")} · ${dir}${setup ? ` · ${setup}` : ""}`
      : `${dir}${setup ? ` · ${setup}` : ""}`;
  }

  const isPendingLoad = !report && isLoadingReportDetail;

  return (
    <section
      className={isPendingLoad ? "report-projection-rail report-projection-rail--loading" : "report-projection-rail"}
      aria-label={t("方案投影")}
      data-testid="report-projection-rail"
    >
      <div className="report-projection-rail__head">
        <div className="report-projection-rail__head-meta">
          <h3>{t("方案投影")}</h3>
          {sourceNote ? (
            sourceReportId && onOpenReport ? (
              <button
                type="button"
                className="report-projection-rail__source"
                onClick={() => onOpenReport(sourceReportId)}
              >
                {sourceNote}
              </button>
            ) : (
              <span className="report-projection-rail__source">{sourceNote}</span>
            )
          ) : null}
        </div>
        {report && (hasProjectableLevels || canArm) ? (
          <div className="report-projection-rail__actions">
            {hasProjectableLevels ? (
              <Button
                aria-pressed={effectivePreviewOn}
                leadingIcon={<Eye aria-hidden="true" size={12} />}
                onClick={handleTogglePreview}
                size="dense"
                title={layerView.hidden ? t("已开启隐藏图层，点击恢复显示并预览") : undefined}
                variant={effectivePreviewOn ? "solid" : "quiet"}
              >
                {t("预览")}
              </Button>
            ) : null}
            {canArm ? (
              <Button
                disabled={arming || planArmed}
                leadingIcon={planArmed ? <Check aria-hidden="true" size={12} /> : <Bell aria-hidden="true" size={12} />}
                onClick={() => void handleArm()}
                size="dense"
                variant="quiet"
              >
                {planArmed ? t("监控中") : t("设防")}
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>

      {!report ? (
        <p className="report-projection-rail__empty">
          {isLoadingReportDetail ? t("正在确认这份报告…") : t("从下方选择一份报告。")}
        </p>
      ) : (
        <div className="report-projection-rail__card" data-ruling-state={rulingState}>
          <div className="report-projection-rail__card-head">
            <strong>{cardTitle}</strong>
          </div>

          {hasProjectableLevels ? (
            <dl className="report-projection-rail__rows">
              {rawZone ? (
                <div>
                  <dt>{awaitingEntry ? t("观察区") : t("入场区")}</dt>
                  <dd>{formatReportRange(rawZone)}</dd>
                </div>
              ) : null}
              {rawStop ? (
                <div>
                  <dt>{isConditionalAwaiting ? t("暂定失效位") : t("止损")}</dt>
                  <dd className="report-projection-rail__dd--danger">{formatReportNumber(rawStop)}</dd>
                </div>
              ) : null}
              {tp1 ? (
                <div>
                  <dt>TP1</dt>
                  <dd className={!isConditionalAwaiting && tp1.rr ? "report-projection-rail__dd--ok" : undefined}>
                    {formatReportNumber(tp1.price)}
                    {!isConditionalAwaiting && tp1.rr ? ` · ${formatRrTag(tp1.rr, language)}` : ""}
                  </dd>
                </div>
              ) : fallbackTarget ? (
                <div>
                  <dt>{t("目标")}</dt>
                  <dd>{formatReportNumber(fallbackTarget)}</dd>
                </div>
              ) : null}
            </dl>
          ) : (
            <p className="report-projection-rail__empty">{t("当前无满足赔率门槛的执行或挂单预案，保持空仓观望。")}</p>
          )}
          {armError ? (
            <p className="report-projection-rail__error" role="alert">
              {armError}
            </p>
          ) : null}
        </div>
      )}
    </section>
  );
}
