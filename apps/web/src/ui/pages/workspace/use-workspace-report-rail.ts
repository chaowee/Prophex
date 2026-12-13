import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  formatErrorFact,
  gatewayErrorFact,
  GatewayRequestError,
  keyFact,
  type ErrorFact,
  type MessageFact,
} from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import { removeAlertsByReportIdInStore } from "@/ui/lib/alerts-client";
import { useUiLanguage } from "@/ui/lib/i18n/ui-language";
import { useNotify } from "@/ui/notifications/notification-contract";
import type { PlanBoxSuppression } from "@/ui/patterns/chart-panel";
import { deleteReport as deleteReportRequest } from "./report-client";
import {
  isPlanAwaitingTrigger,
  planBoxSuggestionsFromReport,
  reportLevelPreviewSuggestions,
  resolveSelectedExecutionPlan,
} from "./report-plan-box";
import { useWorkspaceReportDetails } from "./use-workspace-report-details";
import { useWorkspaceReports } from "./use-workspace-reports";

/**
 * 右栏报告域组合：清单/选中/翻页 + 详情缓存 + 引用选择 + 单源画布方案投影 + 删除。
 *
 * 点选任意报告行即在画布上预览该份报告的方案点位，点「打开」进入整页作战单。
 */
export function useWorkspaceReportRail({
  selectedSymbolId,
  openReportTab,
}: {
  selectedSymbolId: string;
  openReportTab: () => void;
}) {
  const notify = useNotify();
  const language = useUiLanguage();
  const activeSymbolRef = useRef(selectedSymbolId);
  activeSymbolRef.current = selectedSymbolId;
  const [referenceReportId, setReferenceReportId] = useState("");
  const [previewDisabledIds, setPreviewDisabledIds] = useState<Set<string>>(() => new Set());

  const dropReferenceOnListLoss = useCallback(() => setReferenceReportId(""), []);
  const {
    reports,
    reportsError,
    reportsLoaded,
    reportsTotal,
    hasMoreReports,
    isLoadingMoreReports,
    loadMoreReports,
    loadMoreReportsError,
    selectedReportId,
    setSelectedReportId,
    referenceReports,
    refreshReports,
  } = useWorkspaceReports({ selectedSymbolId, onListLost: dropReferenceOnListLoss });
  const {
    reportDetails,
    reportDetailErrors,
    loadingReportIds,
    loadReportDetails,
    markReportStale,
    markReportDeleted,
    isReportDeleted,
    resetReportDetails,
  } = useWorkspaceReportDetails({ selectedReportId, reports });

  const prevReferenceIdRef = useRef("");
  const selectedAtReportsRef = useRef(reports);
  if (referenceReportId !== prevReferenceIdRef.current) {
    prevReferenceIdRef.current = referenceReportId;
    selectedAtReportsRef.current = reports;
  }

  useEffect(() => {
    if (!referenceReportId || !reportsLoaded) return;
    if (isReportDeleted(referenceReportId)) {
      setReferenceReportId("");
      return;
    }
    const inList = reports.find((report) => report.report_id === referenceReportId);
    if (!inList && !hasMoreReports && reports !== selectedAtReportsRef.current) {
      setReferenceReportId("");
      return;
    }
    if (inList && (inList.status === "cancelled" || inList.symbol.toUpperCase() !== selectedSymbolId.toUpperCase())) {
      setReferenceReportId("");
      return;
    }
    const detail = reportDetails[referenceReportId];
    if (detail && (detail.status === "cancelled" || detail.symbol.toUpperCase() !== selectedSymbolId.toUpperCase())) {
      setReferenceReportId("");
    }
  }, [hasMoreReports, isReportDeleted, referenceReportId, reportDetails, reports, reportsLoaded, selectedSymbolId]);

  const [referenceLevelsError, setReferenceLevelsError] = useState<ErrorFact | null>(null);
  const [referenceLevelsRevision, setReferenceLevelsRevision] = useState(0);

  const retryReportDetail = useCallback(() => {
    if (!selectedReportId) return;
    void loadReportDetails(selectedReportId).catch((error: unknown) => {
      logger.debug("retry report detail failed", { reportId: selectedReportId, error: String(error) });
    });
  }, [loadReportDetails, selectedReportId]);
  const retryReferenceLevels = useCallback(() => setReferenceLevelsRevision((current) => current + 1), []);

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

  useEffect(() => {
    resetReportDetails();
    setPreviewDisabledIds(new Set());
    setReferenceReportId("");
    setReferenceLevelsError(null);
  }, [resetReportDetails, selectedSymbolId]);

  useEffect(() => {
    if (!referenceReportId) {
      setReferenceLevelsError(null);
      return;
    }
    if (reportDetails[referenceReportId] || isReportDeleted(referenceReportId)) {
      return;
    }
    let disposed = false;
    setReferenceLevelsError(null);
    void loadReportDetails(referenceReportId).catch((error: unknown) => {
      if (disposed || (error instanceof DOMException && error.name === "AbortError")) return;
      if (error instanceof GatewayRequestError && error.status === 404) {
        setReferenceReportId("");
        return;
      }
      setReferenceLevelsError(gatewayErrorFact(error, "引用报告"));
    });
    return () => {
      disposed = true;
    };
  }, [isReportDeleted, loadReportDetails, referenceReportId, referenceLevelsRevision, reportDetails]);

  const visibleReport = selectedReportId ? (reportDetails[selectedReportId] ?? null) : null;
  const cachedReference = referenceReportId ? reportDetails[referenceReportId] : undefined;
  const selectedReference =
    referenceReports.find((report) => report.report_id === referenceReportId) ??
    (cachedReference &&
    cachedReference.status !== "cancelled" &&
    cachedReference.symbol.toUpperCase() === selectedSymbolId.toUpperCase()
      ? cachedReference
      : undefined);

  const openReportFromChart = useCallback(
    (reportId: string) => {
      setSelectedReportId(reportId);
      openReportTab();
    },
    [openReportTab, setSelectedReportId],
  );

  const deleteReport = useCallback(
    async (reportId: string): Promise<string | null> => {
      const requestSymbol = selectedSymbolId;
      try {
        await deleteReportRequest(reportId);
        markReportDeleted(reportId);
        removeAlertsByReportIdInStore(reportId);
        if (activeSymbolRef.current === requestSymbol) {
          if (referenceReportId === reportId) {
            setReferenceReportId("");
            setReferenceLevelsError(null);
          }
          refreshReports(true);
        }
        notify.success(keyFact("报告已删除。"), {
          key: `report.delete:${reportId}`,
          scope: "workspace",
        });
        return null;
      } catch (error) {
        const fact: MessageFact =
          error instanceof GatewayRequestError && error.status === 409
            ? error.message
            : gatewayErrorFact(error, "报告删除");
        notify.error(fact, { key: `report.delete:${reportId}`, scope: "workspace" });
        return formatErrorFact(fact);
      }
    },
    [markReportDeleted, notify, referenceReportId, refreshReports, selectedSymbolId],
  );

  const handleTaskSettled = useCallback(
    (reportId: string, status?: "queued" | "running" | "completed" | "failed" | "cancelled") => {
      markReportStale(reportId);
      refreshReports(true);
      if (status === "completed") {
        setSelectedReportId(reportId);
        openReportTab();
      }
    },
    [markReportStale, openReportTab, refreshReports, setSelectedReportId],
  );

  return {
    referenceReportId,
    setReferenceReportId,
    handleTaskSettled,
    group: {
      reports,
      reportsError,
      reportsLoaded,
      retryReports: refreshReports,
      reportsTotal,
      hasMoreReports,
      isLoadingMoreReports,
      loadMoreReports,
      loadMoreReportsError,
      selectedReportId,
      selectReport: setSelectedReportId,
      visibleReport,
      reportDetailError: selectedReportId ? (reportDetailErrors[selectedReportId] ?? null) : null,
      isLoadingReportDetail: Boolean(selectedReportId && loadingReportIds.has(selectedReportId)),
      retryReportDetail,
      referenceReports,
      referenceReportId,
      selectedReference,
      openReportFromChart,
      isReportPreviewEnabled,
      toggleReportPreview,
      chartPreviewSuggestions,
      chartPlanBoxSuggestions,
      planBoxSuppression,
      isLoadingChartLevels: Boolean(selectedReportId && loadingReportIds.has(selectedReportId)),
      referenceLevelsError,
      retryReferenceLevels,
      deleteReport,
    },
  };
}
