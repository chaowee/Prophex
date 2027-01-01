import { memo, useCallback, useEffect, useState } from "react";

import { formatErrorFact, gatewayErrorFact, GatewayRequestError, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button/Button";

import { ReportMasthead } from "./ReportMasthead";
import { ReportHeroTicket, ReportHeroVerdict } from "./ReportHeroView";
import { ReportDataGapNote, ReportHistoryNote, type ReportReferenceNote } from "./ReportPageNotes";
import { ReportNarrative } from "./report-page-sections";
import type { OutcomeLoadState } from "./ReportOutcomeSection";
import { resolveExecutionRulingState } from "./report-plan-box";
import { hasReportDataRailContent, hasReportNarrativeContent } from "./report-rail-model";
import { ReportDataRail } from "./report-rail-sections";
import { ReportBackground } from "./report-background";
import { ReportDetails } from "./ReportDetails";
import type { ReportUserDecisionResponse } from "@/generated/gateway-response-contracts";
import { loadReportDetail, loadReportOutcome, type ReportRecordResponse } from "@/ui/domains/report/report-client";
import { formatDegradedStagesNotice } from "./report-structure-labels";

/**
 * 买方战术作战单整页视图（1260px 三层架构）：
 * ① 顶部双联决断与战术执行票据（左：终审结论、盘面结构坐标条与内联实盘核验；右：三态诚实执行/观察预案票据）；
 * ② 中部主栏与空间价位轨（左：单张去盒化四章因果备忘录；右：纵向空间价位尺、客观读数与质量边界）；
 * ③ 底部全宽折叠审计抽屉（制作溯源、信号事件流、五角色一手论证卡与评估明细）。
 */

type DetailState =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error"; message: ErrorFact }
  | { kind: "ready"; report: ReportRecordResponse };

export const ReportPageView = memo(function ReportPageView({
  reportId,
  symbol,
  onBack,
  onOpenReport,
  onAskInChat,
}: {
  reportId: string;
  symbol: string;
  onBack: () => void;
  onOpenReport: (reportId: string) => void;
  onAskInChat?: (reportId: string) => void;
}) {
  const t = useT();
  const [state, setState] = useState<DetailState>({ kind: "loading" });
  const [outcomeState, setOutcomeState] = useState<OutcomeLoadState>({ kind: "idle" });
  const [referenceNote, setReferenceNote] = useState<ReportReferenceNote>(null);
  const [revision, setRevision] = useState(0);
  const [outcomeRevision, setOutcomeRevision] = useState(0);

  const load = useCallback(
    async (signal: AbortSignal) => {
      try {
        const report = await loadReportDetail(reportId, { signal });
        if (signal.aborted) return;
        setState({ kind: "ready", report });
      } catch (error) {
        if (signal.aborted) return;
        if (error instanceof GatewayRequestError && error.status === 404) {
          setState({ kind: "missing" });
          return;
        }
        setState({ kind: "error", message: gatewayErrorFact(error, "报告详情") });
      }
    },
    [reportId],
  );

  useEffect(() => {
    const controller = new AbortController();
    setState({ kind: "loading" });
    void load(controller.signal);
    return () => controller.abort();
  }, [load, reportId, revision]);

  useEffect(() => {
    const controller = new AbortController();
    setOutcomeState({ kind: "loading" });
    void loadReportOutcome(reportId, { signal: controller.signal })
      .then((outcome) => {
        if (!controller.signal.aborted) setOutcomeState({ kind: "ready", outcome });
      })
      .catch(() => {
        if (!controller.signal.aborted) setOutcomeState({ kind: "error" });
      });
    return () => controller.abort();
  }, [outcomeRevision, reportId, revision]);

  const report = state.kind === "ready" ? state.report : null;
  const titleSymbol = report?.symbol ?? symbol;
  const referenceId = report?.reference?.report_id ?? null;
  const reportUpdatedAt = report?.updated_at ?? null;
  useEffect(() => {
    if (referenceId === null || reportUpdatedAt === null) {
      setReferenceNote(null);
      return;
    }
    const controller = new AbortController();
    setReferenceNote(null);
    void loadReportDetail(referenceId, { signal: controller.signal })
      .then((referenced) => {
        if (controller.signal.aborted) return;
        const referencedAt = Date.parse(referenced.updated_at);
        const ownAt = Date.parse(reportUpdatedAt);
        setReferenceNote(
          Number.isFinite(referencedAt) && Number.isFinite(ownAt) && referencedAt > ownAt ? "updated" : null,
        );
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (error instanceof GatewayRequestError && error.status === 404) {
          setReferenceNote("deleted");
          return;
        }
        setReferenceNote("unreadable");
      });
    return () => controller.abort();
  }, [referenceId, reportUpdatedAt]);

  const olderId = report?.older_report_id ?? null;
  const newerId = report?.newer_report_id ?? null;

  return (
    <article className="report-page" data-testid="report-page">
      <ReportMasthead
        newerId={newerId}
        olderId={olderId}
        onAskInChat={onAskInChat}
        onBack={onBack}
        onOpenReport={onOpenReport}
        outcomeState={outcomeState}
        report={report}
        titleSymbol={titleSymbol}
      />

      {state.kind === "loading" ? (
        <p className="report-page__status" role="status">
          <span className="shimmer-text">{t("正在读取报告…")}</span>
        </p>
      ) : null}
      {state.kind === "missing" ? (
        <section className="report-page__status" role="alert" data-testid="report-page-missing">
          <p>{t("这份报告不存在——它可能已经被删除。")}</p>
        </section>
      ) : null}
      {state.kind === "error" ? (
        <section className="report-page__status" role="alert">
          <p>{formatErrorFact(state.message)}</p>
          <Button size="compact" variant="quiet" onClick={() => setRevision((current) => current + 1)}>
            {t("重试")}
          </Button>
        </section>
      ) : null}
      {state.kind === "ready" ? (
        <ReportBody
          onDecisionUpdated={(decision) =>
            setState((current) =>
              current.kind === "ready"
                ? { kind: "ready", report: { ...current.report, user_decision: decision } }
                : current,
            )
          }
          onOpenReport={onOpenReport}
          onRetryOutcome={() => setOutcomeRevision((current) => current + 1)}
          outcomeState={outcomeState}
          referenceNote={referenceNote}
          report={state.report}
        />
      ) : null}
    </article>
  );
});

function ReportBody({
  report,
  outcomeState,
  referenceNote,
  onOpenReport,
  onRetryOutcome,
  onDecisionUpdated,
}: {
  report: ReportRecordResponse;
  outcomeState: OutcomeLoadState;
  referenceNote: ReportReferenceNote;
  onOpenReport: (reportId: string) => void;
  onRetryOutcome: () => void;
  onDecisionUpdated: (decision: ReportUserDecisionResponse | null) => void;
}) {
  const t = useT();
  const language = useUiLanguage();
  const dataGap = Boolean(report.data_quality && report.data_quality.status !== "complete");
  const quality = report.quality_score;
  const issues = report.quality_issues ?? [];
  const comparisonFallback = report.reference?.comparison_summary?.trim() || null;
  const primaryTimeframe = report.provenance?.primary_timeframe ?? report.summary?.primary_timeframe ?? null;
  const plans = report.execution_plans;
  const hasPlans = Boolean(plans && (plans.long_plan || plans.short_plan || plans.candidates?.length));
  const hasLevels = Boolean(report.structured_levels?.observation_zone || report.structured_levels?.invalidation_level);
  const rulingState = plans ? resolveExecutionRulingState(plans) : null;
  const degradedCopy = formatDegradedStagesNotice(report, language);
  const hasTicket = hasPlans || hasLevels || Boolean(report.position_result);

  const dataGapNode = <ReportDataGapNote dataQuality={report.data_quality} />;
  const historyNode = (
    <ReportHistoryNote reference={report.reference} referenceNote={referenceNote} onOpenReport={onOpenReport} />
  );

  const hasBackground = Boolean(report.derivatives_context);
  const hasReference = Boolean(report.reference);
  const hasNarrative = hasReportNarrativeContent({
    digest: report.digest,
    comparisonFallback,
    hasBackground,
    hasDataGapExtra: dataGap,
    hasReference,
    hasHistory: hasReference,
  });
  const hasDataRail = hasReportDataRailContent({
    priceLadder: report.price_ladder,
    segment: report.segment_context,
    timeframeAlignment: report.timeframe_alignment,
    signals: report.signal_events,
    quality,
    issues,
    language,
  });
  const hasBody = hasNarrative || hasDataRail;
  const bodySingle = hasBody && (!hasNarrative || !hasDataRail);

  return (
    <div className="report-page__sheet" data-testid="report-sheet">
      <div className={hasTicket ? "report-page__hero" : "report-page__hero report-page__hero--single"}>
        <ReportHeroVerdict
          degradedCopy={degradedCopy}
          onDecisionUpdated={onDecisionUpdated}
          onRetryOutcome={onRetryOutcome}
          outcomeState={outcomeState}
          primaryTimeframe={primaryTimeframe}
          report={report}
          rulingState={rulingState}
        />
        {hasTicket ? (
          <ReportHeroTicket
            hasLevels={hasLevels}
            hasPlans={hasPlans}
            primaryTimeframe={primaryTimeframe}
            report={report}
          />
        ) : null}
      </div>

      {hasBody ? (
        <div className={bodySingle ? "report-page__body report-page__body--single" : "report-page__body"}>
          {hasNarrative ? (
            <div className="report-page__main">
              <ReportNarrative
                background={hasBackground ? <ReportBackground report={report} /> : null}
                comparisonFallback={comparisonFallback}
                contentLanguage={report.output_language}
                dataGapExtra={dataGapNode}
                digest={report.digest}
                hasReference={hasReference}
                history={historyNode}
              />
            </div>
          ) : null}
          {hasDataRail ? (
            <aside className="report-page__data" aria-label={t("数据栏")}>
              <ReportDataRail
                contentLanguage={report.output_language}
                issues={issues}
                priceLadder={report.price_ladder}
                quality={quality}
                segment={report.segment_context}
                showExecutionPlan={false}
                signals={report.signal_events}
                timeframeAlignment={report.timeframe_alignment}
              />
            </aside>
          ) : null}
        </div>
      ) : null}

      <ReportDetails report={report} quality={quality} issues={issues} />
    </div>
  );
}
