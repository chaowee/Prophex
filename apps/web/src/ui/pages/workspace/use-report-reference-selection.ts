import { useCallback, useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";

import { gatewayErrorFact, GatewayRequestError, type ErrorFact } from "@/ui/lib/gateway-client";
import type { ReportRecordResponse } from "@/ui/domains/report/report-client";

export function useReportReferenceSelection({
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
}: {
  referenceReportId: string;
  setReferenceReportId: Dispatch<SetStateAction<string>>;
  selectedSymbolId: string;
  reports: ReportRecordResponse[];
  reportsLoaded: boolean;
  hasMoreReports: boolean;
  referenceReports: ReportRecordResponse[];
  reportDetails: Record<string, ReportRecordResponse>;
  isReportDeleted: (reportId: string) => boolean;
  loadReportDetails: (reportId: string) => Promise<ReportRecordResponse>;
}) {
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
  }, [
    hasMoreReports,
    isReportDeleted,
    referenceReportId,
    reportDetails,
    reports,
    reportsLoaded,
    selectedSymbolId,
    setReferenceReportId,
  ]);

  const [referenceLevelsError, setReferenceLevelsError] = useState<ErrorFact | null>(null);
  const [referenceLevelsRevision, setReferenceLevelsRevision] = useState(0);
  const retryReferenceLevels = useCallback(() => setReferenceLevelsRevision((current) => current + 1), []);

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
  }, [
    isReportDeleted,
    loadReportDetails,
    referenceReportId,
    referenceLevelsRevision,
    reportDetails,
    setReferenceReportId,
  ]);

  const cachedReference = referenceReportId ? reportDetails[referenceReportId] : undefined;
  const selectedReference =
    referenceReports.find((report) => report.report_id === referenceReportId) ??
    (cachedReference &&
    cachedReference.status !== "cancelled" &&
    cachedReference.symbol.toUpperCase() === selectedSymbolId.toUpperCase()
      ? cachedReference
      : undefined);

  const resetReference = useCallback(() => {
    setReferenceReportId("");
    setReferenceLevelsError(null);
  }, [setReferenceReportId]);

  return {
    referenceLevelsError,
    retryReferenceLevels,
    selectedReference,
    resetReference,
  };
}
