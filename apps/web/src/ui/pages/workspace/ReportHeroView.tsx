import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatDirectionLabel, formatTimeframeLabel } from "@/ui/lib/presentation";
import { EmphasisText } from "@/ui/domains/report/report-emphasis";

import type { ReportUserDecisionResponse } from "@/generated/gateway-response-contracts";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { formatPlanRulingState } from "./report-quality-labels";
import { formatReportConfidence } from "./report-structure-labels";
import { HeroCoordinateStrip } from "./ReportMasthead";
import { ReportDecisionStamp } from "./ReportDecisionStamp";
import { ReportOutcomeSection, type OutcomeLoadState } from "./ReportOutcomeSection";
import { SelectedPlanBlock } from "./report-plan-block";
import { ReportPositionSection } from "./report-position-section";
import { KeyLevelsFallback } from "./report-rail-sections";

function directionStampClass(direction: string | null | undefined): string {
  const normalized = (direction ?? "").toLowerCase();
  if (normalized === "long" || normalized === "bullish") {
    return "report-page__dir-stamp report-page__dir-stamp--bull";
  }
  if (normalized === "short" || normalized === "bearish") {
    return "report-page__dir-stamp report-page__dir-stamp--bear";
  }
  return "report-page__dir-stamp report-page__dir-stamp--neutral";
}

export function ReportHeroVerdict({
  report,
  outcomeState,
  onRetryOutcome,
  onDecisionUpdated,
  rulingState,
  primaryTimeframe,
  degradedCopy,
}: {
  report: ReportRecordResponse;
  outcomeState: OutcomeLoadState;
  onRetryOutcome: () => void;
  onDecisionUpdated?: (decision: ReportUserDecisionResponse | null) => void;
  rulingState: string | null;
  primaryTimeframe: string | null;
  degradedCopy: string | null;
}) {
  const t = useT();
  const language = useUiLanguage();
  return (
    <section className="report-page__hero-verdict" aria-label={t("分析结论")}>
      <div className="report-page__hero-head">
        <h3>{t("分析结论")}</h3>
        {rulingState ? (
          <span className="report-page__ruling-stamp">{formatPlanRulingState(rulingState, language)}</span>
        ) : null}
      </div>
      {report.summary || primaryTimeframe ? (
        <dl className="report-rail__facts report-page__stance-strip">
          {report.summary ? (
            <>
              <div>
                <dt>{t("方向")}</dt>
                <dd>
                  <span className={directionStampClass(report.summary.direction)}>
                    <span aria-hidden="true" className="report-page__dir-dot" />
                    {formatDirectionLabel(report.summary.direction, language)}
                  </span>
                </dd>
              </div>
              <div>
                <dt>{t("置信度")}</dt>
                <dd>{formatReportConfidence(report.summary.confidence, language)}</dd>
              </div>
            </>
          ) : null}
          {primaryTimeframe ? (
            <div>
              <dt>{t("分析周期")}</dt>
              <dd>{formatTimeframeLabel(primaryTimeframe, language)}</dd>
            </div>
          ) : null}
        </dl>
      ) : null}
      <p
        className="report-rail__thesis"
        data-testid="report-thesis"
        lang={report.summary?.thesis?.trim() ? report.output_language : undefined}
      >
        <EmphasisText text={report.summary?.thesis?.trim() ? report.summary.thesis : t("报告尚未生成核心结论。")} />
      </p>
      <div className="report-page__hero-bottom">
        <HeroCoordinateStrip report={report} />
        {degradedCopy ? (
          <p className="report-page__degraded" data-testid="report-degraded">
            {degradedCopy}
          </p>
        ) : null}
        {report.strategic_tension ? (
          <p className="report-page__strategic-tension" data-testid="report-strategic-tension">
            {report.strategic_tension}
          </p>
        ) : null}
        <div className="report-page__verdict-footer">
          <ReportOutcomeSection onRetry={onRetryOutcome} state={outcomeState} variant="inline" />
          <ReportDecisionStamp
            reportId={report.report_id}
            initialDecision={report.user_decision}
            onUpdated={onDecisionUpdated}
          />
          {report.summary ? (
            <p className="report-page__note">
              {t("置信度是模型自评的把握度，不是概率；与「数据明细」里各方的自评不可横向比较。")}
            </p>
          ) : null}
        </div>
      </div>
    </section>
  );
}

export function ReportHeroTicket({
  report,
  hasPlans,
  hasLevels,
  primaryTimeframe,
}: {
  report: ReportRecordResponse;
  hasPlans: boolean;
  hasLevels: boolean;
  primaryTimeframe: string | null;
}) {
  const t = useT();
  const plans = report.execution_plans;
  const sectionLabel = hasPlans ? t("执行方案") : hasLevels ? t("关键价位") : t("仓位换算");
  return (
    <section className="report-page__hero-ticket" aria-label={sectionLabel}>
      <div className="report-page__hero-head">
        <h3 className="report-page__ticket-title">{sectionLabel}</h3>
      </div>
      {hasPlans && plans ? (
        <SelectedPlanBlock
          levels={report.structured_levels}
          livePrice={report.live_price}
          livePriceAt={report.live_price_at}
          plans={plans}
          position={report.position_result}
          reportId={report.report_id}
          symbol={report.symbol}
          timeframe={primaryTimeframe}
        />
      ) : (
        <>
          {hasLevels ? <KeyLevelsFallback levels={report.structured_levels} /> : null}
          {report.position_result ? <ReportPositionSection position={report.position_result} /> : null}
        </>
      )}
    </section>
  );
}
