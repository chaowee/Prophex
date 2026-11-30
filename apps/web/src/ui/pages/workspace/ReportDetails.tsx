import { ChevronRight } from "lucide-react";

import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";

import { formatQualityDimension, formatIssueLocation } from "./report-quality-labels";
import { PersonaViewsRail, SignalEventRail } from "./report-signal-sections";
import { InputProvenanceSection } from "./report-input-provenance";
import type { ReportRecordResponse } from "./report-client";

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

/**
 * 报告底部的「数据明细」全宽折叠审计抽屉：
 * 收纳制作溯源、完整信号事件流、五角色一手论证卡与质量评估明细。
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
  const hasQualityBlock = Boolean(quality) || issueList.length > 0;
  if (!hasDetailMaterial(report, hasQualityBlock)) return null;
  return (
    <details className="report-page__details report-page__card" data-testid="report-details">
      <summary className="report-fold-summary report-page__details-summary">
        <ChevronRight aria-hidden="true" className="report-fold-chevron" size={14} strokeWidth={2} />
        <span>{detailSummary(report, hasQualityBlock, t)}</span>
      </summary>
      <div className="report-page__details-body">
        {report.provenance ? <InputProvenanceSection provenance={report.provenance} /> : null}
        <SignalEventRail events={report.signal_events} />
        <PersonaViewsRail plans={report.execution_plans} views={report.persona_views} />
        {hasQualityBlock ? (
          <section className="report-quality" aria-label={t("评估")} data-testid="report-quality">
            <div className="report-rail__detail-head">
              <h4>{t("评估")}</h4>
            </div>
            {quality && Object.keys(quality.dimensions).length > 0 ? (
              <dl className="report-page__level-rows">
                {Object.entries(quality.dimensions).map(([dimension, score]) => (
                  <div key={dimension}>
                    <dt>{formatQualityDimension(dimension, language)}</dt>
                    <dd>{score}</dd>
                  </div>
                ))}
              </dl>
            ) : null}
            {issueList.length > 0 ? (
              <ul className="report-quality__issues">
                {issueList.map((issue, index) => {
                  const location = formatIssueLocation(issue.location, language);
                  return (
                    <li key={`${issue.type}-${index}`}>
                      <span className={`report-quality__severity report-quality__severity--${issue.severity}`}>
                        {t(QUALITY_SEVERITY_LABELS[issue.severity] ?? issue.severity)}
                      </span>
                      <span>{issue.detail || issue.type}</span>
                      {location ? <em className="report-quality__location">{location}</em> : null}
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </section>
        ) : null}
      </div>
    </details>
  );
}
