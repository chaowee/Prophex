import { useMemo } from "react";

import type { MarketDownloadScope, OpenMarketDataOptions } from "@/ui/lib/market-data-entry";
import type { MarketDataCoverageResponse, MarketDownloadJobResponse } from "@/ui/domains/settings/market-data-client";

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
  handleModalJobChange: (job: MarketDownloadJobResponse | null) => void;
  handleModalCoverageChange: (coverage: MarketDataCoverageResponse[] | null) => void;
}

/**
 * 全站单一本地行情库控制器：管理全局 MarketDataModal、后台下载轮询、冷启动未预热检测与一键快速预热。
 * 位于 AppShellView 内部，确保可直接向 NotificationProvider 播报完成与失败通知。
 */
export function useGlobalMarketData({
  gatewayConnected,
  marketLiveReady,
  watchlistSymbols,
  selectedSymbolId,
}: UseGlobalMarketDataOptions): GlobalMarketDataState {
  const {
    coverage,
    activeJob,
    readiness,
    sidebarStatus,
    showOnboardingStrip,
    startingQuickWarmup,
    marketDataVersion,
    modalOpen,
    modalFocusSymbol,
    modalInitialScope,
    setModalOpen,
    setCoverage,
    setActiveJob,
    setModalFocusSymbol,
    setModalInitialScope,
    setStartingQuickWarmup,
  } = useGlobalMarketDataState({ gatewayConnected, marketLiveReady, watchlistSymbols });

  const { openModal, startQuickWarmup, dismissOnboarding, handleModalJobChange, handleModalCoverageChange } =
    useGlobalMarketDataActions({
      coverage,
      setCoverage,
      setActiveJob,
      setModalOpen,
      setModalFocusSymbol,
      setModalInitialScope,
      startingQuickWarmup,
      setStartingQuickWarmup,
      watchlistSymbols,
      selectedSymbolId,
      readiness,
    });

  return useMemo(
    () => ({
      coverage,
      activeJob,
      readiness,
      sidebarStatus,
      showOnboardingStrip,
      startingQuickWarmup,
      marketDataVersion,
      modalOpen,
      modalFocusSymbol,
      modalInitialScope,
      setModalOpen,
      openModal,
      startQuickWarmup,
      dismissOnboarding,
      handleModalJobChange,
      handleModalCoverageChange,
    }),
    [
      activeJob,
      coverage,
      dismissOnboarding,
      handleModalCoverageChange,
      handleModalJobChange,
      marketDataVersion,
      modalFocusSymbol,
      modalInitialScope,
      modalOpen,
      openModal,
      readiness,
      setModalOpen,
      sidebarStatus,
      showOnboardingStrip,
      startQuickWarmup,
      startingQuickWarmup,
    ],
  );
}
