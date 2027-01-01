import { useMemo } from "react";

import type { MarketDownloadScope, OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import type { MarketDataCoverageResponse, MarketDownloadJobResponse } from "@/ui/domains/settings/market-data-client";
import type { MarketDataRuntime } from "@/ui/domains/settings/market-data-runtime-contract";

import type { SidebarMarketDataStatus } from "./app-sidebar-parts";
import type { MarketDataReadinessSummary } from "./market-data-readiness";
import { useGlobalMarketDataActions } from "./use-global-market-data-actions";
import { useGlobalMarketDataState } from "./use-global-market-data-state";

interface UseGlobalMarketDataOptions {
  gatewayConnected: boolean | null;
  marketLiveReady: boolean;
  watchlistSymbols: readonly string[];
  selectedSymbolId: string;
}

interface GlobalMarketDataState {
  runtime: MarketDataRuntime;
  coverage: MarketDataCoverageResponse[] | null;
  activeJob: MarketDownloadJobResponse | null;
  readiness: MarketDataReadinessSummary;
  sidebarStatus: SidebarMarketDataStatus;
  showOnboardingStrip: boolean;
  startingQuickWarmup: boolean;
  marketDataVersion: number;
  modalOpen: boolean;
  modalFocusSymbol: string | null;
  modalInitialScope: MarketDownloadScope;
  setModalOpen: (open: boolean) => void;
  openModal: (options?: OpenMarketDataOptions) => void;
  startQuickWarmup: (targetSymbols?: readonly string[]) => Promise<void>;
  dismissOnboarding: () => void;
}

/**
 * 全站单一本地行情库控制器：持有唯一的 `MarketDataRuntime` 并将同一实例透传给弹窗与研究页。
 */
export function useGlobalMarketData({
  gatewayConnected,
  marketLiveReady,
  watchlistSymbols,
  selectedSymbolId,
}: UseGlobalMarketDataOptions): GlobalMarketDataState {
  const state = useGlobalMarketDataState({ gatewayConnected, marketLiveReady, watchlistSymbols });

  const { openModal, startQuickWarmup, dismissOnboarding } = useGlobalMarketDataActions({
    runtime: state.runtime,
    setModalOpen: state.setModalOpen,
    setModalFocusSymbol: state.setModalFocusSymbol,
    setModalInitialScope: state.setModalInitialScope,
    startingQuickWarmup: state.startingQuickWarmup,
    setStartingQuickWarmup: state.setStartingQuickWarmup,
    watchlistSymbols,
    selectedSymbolId,
    readiness: state.readiness,
  });

  return useMemo(
    () => ({
      runtime: state.runtime,
      coverage: state.coverage,
      activeJob: state.activeJob,
      readiness: state.readiness,
      sidebarStatus: state.sidebarStatus,
      showOnboardingStrip: state.showOnboardingStrip,
      startingQuickWarmup: state.startingQuickWarmup,
      marketDataVersion: state.marketDataVersion,
      modalOpen: state.modalOpen,
      modalFocusSymbol: state.modalFocusSymbol,
      modalInitialScope: state.modalInitialScope,
      setModalOpen: state.setModalOpen,
      openModal,
      startQuickWarmup,
      dismissOnboarding,
    }),
    [dismissOnboarding, openModal, startQuickWarmup, state],
  );
}
