import { ChevronRight } from "lucide-react";

import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";

import { formatQualityDimension, formatIssueLocation } from "./report-quality-labels";
import { PersonaViewsRail, SignalEventRail } from "./report-signal-sections";
import { InputProvenanceSection } from "./report-input-provenance";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";

const QUALITY_SEVERITY_LABELS: Record<string, string> = {
  error: "严重",
  warning: "警告",
  info: "提示",
};

/** 明细折叠抽屉只在真有材料时出现：空折叠会让人点开一次"什么都没有"。 */
function hasDetailMaterial(report: ReportRecordResponse, hasQualityBlock: boolean): boolean {
  return (
    Boolean(report.provenance) ||
    hasQualityBlock ||
    Boolean(report.signal_events?.length) ||
    Boolean(report.persona_views?.length)
  );
}

/** 收起的标题行只列出当前报告实际包含的核对分项。 */
function detailSummary(report: ReportRecordResponse, hasQualityBlock: boolean, t: ReturnType<typeof useT>): string {
  const parts = [
    report.provenance ? t("本次输入") : null,
    report.signal_events?.length ? t("指标") : null,
    report.persona_views?.length ? t("角色论证") : null,
    hasQualityBlock ? t("质量审计") : null,
  ].filter((part): part is string => part !== null);
  return parts.length ? t("数据明细（{parts}）", { parts: parts.join(" · ") }) : t("数据明细");
}

function qualityIssueClass(severity: string): string {
  if (severity === "error") return "report-rail__quality-issue report-rail__quality-issue--error";
  if (severity === "info") return "report-rail__quality-issue report-rail__quality-issue--info";
  return "report-rail__quality-issue";
}

/**
 * 报告底部的「数据明细」同轴双栏折叠审计抽屉：
 * 延续全页 `minmax(0, 1fr) 416px` 纵向发丝线中轴——左主栏收纳各方观点与完整信号事件流，
 * 右审计轨收纳制作溯源与质量审计明细；单侧缺失时自动退化为限宽单栏。
 */
export function ReportDetails({
  report,
  quality,
  issues,
}: {
  report: ReportRecordResponse;
  quality: ReportRecordResponse["quality_score"] | undefined;
  issues: ReportRecordResponse["quality_issues"];
}) {
  const t = useT();
  const language = useUiLanguage();

  const issueList = issues ?? [];
  const hasDimensions = Boolean(quality && Object.keys(quality.dimensions).length > 0);
  const hasQualityBlock = Boolean(quality) || issueList.length > 0;
  if (!hasDetailMaterial(report, hasQualityBlock)) return null;

  const hasLeft = Boolean(report.persona_views?.length || report.signal_events?.length);
  const hasRight = Boolean(report.provenance || hasQualityBlock);
  const detailsSingle = !hasLeft || !hasRight;

  return (
    <details className="report-page__details" data-testid="report-details">
      <summary className="report-fold-summary report-page__details-summary">
        <ChevronRight aria-hidden="true" className="report-fold-chevron" size={14} strokeWidth={2} />
        <span>{detailSummary(report, hasQualityBlock, t)}</span>
        <span className="report-fold-summary__print-hint">{t("含完整明细，可在应用或 HTML 中查看")}</span>
      </summary>
      <div
        className={
          detailsSingle ? "report-page__details-body report-page__details-body--single" : "report-page__details-body"
        }
      >
        {hasLeft ? (
          <div className="report-page__details-main">
            <PersonaViewsRail
              contentLanguage={report.output_language}
              plans={report.execution_plans}
              views={report.persona_views}
            />
            <SignalEventRail contentLanguage={report.output_language} events={report.signal_events} />
          </div>
        ) : null}
        {hasRight ? (
          <div className="report-page__details-rail">
            {report.provenance ? (
              <InputProvenanceSection contentLanguage={report.output_language} provenance={report.provenance} />
            ) : null}
            {hasQualityBlock ? (
              <section className="report-page__rail-section" aria-label={t("质量审计")} data-testid="report-quality">
                <div className="report-page__section-head">
                  <h4>{t("质量审计")}</h4>
                  {issueList.length > 0 ? (
                    <span className="report-page__section-count">{t("{count} 条", { count: issueList.length })}</span>
                  ) : null}
                </div>
                {hasDimensions && quality ? (
                  <div className="report-page__rail-group">
                    <dl className="report-page__level-rows">
                      {Object.entries(quality.dimensions).map(([dimension, score]) => (
                        <div key={dimension}>
                          <dt>{formatQualityDimension(dimension, language)}</dt>
                          <dd>{score}</dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                ) : null}
                {issueList.length > 0 ? (
                  <div
                    className={
                      hasDimensions
                        ? "report-page__rail-group report-page__rail-group--divided"
                        : "report-page__rail-group"
                    }
                  >
                    <ul className="report-page__quality-warnings">
                      {issueList.map((issue, index) => {
                        const location = formatIssueLocation(issue.location, language);
                        return (
                          <li key={`${issue.type}-${index}`} className={qualityIssueClass(issue.severity)}>
                            <div className="report-rail__quality-head">
                              <span className="report-rail__quality-severity">
                                {t(QUALITY_SEVERITY_LABELS[issue.severity] ?? issue.severity)}
                              </span>
                              {location ? <span className="report-rail__quality-location">{location}</span> : null}
                            </div>
                            <span className="report-rail__quality-detail" lang={report.output_language}>
                              {issue.detail || issue.type}
                            </span>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ) : null}
              </section>
            ) : null}
          </div>
        ) : null}
      </div>
    </details>
  );
}
