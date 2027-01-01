import { useMemo, useState } from "react";

import type { MarketDownloadScope } from "@/ui/lib/market-data-entry";
import { useMarketDataRuntime } from "@/ui/domains/settings/use-market-data-runtime";

import type { SidebarMarketDataStatus } from "./app-sidebar-parts";
import { summarizeMarketDataReadiness, useMarketDataOnboardingDismissed } from "./market-data-readiness";

export function useGlobalMarketDataState({
  gatewayConnected,
  marketLiveReady,
  watchlistSymbols,
}: {
  gatewayConnected: boolean | null;
  marketLiveReady: boolean;
  watchlistSymbols: readonly string[];
}) {
  const onboardingDismissed = useMarketDataOnboardingDismissed();
  const [modalOpen, setModalOpen] = useState(false);
  const [modalFocusSymbol, setModalFocusSymbol] = useState<string | null>(null);
  const [modalInitialScope, setModalInitialScope] = useState<MarketDownloadScope>("all");
  const [startingQuickWarmup, setStartingQuickWarmup] = useState(false);

  const watchlistSignature = useMemo(() => [...watchlistSymbols].sort().join(","), [watchlistSymbols]);
  const runtime = useMarketDataRuntime({
    enabled: gatewayConnected === true && watchlistSignature !== "",
    watchlistSignature,
    emitNotifications: true,
  });

  const readiness = useMemo(
    () => summarizeMarketDataReadiness(runtime.coverage, runtime.activeJob),
    [runtime.activeJob, runtime.coverage],
  );

  const showOnboardingStrip =
    gatewayConnected === true &&
    marketLiveReady &&
    readiness.isColdWatchlist &&
    !onboardingDismissed &&
    !readiness.jobRunning;

  const coverageChecked = runtime.coverage !== null;
  const sidebarStatus = useMemo<SidebarMarketDataStatus>(
    () => ({
      coverageChecked,
      isColdWatchlist: readiness.isColdWatchlist,
      hasUnwarmedSymbols: readiness.hasUnwarmedSymbols,
      coldCount: readiness.coldSymbols.length,
      jobRunning: readiness.jobRunning,
      doneSegments: readiness.doneSegments,
      totalSegments: readiness.totalSegments,
      runningSegment: readiness.runningSegment,
    }),
    [coverageChecked, readiness],
  );

  return {
    runtime,
    coverage: runtime.coverage,
    activeJob: runtime.activeJob,
    readiness,
    sidebarStatus,
    showOnboardingStrip,
    startingQuickWarmup,
    setStartingQuickWarmup,
    marketDataVersion: runtime.marketDataVersion,
    modalOpen,
    setModalOpen,
    modalFocusSymbol,
    setModalFocusSymbol,
    modalInitialScope,
    setModalInitialScope,
  };
}
