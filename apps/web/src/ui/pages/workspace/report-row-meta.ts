import { currentUiLanguage } from "@/ui/lib/i18n/ui-language";
import type { OutputLanguage } from "@/generated/gateway-contracts";
import { formatDirectionLabel, formatReportStatusLabel, formatTimeframeLabel } from "@/ui/lib/presentation";

import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import { resolveExecutionRulingState, resolveRestingWatchPlan, resolveSelectedExecutionPlan } from "./report-plan-box";
import { formatPlanGrade, formatPlanRulingState, formatPlanSetup } from "./report-quality-labels";

/**
 * 报告列表与「本次参考的历史报告」共用的一行结论。
 *
 * 有 `summary` 时说「方向 · confidence」；没有就如实说报告状态——不编「观察」。
 */
export function reportRowConclusionLabel(
  report: Pick<ReportRecordResponse, "summary" | "status">,
  language: OutputLanguage = currentUiLanguage(),
): string {
  if (!report.summary) {
    return formatReportStatusLabel(report.status, language);
  }
  const base = `${formatDirectionLabel(report.summary.direction, language)} · ${report.summary.confidence}`;
  return report.status === "partial" ? `${base} · ${formatReportStatusLabel("partial", language)}` : base;
}

type ReportPlanSummaryFields = Partial<
  Pick<ReportRecordResponse, "ruling_state" | "selected_plan_setup" | "selected_plan_grade" | "execution_plans">
>;

/** 报告列表行的方案状态摘要：严格区分激活选定方案、右侧挂单观察与空仓观望。 */
export function reportRowPlanLabel(
  report: ReportPlanSummaryFields,
  language: OutputLanguage = currentUiLanguage(),
): string | null {
  const ruling =
    report.ruling_state ?? (report.execution_plans ? resolveExecutionRulingState(report.execution_plans) : null);
  if (ruling === "resting_watch") {
    const resting = resolveRestingWatchPlan(report.execution_plans);
    const restingSetup = resting?.plan.setup ? formatPlanSetup(resting.plan.setup, language) : null;
    return restingSetup
      ? `${formatPlanRulingState("resting_watch", language)} · ${restingSetup}`
      : formatPlanRulingState("resting_watch", language);
  }
  if (ruling === "standby" && !report.selected_plan_setup && !report.selected_plan_grade) {
    return formatPlanRulingState("standby", language);
  }
  let setup = report.selected_plan_setup ?? null;
  let grade = report.selected_plan_grade ?? null;
  if (!setup && !grade && report.execution_plans) {
    const selected = resolveSelectedExecutionPlan(report.execution_plans, { fallbackToFirstSlot: false });
    setup = selected?.plan?.setup ?? null;
    grade = selected?.plan?.grade ?? null;
  }
  const parts = [
    setup ? formatPlanSetup(setup, language) : null,
    grade ? formatPlanGrade(grade, language) : null,
  ].filter((part): part is string => Boolean(part));
  return parts.length > 0 ? parts.join(" · ") : null;
}

/**
 * 紧凑报告标识（用于「本次参考的历史报告」与会话待发引用芯片）：
 * 组合周期、裁决方向·置信度与三态方案标签，不裸露机器 ID。
 */
export function formatReportCompactSummary(
  report: Pick<ReportRecordResponse, "symbol" | "status" | "summary"> & ReportPlanSummaryFields,
  options?: { includeSymbol?: boolean; language?: OutputLanguage },
): string {
  const language = options?.language ?? currentUiLanguage();
  const parts: string[] = [];
  if (options?.includeSymbol && report.symbol) {
    parts.push(report.symbol);
  }
  const tf = report.summary?.primary_timeframe
    ? formatTimeframeLabel(report.summary.primary_timeframe, language)
    : null;
  if (tf) parts.push(tf);
  if (report.summary) {
    parts.push(reportRowConclusionLabel(report, language));
  } else if (!options?.includeSymbol && report.symbol) {
    parts.push(report.symbol);
  } else if (report.status) {
    parts.push(formatReportStatusLabel(report.status, language));
  }
  const plan = reportRowPlanLabel(report, language);
  if (plan) parts.push(plan);
  return parts.filter(Boolean).join(" · ");
}
