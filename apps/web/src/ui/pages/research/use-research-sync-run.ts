import { useCallback, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import type {
  AnalogPresetId,
  OutputLanguage,
  ResearchLensId,
  ResearchSyncJobKind,
} from "@/generated/gateway-contracts";
import { formatErrorFact, gatewayErrorFact } from "@/ui/lib/gateway-client";
import { useT, zhKey } from "@/ui/lib/i18n/ui-language";
import type { ResearchSyncJob } from "@/generated/gateway-response-contracts";
import { describeResearchSyncOutcome } from "./research-cockpit-model";
import type { ResearchNotice } from "./research-controller-types";
import { useResearchRunPolling } from "./use-research-run-polling";
import { useResearchSyncJob } from "./use-research-sync-job";

export function useResearchSyncRun({
  benchmarkSymbol,
  focusSymbol,
  analogPreset,
  lookbackDays,
  webEnabled,
  language,
  refreshCockpit,
  refreshDocuments,
  openDocument,
  reportFeedback,
  setNotice,
  syncJobActiveRef,
}: {
  benchmarkSymbol: string;
  focusSymbol: string | null;
  analogPreset: AnalogPresetId;
  lookbackDays: 90 | 180 | 365;
  webEnabled: boolean;
  language: OutputLanguage;
  refreshCockpit: (opts?: { preset?: AnalogPresetId; days?: 90 | 180 | 365 }) => Promise<void>;
  refreshDocuments: () => Promise<void>;
  openDocument: (researchId: string) => Promise<void>;
  reportFeedback: (tone: ResearchNotice["tone"], text: string, key?: string) => void;
  setNotice: Dispatch<SetStateAction<ResearchNotice | null>>;
  syncJobActiveRef: MutableRefObject<boolean>;
}) {
  const t = useT();

  const handleSyncTerminal = useCallback(
    async (finished: ResearchSyncJob) => {
      await refreshCockpit();
      const feedback = describeResearchSyncOutcome(finished, t);
      if (feedback) reportFeedback(feedback.tone, feedback.text, feedback.key);
    },
    [refreshCockpit, reportFeedback, t],
  );

  const syncSubjectForKind = (kind: ResearchSyncJobKind): string =>
    kind === "macro" ? zhKey("同步宏观数据") : kind === "breadth" ? zhKey("扫描全市场广度") : zhKey("补齐日线历史");

  const sync = useResearchSyncJob({
    onTerminal: handleSyncTerminal,
    onAdopted: () => {
      reportFeedback("info", t("已有同步任务正在运行，已接管当前进度。"), "research-sync");
    },
    onLost: () => {
      reportFeedback("warning", t("同步任务已中断（网关可能已重启），请重新发起。"), "research-sync");
      void refreshCockpit();
    },
    onStartError: (err, kind) => {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, syncSubjectForKind(kind))), "research-sync");
    },
    onCancelError: (err) => {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "取消同步任务")), "research-sync");
    },
  });
  syncJobActiveRef.current = sync.isActive;

  const runPolling = useResearchRunPolling({
    onCompleted: async (researchId) => {
      await refreshDocuments();
      await openDocument(researchId);
      await refreshCockpit();
    },
    onErrorMessage: (message) => {
      reportFeedback("error", message, "research-run");
    },
    onStartError: (err) => {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "启动研究")), "research-run");
    },
    onCancelError: (err) => {
      reportFeedback("error", formatErrorFact(gatewayErrorFact(err, "取消研究")), "research-run");
    },
    onLost: () => {
      reportFeedback("warning", t("研报任务已丢失（网关可能已重启），请重新发起。"), "research-run");
    },
  });

  const handleSyncMacro = useCallback(
    async (force = false) => {
      await sync.startJob({ kind: "macro", symbol: benchmarkSymbol, force });
    },
    [benchmarkSymbol, sync],
  );

  const handleScanBreadth = useCallback(async () => {
    await sync.startJob({ kind: "breadth", symbol: benchmarkSymbol, force: true });
  }, [benchmarkSymbol, sync]);

  const handleFillDailyHistory = useCallback(async () => {
    await sync.startJob({ kind: "daily_history", symbol: benchmarkSymbol, force: false });
  }, [benchmarkSymbol, sync]);

  const handleStartRun = useCallback(
    async (lens: ResearchLensId, question?: string) => {
      setNotice(null);
      await runPolling.startRun({
        lens,
        symbol: focusSymbol,
        question: question?.trim() || null,
        analog_preset: analogPreset,
        lookback_days: lookbackDays,
        web_enabled: webEnabled,
        output_language: language,
      });
    },
    [analogPreset, focusSymbol, language, lookbackDays, runPolling, setNotice, webEnabled],
  );

  const syncingMacro = sync.isActive && sync.job?.kind === "macro";
  const scanningBreadth = sync.isActive && sync.job?.kind === "breadth";
  const fillingDaily = sync.isActive && sync.job?.kind === "daily_history";

  return {
    syncJob: sync.job,
    syncJobActive: sync.isActive,
    syncCancelling: sync.cancelling,
    syncPollError: sync.pollError,
    syncingMacro,
    fillingDaily,
    scanningBreadth,
    runStatus: runPolling.runStatus,
    startingRun: runPolling.startingRun,
    cancellingRun: runPolling.cancellingRun,
    runPollError: runPolling.pollError,
    handleSyncMacro,
    handleScanBreadth,
    handleFillDailyHistory,
    handleCancelSyncJob: sync.cancelJob,
    handleStartRun,
    handleCancelRun: runPolling.cancelRun,
  };
}
