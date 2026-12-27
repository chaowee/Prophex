import { useEffect, useRef } from "react";

import type { OutputLanguage } from "@/generated/gateway-contracts";
import { notifyDesktopPdfExportSettled } from "@/ui/lib/export-save";
import { translate, useT, useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import {
  formatReportStatusLabel,
  formatStageLabel,
  formatTimeframeLabel,
  formatTimestampOrDash,
} from "@/ui/lib/presentation";
import { formatAnalysisPresetLabel } from "@/ui/domains/workspace/chart-panel/analysis-indicator-preferences";
import { DocumentExportMenu } from "@/ui/patterns/document-export-menu";
import { Button } from "@/ui/primitives/button/Button";

import type { OutcomeLoadState } from "./ReportOutcomeSection";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import {
  exportReportFile,
  printWithCollapsedDetails,
  registerPrintLifecycle,
  reportExportBaseName,
  REPORT_PRINT_COLLAPSE_SELECTOR,
} from "@/ui/domains/report/report-export";
import { exportReportMarkdownFile } from "./report-markdown-export";
import { formatReportNumber, formatReportRange } from "@/ui/domains/report/report-numbers";
import { formatReferenceAlignment, formatSegmentLocation } from "./report-quality-labels";

type ReportTranslator = ReturnType<typeof useT>;

function partialReasonCopy(report: ReportRecordResponse, t: ReportTranslator, language: OutputLanguage): string | null {
  if (report.status !== "partial" || !report.partial_reason) return null;
  if (report.partial_reason === "stage_failed") {
    const stage = report.failed_stage ? formatStageLabel(report.failed_stage, language) : null;
    return stage
      ? t("流程在「{stage}」阶段中断；这份报告保留的是中断前已生成的结论。", { stage })
      : t("流程中断；这份报告保留的是中断前已生成的结论。");
  }
  if (report.partial_reason === "evaluator_not_passed") {
    return t("质量评估没有判定通过，报告保留为部分结果。");
  }
  if (report.partial_reason === "cancelled") {
    return t("这次分析被取消，报告保留的是取消前已生成的结论。");
  }
  return null;
}

function buildSnapshotMetaParts(report: ReportRecordResponse, t: ReportTranslator, language: OutputLanguage): string[] {
  const parts: string[] = [];
  parts.push(formatTimestampOrDash(report.updated_at));
  if (report.status !== "completed") {
    parts.push(formatReportStatusLabel(report.status, language));
  }
  if (report.live_price) {
    parts.push(t("定格现价 {price}", { price: formatReportNumber(report.live_price) }));
  }
  const primaryTf = report.provenance?.primary_timeframe ?? report.summary?.primary_timeframe ?? null;
  const refTfs = report.provenance?.reference_timeframes ?? [];
  if (primaryTf) {
    const mainLabel = formatTimeframeLabel(primaryTf, language);
    if (refTfs.length > 0) {
      const refsLabel = refTfs.map((tf) => formatTimeframeLabel(tf, language)).join("/");
      parts.push(t("主周期 {main}（参考 {refs}）", { main: mainLabel, refs: refsLabel }));
    } else {
      parts.push(t("主周期 {main}", { main: mainLabel }));
    }
  }
  const mode = report.provenance?.indicator_mode;
  if (mode === "preset" && report.provenance?.indicator_preset) {
    parts.push(`${t("流派预设")} · ${t(formatAnalysisPresetLabel(report.provenance.indicator_preset))}`);
  } else if (mode === "custom") {
    const usedCount = report.provenance?.indicators_used?.length ?? 0;
    parts.push(
      usedCount > 0
        ? t("自定义方案（{count} 项）", { count: usedCount }, usedCount === 1 ? "report.custom_scheme.one" : undefined)
        : t("纯裸 K（无技术指标）"),
    );
  }
  return parts;
}

export function ReportMasthead({
  titleSymbol,
  report,
  outcomeState,
  olderId,
  newerId,
  onBack,
  onOpenReport,
  onAskInChat,
}: {
  titleSymbol: string;
  report: ReportRecordResponse | null;
  outcomeState: OutcomeLoadState;
  olderId: string | null;
  newerId: string | null;
  onBack: () => void;
  onOpenReport: (reportId: string) => void;
  onAskInChat?: (reportId: string) => void;
}) {
  const t = useT();
  const notify = useOptionalNotify();
  const language = useUiLanguage();
  const headerRef = useRef<HTMLElement | null>(null);
  const partialCopy = report ? partialReasonCopy(report, t, language) : null;
  const metaParts = report ? buildSnapshotMetaParts(report, t, language) : [];
  const printBaseName = report ? reportExportBaseName(report) : null;

  useEffect(() => {
    if (!printBaseName) return;
    return registerPrintLifecycle(
      REPORT_PRINT_COLLAPSE_SELECTOR,
      printBaseName,
      () => headerRef.current,
      (settled) => notifyDesktopPdfExportSettled(notify, t, settled),
    );
  }, [notify, printBaseName, t]);

  return (
    <header className="page-head" ref={headerRef}>
      <div className="page-head__intro">
        <h1 className="report-page__title">{t("{symbol} 报告", { symbol: titleSymbol }, "report.title")}</h1>
        {report?.document_no || metaParts.length > 0 ? (
          <p className="report-page__meta">
            {report?.document_no ? (
              <span className="report-page__meta-doc-no">
                {metaParts.length > 0
                  ? `${t("编号 {no}", { no: report.document_no })} · `
                  : t("编号 {no}", { no: report.document_no })}
              </span>
            ) : null}
            {metaParts.join(" · ")}
          </p>
        ) : null}
        {partialCopy ? (
          <p className="report-page__partial-reason" data-testid="report-partial-reason">
            {partialCopy}
          </p>
        ) : null}
      </div>
      {report?.document_no ? (
        <span className="report-page__doc-no-stamp" data-testid="report-doc-no-stamp">
          {report.document_no}
        </span>
      ) : null}
      <div className="page-head__actions">
        {report && onAskInChat ? (
          <Button size="compact" variant="quiet" onClick={() => onAskInChat(report.report_id)}>
            {t("在会话中提问")}
          </Button>
        ) : null}
        {report ? (
          <DocumentExportMenu
            menuLabel={t("导出报告")}
            onExportHtml={() => {
              const reportLang = normalizeOutputLanguage(report.output_language);
              return exportReportFile({
                fileName: `${reportExportBaseName(report)}.html`,
                language: reportLang,
                title: translate("{symbol} 报告", reportLang, { symbol: report.symbol }, "report.title"),
              });
            }}
            onExportMarkdown={() =>
              exportReportMarkdownFile({
                fileName: `${reportExportBaseName(report)}.md`,
                outcomeState,
                report,
              })
            }
            onPrint={() => printWithCollapsedDetails(REPORT_PRINT_COLLAPSE_SELECTOR, reportExportBaseName(report))}
          />
        ) : null}
        {olderId ? (
          <Button size="compact" variant="quiet" onClick={() => onOpenReport(olderId)}>
            {t("更早一份")}
          </Button>
        ) : null}
        {newerId ? (
          <Button size="compact" variant="quiet" onClick={() => onOpenReport(newerId)}>
            {t("更新一份")}
          </Button>
        ) : null}
        <Button size="compact" variant="quiet" onClick={onBack}>
          {t("返回工作台")}
        </Button>
      </div>
    </header>
  );
}

export function HeroCoordinateStrip({ report }: { report: ReportRecordResponse }) {
  const t = useT();
  const language = useUiLanguage();
  const items: Array<{ label: string; value: string }> = [];

  const higher = report.timeframe_alignment?.higher;
  const lower = report.timeframe_alignment?.lower;
  const mtfParts = [
    higher && higher.alignment !== "insufficient"
      ? `${t("高周期")} ${formatReferenceAlignment(higher.alignment, language)}`
      : null,
    lower && lower.alignment !== "insufficient"
      ? `${t("低周期")} ${formatReferenceAlignment(lower.alignment, language)}`
      : null,
  ].filter((part): part is string => Boolean(part));
  if (mtfParts.length > 0) {
    items.push({ label: t("多周期背景"), value: mtfParts.join(" · ") });
  }

  const seg = report.segment_context;
  if (seg?.box && seg.location && seg.location !== "unknown") {
    const loc = formatSegmentLocation(seg.location, language);
    const depAtr = seg.departure?.atr_multiple ? formatReportNumber(seg.departure.atr_multiple) : null;
    const boxRange =
      !depAtr && seg.box.lower && seg.box.upper ? formatReportRange(`${seg.box.lower} - ${seg.box.upper}`) : null;
    items.push({
      label: t("箱体坐标"),
      value: depAtr ? `${loc} · ${t("偏离 {atr} ATR", { atr: depAtr })}` : boxRange ? `${loc} · ${boxRange}` : loc,
    });
  }

  if (seg?.poc_wall_price) {
    const poc = formatReportNumber(seg.poc_wall_price);
    const va =
      seg.val_price && seg.vah_price
        ? `${t("价值区")} ${formatReportRange(`${seg.val_price} - ${seg.vah_price}`)}`
        : null;
    items.push({
      label: t("筹码重心"),
      value: va ? `POC ${poc} · ${va}` : `POC ${poc}`,
    });
  }

  if (report.structured_levels?.invalidation_level) {
    items.push({
      label: t("系统证伪位"),
      value: t("边界 {price}", { price: formatReportNumber(report.structured_levels.invalidation_level) }),
    });
  }

  if (items.length < 2) return null;

  return (
    <dl className="report-page__coord-strip" data-testid="report-hero-coordinates">
      {items.map((item) => (
        <div key={item.label}>
          <dt>{item.label}</dt>
          <dd>{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}
