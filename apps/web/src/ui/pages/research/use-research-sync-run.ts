import { useCallback, useEffect, useRef, type MutableRefObject } from "react";

import type { AnalogPresetId, OutputLanguage, ResearchLensId } from "@/generated/gateway-contracts";
import type { GlobalResearchRuntime } from "@/ui/domains/research/research-runtime-contract";

export function useResearchSyncRun({
  benchmarkSymbol,
  focusSymbol,
  analogPreset,
  lookbackDays,
  webEnabled,
  language,
  researchRuntime,
  refreshCockpit,
  refreshDocuments,
  openDocument,
  syncJobActiveRef,
}: {
  benchmarkSymbol: string;
  focusSymbol: string | null;
  analogPreset: AnalogPresetId;
  lookbackDays: 90 | 180 | 365;
  webEnabled: boolean;
  language: OutputLanguage;
  researchRuntime: GlobalResearchRuntime;
  refreshCockpit: (opts?: { preset?: AnalogPresetId; days?: 90 | 180 | 365 }) => Promise<void>;
  refreshDocuments: () => Promise<void>;
  openDocument: (researchId: string) => Promise<void>;
  syncJobActiveRef: MutableRefObject<boolean>;
}) {
  const prevCockpitVerRef = useRef(researchRuntime.cockpitVersion);
  useEffect(() => {
    if (researchRuntime.cockpitVersion === prevCockpitVerRef.current) return;
    prevCockpitVerRef.current = researchRuntime.cockpitVersion;
    void refreshCockpit();
  }, [refreshCockpit, researchRuntime.cockpitVersion]);

  const prevDocsVerRef = useRef(researchRuntime.documentsVersion);
  useEffect(() => {
    if (researchRuntime.documentsVersion === prevDocsVerRef.current) return;
    prevDocsVerRef.current = researchRuntime.documentsVersion;
    void refreshDocuments();
  }, [refreshDocuments, researchRuntime.documentsVersion]);

  const { completedResearchId, consumeCompletedResearchId } = researchRuntime;
  useEffect(() => {
    if (!completedResearchId) return;
    consumeCompletedResearchId(completedResearchId);
    void openDocument(completedResearchId);
  }, [completedResearchId, consumeCompletedResearchId, openDocument]);

  syncJobActiveRef.current = researchRuntime.syncActive;

  const { startSyncJob, cancelSyncJob, startRun, cancelRun } = researchRuntime;

  const handleSyncMacro = useCallback(
    async (force = false) => {
      await startSyncJob({ kind: "macro", symbol: benchmarkSymbol, force });
    },
    [benchmarkSymbol, startSyncJob],
  );

  const handleScanBreadth = useCallback(async () => {
    await startSyncJob({ kind: "breadth", symbol: benchmarkSymbol, force: true });
  }, [benchmarkSymbol, startSyncJob]);

  const handleFillDailyHistory = useCallback(async () => {
    await startSyncJob({ kind: "daily_history", symbol: benchmarkSymbol, force: false });
  }, [benchmarkSymbol, startSyncJob]);

  const handleStartRun = useCallback(
    async (lens: ResearchLensId, question?: string) => {
      await startRun({
        lens,
        symbol: focusSymbol,
        question: question?.trim() || null,
        analog_preset: analogPreset,
        lookback_days: lookbackDays,
        web_enabled: webEnabled,
        output_language: language,
      });
    },
    [analogPreset, focusSymbol, language, lookbackDays, startRun, webEnabled],
  );

  const { syncJob, syncActive, syncStartingKind } = researchRuntime;
  const syncingMacro = syncStartingKind === "macro" || (syncActive && syncJob?.kind === "macro");
  const scanningBreadth = syncStartingKind === "breadth" || (syncActive && syncJob?.kind === "breadth");
  const fillingDaily = syncStartingKind === "daily_history" || (syncActive && syncJob?.kind === "daily_history");

  return {
    syncJob,
    syncJobActive: syncActive,
    syncCancelling: researchRuntime.syncCancelling,
    syncPollError: researchRuntime.syncPollError,
    syncingMacro,
    fillingDaily,
    scanningBreadth,
    runStatus: researchRuntime.runStatus,
    startingRun: researchRuntime.startingRun,
    cancellingRun: researchRuntime.cancellingRun,
    runPollError: researchRuntime.runPollError,
    handleSyncMacro,
    handleScanBreadth,
    handleFillDailyHistory,
    handleCancelSyncJob: cancelSyncJob,
    handleStartRun,
    handleCancelRun: cancelRun,
  };
}
