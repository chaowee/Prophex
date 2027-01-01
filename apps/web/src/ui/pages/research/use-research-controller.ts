import type { OutputLanguage } from "@/generated/gateway-contracts";
import type { GlobalResearchRuntime } from "@/ui/domains/research/research-runtime-contract";
import type { ResearchSidebarSyncPayload } from "./research-controller-types";
import { useResearchDataState } from "./use-research-data-state";
import { useResearchDocumentActions } from "./use-research-document-actions";
import { useResearchSelectionSync } from "./use-research-selection-sync";
import { useResearchSyncRun } from "./use-research-sync-run";

export function useResearchController({
  language,
  selectedResearchId = null,
  marketDataVersion = 0,
  researchRuntime,
  onSidebarSync,
}: {
  language: OutputLanguage;
  selectedResearchId?: string | null;
  marketDataVersion?: number;
  researchRuntime: GlobalResearchRuntime;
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
    researchRuntime,
    refreshCockpit,
    refreshDocuments,
    openDocument,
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
    refreshCockpit: data.refreshCockpit,
    openDocument: data.openDocument,
    ...syncRun,
    ...documentActions,
  };
}
