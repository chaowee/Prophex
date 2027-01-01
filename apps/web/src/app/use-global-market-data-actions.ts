import { useCallback, type Dispatch, type SetStateAction } from "react";

import { gatewayErrorFact, keyFact } from "@/ui/lib/gateway-client";
import type { MarketDownloadScope, OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import { CORE_WARMUP_TIMEFRAMES, resolveCoreWarmupTimeframes } from "@/ui/domains/settings/market-data-client";
import type { MarketDataRuntime } from "@/ui/domains/settings/market-data-runtime-contract";

import { writeMarketDataOnboardingDismissed, type MarketDataReadinessSummary } from "./market-data-readiness";

export function useGlobalMarketDataActions({
  runtime,
  setModalOpen,
  setModalFocusSymbol,
  setModalInitialScope,
  startingQuickWarmup,
  setStartingQuickWarmup,
  watchlistSymbols,
  selectedSymbolId,
  readiness,
}: {
  runtime: MarketDataRuntime;
  setModalOpen: Dispatch<SetStateAction<boolean>>;
  setModalFocusSymbol: Dispatch<SetStateAction<string | null>>;
  setModalInitialScope: Dispatch<SetStateAction<MarketDownloadScope>>;
  startingQuickWarmup: boolean;
  setStartingQuickWarmup: Dispatch<SetStateAction<boolean>>;
  watchlistSymbols: readonly string[];
  selectedSymbolId: string;
  readiness: MarketDataReadinessSummary;
}) {
  const notify = useOptionalNotify();

  const openModal = useCallback(
    (options?: OpenMarketDataOptions) => {
      setModalFocusSymbol(options?.focusSymbol !== undefined ? options.focusSymbol : selectedSymbolId || null);
      setModalInitialScope(options?.scope ?? "all");
      setModalOpen(true);
    },
    [selectedSymbolId, setModalFocusSymbol, setModalInitialScope, setModalOpen],
  );

  const startQuickWarmup = useCallback(
    async (targetSymbols?: readonly string[]) => {
      if (startingQuickWarmup) return;
      if (readiness.jobRunning) {
        openModal();
        return;
      }
      const { coverage } = runtime;
      const symbols =
        targetSymbols && targetSymbols.length > 0
          ? [...targetSymbols]
          : coverage && coverage.length > 0
            ? coverage.map((item) => item.symbol)
            : [...watchlistSymbols];
      if (symbols.length === 0) return;

      const availableTimeframes: string[] = [];
      for (const item of coverage ?? []) {
        if (!symbols.includes(item.symbol)) continue;
        for (const entry of item.timeframes) {
          if (!availableTimeframes.includes(entry.timeframe)) availableTimeframes.push(entry.timeframe);
        }
      }
      const timeframes =
        availableTimeframes.length > 0 ? resolveCoreWarmupTimeframes(availableTimeframes) : [...CORE_WARMUP_TIMEFRAMES];

      setStartingQuickWarmup(true);
      try {
        const outcome = await runtime.startDownload({ symbols, timeframes, depth: { preset: "1y" } });
        if (outcome.kind === "started") {
          notify?.success(keyFact("已开始后台预热 1 年常用周期，可在左下角随时查看进度。"), {
            key: "market-data-download",
          });
        } else if (outcome.kind === "adopted") {
          notify?.success(keyFact("已接管后台运行中的行情下载任务。"), { key: "market-data-download" });
        } else {
          notify?.error(gatewayErrorFact(outcome.error, "行情数据下载"), { key: "market-data-download" });
        }
      } finally {
        setStartingQuickWarmup(false);
      }
    },
    [notify, openModal, readiness.jobRunning, runtime, setStartingQuickWarmup, startingQuickWarmup, watchlistSymbols],
  );

  const dismissOnboarding = useCallback(() => {
    writeMarketDataOnboardingDismissed(true);
  }, []);

  return { openModal, startQuickWarmup, dismissOnboarding };
}
