import { Bell, Check, Eye } from "lucide-react";

import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { formatReportNumber, formatReportRange } from "@/ui/domains/report/report-numbers";
import { formatRrTag } from "./report-structure-labels";
import type { ProjectionLevelsState, ProjectionPlanState } from "./report-plan-projection-model";

export function ReportProjectionHead({
  report,
  sourceNote,
  sourceReportId,
  onOpenReport,
  hasProjectableLevels,
  canArm,
  effectivePreviewOn,
  layersHidden,
  arming,
  planArmed,
  onTogglePreview,
  onArm,
}: {
  report: ReportRecordResponse | null;
  sourceNote: string | null;
  sourceReportId: string | null;
  onOpenReport?: (reportId: string) => void;
  hasProjectableLevels: boolean;
  canArm: boolean;
  effectivePreviewOn: boolean;
  layersHidden: boolean;
  arming: boolean;
  planArmed: boolean;
  onTogglePreview: () => void;
  onArm: () => void;
}) {
  const t = useT();
  return (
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
              onClick={onTogglePreview}
              size="dense"
              title={layersHidden ? t("已开启隐藏图层，点击恢复显示并预览") : undefined}
              variant={effectivePreviewOn ? "solid" : "quiet"}
            >
              {t("预览")}
            </Button>
          ) : null}
          {canArm ? (
            <Button
              disabled={arming || planArmed}
              leadingIcon={planArmed ? <Check aria-hidden="true" size={12} /> : <Bell aria-hidden="true" size={12} />}
              onClick={onArm}
              size="dense"
              variant="quiet"
            >
              {planArmed ? t("监控中") : t("设防")}
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export function ReportProjectionCardBody({
  report,
  isLoadingReportDetail,
  rulingState,
  cardTitle,
  levels,
  awaitingEntry,
  isConditionalAwaiting,
  armError,
}: {
  report: ReportRecordResponse | null;
  isLoadingReportDetail: boolean;
  rulingState: ProjectionPlanState["rulingState"];
  cardTitle: string;
  levels: ProjectionLevelsState;
  awaitingEntry: boolean;
  isConditionalAwaiting: boolean;
  armError: string | null;
}) {
  const t = useT();
  const language = useUiLanguage();
  return (
    <>
      {!report ? (
        <p className="report-projection-rail__empty">
          {isLoadingReportDetail ? t("正在确认这份报告…") : t("从下方选择一份报告。")}
        </p>
      ) : (
        <div className="report-projection-rail__card" data-ruling-state={rulingState}>
          <div className="report-projection-rail__card-head">
            <strong>{cardTitle}</strong>
          </div>

          {levels.hasProjectableLevels ? (
            <dl className="report-projection-rail__rows">
              {levels.rawZone ? (
                <div>
                  <dt>{awaitingEntry ? t("观察区") : t("入场区")}</dt>
                  <dd>{formatReportRange(levels.rawZone)}</dd>
                </div>
              ) : null}
              {levels.rawStop ? (
                <div>
                  <dt>{isConditionalAwaiting ? t("暂定失效位") : t("止损")}</dt>
                  <dd className="report-projection-rail__dd--danger">{formatReportNumber(levels.rawStop)}</dd>
                </div>
              ) : null}
              {levels.tp1 ? (
                <div>
                  <dt>TP1</dt>
                  <dd
                    className={!isConditionalAwaiting && levels.tp1.rr ? "report-projection-rail__dd--ok" : undefined}
                  >
                    {formatReportNumber(levels.tp1.price)}
                    {!isConditionalAwaiting && levels.tp1.rr ? ` · ${formatRrTag(levels.tp1.rr, language)}` : ""}
                  </dd>
                </div>
              ) : levels.fallbackTarget ? (
                <div>
                  <dt>{t("目标")}</dt>
                  <dd>{formatReportNumber(levels.fallbackTarget)}</dd>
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
    </>
  );
}
