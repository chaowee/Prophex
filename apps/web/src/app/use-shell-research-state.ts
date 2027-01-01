import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { ResearchDocumentSummaryItem, StrategicAnchorCard } from "@/generated/gateway-response-contracts";
import type { ResearchSidebarSyncPayload } from "@/ui/pages/research/research-controller-types";
import type { AppMode } from "./app-mode";
import { useGlobalResearchRuntime } from "./use-global-research-runtime";

/**
 * 外壳层战略研究状态收口：管理研究页常驻保活、侧栏文档同步以及外壳级双通道运行时。
 * 保持与工作台层同等的切换保活语义，避免 `app-shell-view.tsx` 承载过多局部状态。
 */
export function useShellResearchState({ mode, gatewayConnected }: { mode: AppMode; gatewayConnected: boolean | null }) {
  const runtime = useGlobalResearchRuntime({ gatewayConnected });
  const [researchMounted, setResearchMounted] = useState(mode === "research");
  useEffect(() => {
    if (mode === "research") setResearchMounted(true);
  }, [mode]);

  const [documents, setDocuments] = useState<ResearchDocumentSummaryItem[]>([]);
  const [selectedResearchId, setSelectedResearchId] = useState<string | null>(null);
  const [activeAnchor, setActiveAnchor] = useState<StrategicAnchorCard | null>(null);
  const deleteRef = useRef<((researchId: string) => void) | undefined>(undefined);

  const handleSidebarSync = useCallback((payload: ResearchSidebarSyncPayload) => {
    setDocuments(payload.documents);
    setSelectedResearchId(payload.activeDocId);
    setActiveAnchor(payload.activeAnchor);
    deleteRef.current = payload.onDeleteDocument;
  }, []);

  const handleDeleteDocument = useCallback((researchId: string) => {
    deleteRef.current?.(researchId);
  }, []);

  const handleNewResearch = useCallback(() => setSelectedResearchId(null), []);

  const sidebar = useMemo(
    () => ({
      documents,
      activeDocId: selectedResearchId,
      activeAnchor,
      onNewResearch: handleNewResearch,
      onSelectDocument: setSelectedResearchId,
      onDeleteDocument: handleDeleteDocument,
    }),
    [activeAnchor, documents, handleDeleteDocument, handleNewResearch, selectedResearchId],
  );

  return {
    runtime,
    researchMounted,
    selectedResearchId,
    sidebar,
    handleSidebarSync,
  };
}
