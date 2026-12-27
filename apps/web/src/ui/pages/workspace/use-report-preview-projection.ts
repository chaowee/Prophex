import { useCallback, useMemo, useState } from "react";

import { useUiLanguage } from "@/ui/lib/i18n/ui-language";
import type { PlanBoxSuppression } from "@/ui/domains/workspace/chart-panel";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";
import {
  isPlanAwaitingTrigger,
  planBoxSuggestionsFromReport,
  reportLevelPreviewSuggestions,
  resolveSelectedExecutionPlan,
} from "./report-plan-box";

export function useReportPreviewProjection({
  selectedSymbolId,
  selectedReportId,
  reports,
  reportDetails,
}: {
  selectedSymbolId: string;
  selectedReportId: string;
  reports: ReportRecordResponse[];
  reportDetails: Record<string, ReportRecordResponse>;
}) {
  const language = useUiLanguage();
  const [previewDisabledIds, setPreviewDisabledIds] = useState<Set<string>>(() => new Set());

  const latestReport = reports[0];
  const rawChartReport = selectedReportId
    ? (reportDetails[selectedReportId] ?? null)
    : latestReport
      ? (reportDetails[latestReport.report_id] ?? null)
      : null;
  const chartReport =
    rawChartReport && rawChartReport.symbol.toUpperCase() === selectedSymbolId.toUpperCase() ? rawChartReport : null;
  const chartReportId = chartReport?.report_id ?? "";
  const isReportPreviewEnabled = Boolean(chartReportId && !previewDisabledIds.has(chartReportId));

  const toggleReportPreview = useCallback(() => {
    if (!chartReportId) return;
    setPreviewDisabledIds((current) => {
      const next = new Set(current);
      if (next.has(chartReportId)) next.delete(chartReportId);
      else next.add(chartReportId);
      return next;
    });
  }, [chartReportId]);

  const chartPlanBoxSuggestions = useMemo(
    () => (isReportPreviewEnabled ? planBoxSuggestionsFromReport(chartReport, language) : []),
    [chartReport, isReportPreviewEnabled, language],
  );
  const chartPreviewSuggestions = useMemo(
    () => (isReportPreviewEnabled ? reportLevelPreviewSuggestions(chartReport, language) : []),
    [chartReport, isReportPreviewEnabled, language],
  );
  const planBoxSuppression = useMemo<PlanBoxSuppression | null>(() => {
    if (!chartReport) return null;
    const selected = resolveSelectedExecutionPlan(chartReport.execution_plans);
    if (!selected || !isPlanAwaitingTrigger(selected.plan, selected.planMap)) return null;
    const direction = selected.planMap?.direction ?? selected.plan?.direction;
    const side = direction === "long" || direction === "short" ? direction : null;
    return side ? { reportId: chartReport.report_id, side } : null;
  }, [chartReport]);

  const resetPreview = useCallback(() => setPreviewDisabledIds(new Set()), []);

  return {
    isReportPreviewEnabled,
    toggleReportPreview,
    chartPreviewSuggestions,
    chartPlanBoxSuggestions,
    planBoxSuppression,
    resetPreview,
  };
}
