import { useCallback, useEffect, useRef, useState } from "react";

import {
  formatErrorFact,
  gatewayErrorFact,
  GatewayRequestError,
  keyFact,
  type MessageFact,
} from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import { removeAlertsByReportIdInStore } from "@/ui/lib/alerts-client";
import { useNotify } from "@/ui/notifications/notification-contract";
import { deleteReport as deleteReportRequest } from "@/ui/domains/report/report-client";
import { useReportPreviewProjection } from "./use-report-preview-projection";
import { useReportReferenceSelection } from "./use-report-reference-selection";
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
  const activeSymbolRef = useRef(selectedSymbolId);
  activeSymbolRef.current = selectedSymbolId;
  const [referenceReportId, setReferenceReportId] = useState("");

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

  const { referenceLevelsError, retryReferenceLevels, selectedReference, resetReference } = useReportReferenceSelection(
    {
      referenceReportId,
      setReferenceReportId,
      selectedSymbolId,
      reports,
      reportsLoaded,
      hasMoreReports,
      referenceReports,
      reportDetails,
      isReportDeleted,
      loadReportDetails,
    },
  );

  const retryReportDetail = useCallback(() => {
    if (!selectedReportId) return;
    void loadReportDetails(selectedReportId).catch((error: unknown) => {
      logger.debug("retry report detail failed", { reportId: selectedReportId, error: String(error) });
    });
  }, [loadReportDetails, selectedReportId]);

  const {
    isReportPreviewEnabled,
    toggleReportPreview,
    chartPreviewSuggestions,
    chartPlanBoxSuggestions,
    planBoxSuppression,
    resetPreview,
  } = useReportPreviewProjection({
    selectedSymbolId,
    selectedReportId,
    reports,
    reportDetails,
  });

  useEffect(() => {
    resetReportDetails();
    resetPreview();
    resetReference();
  }, [resetPreview, resetReference, resetReportDetails, selectedSymbolId]);

  const visibleReport = selectedReportId ? (reportDetails[selectedReportId] ?? null) : null;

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
            resetReference();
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
    [markReportDeleted, notify, referenceReportId, refreshReports, resetReference, selectedSymbolId],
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
