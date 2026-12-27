import { useCallback } from "react";

import type { OutputLanguage } from "@/generated/gateway-contracts";
import type { ResearchSidebarSyncPayload } from "./research-controller-types";
import { useResearchDataState } from "./use-research-data-state";
import { useResearchDocumentActions } from "./use-research-document-actions";
import { useResearchSelectionSync } from "./use-research-selection-sync";
import { useResearchSyncRun } from "./use-research-sync-run";

export function useResearchController({
  language,
  selectedResearchId = null,
  marketDataVersion = 0,
  onSidebarSync,
}: {
  language: OutputLanguage;
  selectedResearchId?: string | null;
  marketDataVersion?: number;
  onSidebarSync?: (payload: ResearchSidebarSyncPayload) => void;
}) {
  const data = useResearchDataState({ onSidebarSync });
  const {
    activeDoc,
    setActiveDoc,
    refreshCockpit,
    refreshDocuments,
    openDocument,
    reportFeedback,
    setNotice,
    syncJobActiveRef,
    focusSymbol,
    analogPreset,
    lookbackDays,
  } = data;

  useResearchSelectionSync({
    selectedResearchId,
    marketDataVersion,
    activeDoc,
    openDocument,
    setActiveDoc,
    syncJobActiveRef,
    refreshCockpit,
  });

  const syncRun = useResearchSyncRun({
    benchmarkSymbol: data.benchmarkSymbol,
    focusSymbol,
    analogPreset,
    lookbackDays,
    webEnabled: data.webEnabled,
    language,
    refreshCockpit,
    refreshDocuments,
    openDocument,
    reportFeedback,
    setNotice,
    syncJobActiveRef,
  });

  const documentActions = useResearchDocumentActions({
    activeDoc,
    setActiveDoc,
    focusSymbol,
    analogPreset,
    lookbackDays,
    refreshDocuments,
    refreshCockpit,
    reportFeedback,
    setDeletingId: data.setDeletingId,
    setUpdatingAnchor: data.setUpdatingAnchor,
    setImportingExternal: data.setImportingExternal,
    setSnapshotDir: data.setSnapshotDir,
  });

  const dismissNotice = useCallback(() => setNotice(null), [setNotice]);

  return {
    focusSymbol: data.focusSymbol,
    setFocusSymbol: data.setFocusSymbol,
    benchmarkSymbol: data.benchmarkSymbol,
    lookbackDays: data.lookbackDays,
    setLookbackDays: data.setLookbackDays,
    cockpit: data.cockpit,
    cockpitLoading: data.cockpitLoading,
    documents: data.documents,
    activeDoc: data.activeDoc,
    activeDocLoading: data.activeDocLoading,
    setActiveDoc: data.setActiveDoc,
    analogPreset: data.analogPreset,
    setAnalogPreset: data.setAnalogPreset,
    webEnabled: data.webEnabled,
    setWebEnabled: data.setWebEnabled,
    deletingId: data.deletingId,
    updatingAnchor: data.updatingAnchor,
    importingExternal: data.importingExternal,
    snapshotDir: data.snapshotDir,
    notice: data.notice,
    dismissNotice,
    refreshCockpit: data.refreshCockpit,
    openDocument: data.openDocument,
    ...syncRun,
    ...documentActions,
  };
}
