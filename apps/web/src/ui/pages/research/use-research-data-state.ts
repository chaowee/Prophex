import { useCallback, useEffect, useRef, useState } from "react";

import type { AnalogPresetId } from "@/generated/gateway-contracts";
import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import {
  listResearchDocuments,
  loadResearchCockpit,
  loadResearchDocument,
} from "@/ui/domains/research/research-client";
import type {
  ResearchCockpitResponse,
  ResearchDocument,
  ResearchDocumentSummaryItem,
} from "@/generated/gateway-response-contracts";
import type { ResearchNotice, ResearchSidebarSyncPayload } from "./research-controller-types";

function isAbortError(error: unknown): boolean {
  return typeof error === "object" && error !== null && (error as { name?: unknown }).name === "AbortError";
}

export function useResearchDataState({
  onSidebarSync,
}: {
  onSidebarSync?: (payload: ResearchSidebarSyncPayload) => void;
}) {
  const notify = useOptionalNotify();
  const [focusSymbol, setFocusSymbol] = useState<string | null>(null);
  const benchmarkSymbol = focusSymbol ?? "BTCUSDT";
  const [lookbackDays, setLookbackDays] = useState<90 | 180 | 365>(180);
  const [cockpit, setCockpit] = useState<ResearchCockpitResponse | null>(null);
  const [cockpitLoading, setCockpitLoading] = useState(false);
  const [documents, setDocuments] = useState<ResearchDocumentSummaryItem[]>([]);
  const [activeDoc, setActiveDoc] = useState<ResearchDocument | null>(null);
  const [activeDocLoading, setActiveDocLoading] = useState(false);
  const [analogPreset, setAnalogPreset] = useState<AnalogPresetId>("extreme_oversold_volume");
  const [webEnabled, setWebEnabled] = useState(true);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [updatingAnchor, setUpdatingAnchor] = useState(false);
  const [importingExternal, setImportingExternal] = useState(false);
  const [snapshotDir, setSnapshotDir] = useState<string | null>(null);

  const [documentsLoaded, setDocumentsLoaded] = useState(false);

  const refreshSeqRef = useRef(0);
  const refreshAbortRef = useRef<AbortController | null>(null);
  const openDocSeqRef = useRef(0);
  const syncJobActiveRef = useRef(false);

  const reportFeedback = useCallback(
    (tone: ResearchNotice["tone"], message: string | ErrorFact, key = "research-action") => {
      if (!notify) return;
      if (tone === "error" || tone === "warning") {
        notify.error(message, { key, scope: "research" });
      } else {
        notify.success(message, { key, scope: "research" });
      }
    },
    [notify],
  );

  const refreshCockpit = useCallback(
    async (opts: { preset?: AnalogPresetId; days?: 90 | 180 | 365 } = {}) => {
      const targetPreset = opts.preset ?? analogPreset;
      const targetDays = opts.days ?? lookbackDays;
      const seq = ++refreshSeqRef.current;
      refreshAbortRef.current?.abort();
      const controller = new AbortController();
      refreshAbortRef.current = controller;
      setCockpitLoading(true);
      try {
        const data = await loadResearchCockpit(
          {
            symbol: benchmarkSymbol,
            analog_preset: targetPreset,
            lookback_days: targetDays,
          },
          { signal: controller.signal },
        );
        if (seq !== refreshSeqRef.current || controller.signal.aborted) return;
        setCockpit(data);
      } catch (err) {
        if (seq !== refreshSeqRef.current || controller.signal.aborted || isAbortError(err)) return;
        reportFeedback("error", gatewayErrorFact(err, "研究态势舱"), "research-cockpit");
      } finally {
        if (seq === refreshSeqRef.current) {
          setCockpitLoading(false);
        }
      }
    },
    [analogPreset, benchmarkSymbol, lookbackDays, reportFeedback],
  );

  const refreshDocuments = useCallback(async () => {
    try {
      const items = await listResearchDocuments();
      setDocuments(items);
    } catch (err) {
      reportFeedback("error", gatewayErrorFact(err, "研究列表"), "research-docs");
    } finally {
      setDocumentsLoaded(true);
    }
  }, [reportFeedback]);

  useEffect(() => {
    void refreshCockpit();
  }, [refreshCockpit]);

  useEffect(() => {
    void refreshDocuments();
  }, [refreshDocuments]);

  useEffect(
    () => () => {
      refreshAbortRef.current?.abort();
      refreshAbortRef.current = null;
    },
    [],
  );

  const openDocument = useCallback(
    async (researchId: string) => {
      const seq = ++openDocSeqRef.current;
      setActiveDocLoading(true);
      try {
        const doc = await loadResearchDocument(researchId);
        if (seq !== openDocSeqRef.current) return;
        setActiveDoc(doc);
      } catch (err) {
        if (seq !== openDocSeqRef.current) return;
        reportFeedback("error", gatewayErrorFact(err, "研究备忘录"), "research-open");
      } finally {
        if (seq === openDocSeqRef.current) {
          setActiveDocLoading(false);
        }
      }
    },
    [reportFeedback],
  );

  useEffect(() => {
    // 列表首轮拉取尚未完成或详情正在加载时不向上同步，避免切入研究页瞬间刷空侧栏或回写旧选中项。
    if (!documentsLoaded || activeDocLoading) return;
    onSidebarSync?.({
      documents,
      activeDocId: activeDoc?.research_id ?? null,
      activeAnchor: cockpit?.active_anchor ?? null,
    });
  }, [activeDoc?.research_id, activeDocLoading, cockpit?.active_anchor, documents, documentsLoaded, onSidebarSync]);

  return {
    focusSymbol,
    setFocusSymbol,
    benchmarkSymbol,
    lookbackDays,
    setLookbackDays,
    cockpit,
    cockpitLoading,
    documents,
    activeDoc,
    activeDocLoading,
    setActiveDoc,
    analogPreset,
    setAnalogPreset,
    webEnabled,
    setWebEnabled,
    deletingId,
    setDeletingId,
    updatingAnchor,
    setUpdatingAnchor,
    importingExternal,
    setImportingExternal,
    snapshotDir,
    setSnapshotDir,
    refreshCockpit,
    refreshDocuments,
    openDocument,
    reportFeedback,
    syncJobActiveRef,
  };
}
