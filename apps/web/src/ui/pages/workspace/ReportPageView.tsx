import { memo, useCallback, useEffect, useState } from "react";

import { formatErrorFact, gatewayErrorFact, GatewayRequestError, type ErrorFact } from "@/ui/lib/gateway-client";
import { joinList, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { formatDataQualityLabel, formatDirectionLabel, formatTimeframeLabel } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button/Button";

import { HeroCoordinateStrip, ReportMasthead } from "./ReportMasthead";
import { ReportDecisionStamp } from "./ReportDecisionStamp";
import { ReportNarrative } from "./report-page-sections";
import { ReportOutcomeSection, type OutcomeLoadState } from "./ReportOutcomeSection";
import { SelectedPlanBlock } from "./report-plan-block";
import { resolveExecutionRulingState } from "./report-plan-box";
import { ReportPositionSection } from "./report-position-section";
import { formatPlanRulingState } from "./report-quality-labels";
import { hasReportDataRailContent, hasReportNarrativeContent } from "./report-rail-model";
import { KeyLevelsFallback, ReportDataRail } from "./report-rail-sections";
import { ReportBackground } from "./report-background";
import { ReportDetails } from "./ReportDetails";
import { EmphasisText } from "./report-emphasis";
import { loadReportDetail, loadReportOutcome, type ReportRecordResponse } from "./report-client";
import {
  formatDegradedStagesNotice,
  formatMissingSourceLabel,
  formatReportConfidence,
} from "./report-structure-labels";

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

type ReferenceNote = "updated" | "deleted" | "unreadable" | null;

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
  const [referenceNote, setReferenceNote] = useState<ReferenceNote>(null);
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

function ReportBody({
  report,
  outcomeState,
  referenceNote,
  onOpenReport,
  onRetryOutcome,
}: {
  report: ReportRecordResponse;
  outcomeState: OutcomeLoadState;
  referenceNote: ReferenceNote;
  onOpenReport: (reportId: string) => void;
  onRetryOutcome: () => void;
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

  const dataGapNode = dataGap ? (
    <p className="report-page__gap">
      {report.data_quality?.missing_sources.length
        ? t("缺少：{list}", {
            list: joinList(
              language,
              report.data_quality.missing_sources.map((src) => formatMissingSourceLabel(src, language)),
            ),
          })
        : formatDataQualityLabel(report.data_quality?.status, language)}
    </p>
  ) : null;

  const historyNode = report.reference ? (
    <p className="report-rail__reference">
      {referenceNote === "deleted" ? (
        <span className="report-rail__reference-text">{t("被引用报告")}</span>
      ) : (
        <button
          className="report-rail__reference-link"
          onClick={() => onOpenReport(report.reference?.report_id ?? "")}
          type="button"
        >
          {t("查看被引用报告")}
        </button>
      )}
      {referenceNote === "updated" ? <span className="report-rail__reference-note">{t("（此后已更新）")}</span> : null}
      {referenceNote === "deleted" ? <span className="report-rail__reference-note">{t("（已被删除）")}</span> : null}
      {referenceNote === "unreadable" ? (
        <span className="report-rail__reference-note">{t("（它现在的状态这次没读到）")}</span>
      ) : null}
    </p>
  ) : null;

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
              <ReportDecisionStamp reportId={report.report_id} initialDecision={report.user_decision} />
              {report.summary ? (
                <p className="report-page__note">
                  {t("置信度是模型自评的把握度，不是概率；与「数据明细」里各方的自评不可横向比较。")}
                </p>
              ) : null}
            </div>
          </div>
        </section>

        {hasTicket ? (
          <section
            className="report-page__hero-ticket"
            aria-label={hasPlans ? t("执行方案") : hasLevels ? t("关键价位") : t("仓位换算")}
          >
            <div className="report-page__hero-head">
              <h3 className="report-page__ticket-title">
                {hasPlans ? t("执行方案") : hasLevels ? t("关键价位") : t("仓位换算")}
              </h3>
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
