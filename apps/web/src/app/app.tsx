import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { logger } from "@/ui/lib/logger";
import { requestOpenChartAlertsPopover } from "@/ui/lib/alerts-client";
import {
  isDesktopHost,
  isDesktopPdfExporting,
  subscribeDesktopBootState,
  subscribeDesktopFocusAlert,
} from "@/ui/lib/desktop-bridge";
import { keyFact } from "@/ui/lib/gateway-client";
import { UiLanguageProvider } from "@/ui/lib/i18n/ui-language";
import { getInitialUiLanguage } from "@/ui/lib/runtime-config";
import { useNotify } from "@/ui/notifications/notification-contract";
import { NotificationProvider } from "@/ui/notifications/notification-context";
import { NotificationViewport } from "@/ui/notifications/NotificationViewport";
import { loadSettings } from "@/ui/domains/settings/settings-client";
import { useTacticalTaskRuntime } from "@/ui/domains/workspace/use-tactical-task-runtime";
import { useSelectedSymbolSeed } from "@/ui/pages/workspace/use-symbol-readiness";
import { writeWorkspaceView } from "@/ui/pages/workspace/workspace-view";
import type { WorkspaceTaskStatus } from "@/ui/streams/task-status-context";
import { MarketStreamProvider } from "@/ui/streams/market-stream-provider";
import { TaskStatusContext } from "@/ui/streams/task-status-context";

import type { SettingsSectionId } from "@/ui/lib/settings-sections";
import type { AppMode } from "./app-mode";
import { AlertNotificationBridge } from "./alert-notification-bridge";
import { AlertStreamBridge } from "./alert-stream-bridge";
import { AppShellView } from "./app-shell-view";
import { DesktopHandoffVeil } from "./desktop-handoff-veil";
import { LiveQuoteStoreContext } from "./live-quote-store";
import { shouldCloseReportOnSymbolRemoval } from "./app-utils";
import { SettingsLeaveDialog } from "./settings-leave-dialog";
import { useGatewayStatusController } from "./use-gateway-status-controller";
import { useGatewaySyncRequests } from "./use-gateway-sync";
import { useSettingsLeaveGuard } from "./use-settings-leave-guard";
import { useSymbolSearch } from "./use-symbol-search";
import { useSymbolSelectionController } from "./use-symbol-selection-controller";
import { useWatchlistController } from "./use-watchlist-controller";

function AppContent() {
  const notifications = useNotify();
  const [mode, setMode] = useState<AppMode>("workspace");
  // 报告整页正在看的那一份：整页层挂在 shell 里，所以这个 id 住在 App。
  // 刻意不复用工作台的 `selectedReportId`：列表刷新会自动选中最新那份，挂载首帧就会误开整页。
  const [openReportId, setOpenReportId] = useState<string | null>(null);
  const [taskStatus, setTaskStatus] = useState<WorkspaceTaskStatus>("idle");
  const [activeSettingsSection, setActiveSettingsSection] = useState<SettingsSectionId>("models");
  const previousTaskStatusRef = useRef<WorkspaceTaskStatus>("idle");

  // 一切 mode 切换都走守卫：设置页有未保存更改时，离开 settings 的切换先经确认。
  const leaveGuard = useSettingsLeaveGuard({ mode, setMode });
  const requestMode = leaveGuard.requestMode;

  const requestGatewaySync = useGatewaySyncRequests();
  const symbol = useSymbolSelectionController();
  const watchlist = useWatchlistController({
    setSelectedSymbolId: symbol.setSelectedSymbolId,
    searchQuery: symbol.searchQuery,
    setSearchQuery: symbol.setSearchQuery,
    setMode: requestMode,
  });
  const gateway = useGatewayStatusController({
    requestGatewaySync,
    applyWatchlistItems: watchlist.applyWatchlistItems,
    clearFeedback: watchlist.clearFeedback,
  });

  const { markGatewayAvailable } = gateway;
  const {
    clearFeedback,
    handleAddSymbol: addSymbol,
    handleRemoveSymbol: removeSymbol,
    handleReorderSymbols,
    refreshWatchlistState,
  } = watchlist;
  const { setSelectedSymbolId, selectedSymbolId, searchQuery, setSearchQuery } = symbol;
  // 完整自选列表（不是搜索过滤后的 filteredSymbols）：当前选中项即使被搜索词筛掉，
  // 它的 analysis_status / data_source 仍然是面板第一帧的就绪种子。
  const selectedSymbolSeed = useSelectedSymbolSeed(watchlist.symbols, selectedSymbolId);

  const handleSearchQueryChange = useCallback(
    (value: string) => {
      clearFeedback();
      setSearchQuery(value);
    },
    [clearFeedback, setSearchQuery],
  );

  const handleSelectMode = useCallback(
    (nextMode: AppMode) => {
      requestMode(nextMode, () => {
        if (nextMode !== "report") setOpenReportId(null);
      });
    },
    [requestMode],
  );

  const handleAddSymbol = useCallback(
    async (explicitSymbol?: string): Promise<boolean> => {
      const success = await addSymbol(explicitSymbol);
      if (success) {
        markGatewayAvailable();
      }
      return success;
    },
    [addSymbol, markGatewayAvailable],
  );

  const handleSelectSymbol = useCallback(
    (symbolId: string) => {
      // 换交易对回工作台：若当前在有未保存更改的设置页，标的切换与页面切换一并由守卫暂存，确认丢弃后再生效。
      requestMode("workspace", () => {
        clearFeedback();
        setSelectedSymbolId(symbolId);
        setOpenReportId(null);
      });
    },
    [clearFeedback, requestMode, setSelectedSymbolId],
  );

  const handleOpenReport = useCallback(
    (reportId: string) => {
      if (!reportId) return;
      requestMode("report", () => {
        setOpenReportId(reportId);
      });
    },
    [requestMode],
  );

  const handleCloseReport = useCallback(() => {
    requestMode("workspace", () => {
      setOpenReportId(null);
    });
  }, [requestMode]);

  const handleRemoveSymbol = useCallback(
    async (symbol: string) => {
      const removed = await removeSymbol(symbol);
      if (removed && shouldCloseReportOnSymbolRemoval(openReportId, selectedSymbolId, symbol)) {
        setOpenReportId(null);
        requestMode("workspace");
      }
    },
    [openReportId, removeSymbol, requestMode, selectedSymbolId],
  );

  const filteredSymbols = useMemo(() => {
    const owned = watchlist.symbols ?? [];
    const query = searchQuery.trim().toLowerCase();
    if (!query) return owned;
    return owned.filter((item) => item.symbol.toLowerCase().includes(query));
  }, [searchQuery, watchlist.symbols]);

  // 自选列表**还没读到**与**读到了、是空的**必须能分开：后者说"暂无自选"，前者只能说还在问。
  const watchlistPending = watchlist.symbols === null;
  const watchlistLoaded = watchlist.symbols !== null;
  // 自选落地后记住最后选中的交易对；空列表写空，下一次启动由它回落。
  useEffect(() => {
    if (watchlistLoaded) writeWorkspaceView({ symbol: selectedSymbolId });
  }, [selectedSymbolId, watchlistLoaded]);

  // 候选来自网关目录（片段匹配）；已加进自选的标注出来，避免点了才发现重复。
  const { candidates, candidatesUnavailable, isSearching } = useSymbolSearch(searchQuery);
  const symbolCandidates = useMemo(
    () =>
      candidates.map((item) => ({
        symbol: item.symbol,
        inWatchlist: (watchlist.symbols ?? []).some((own) => own.symbol === item.symbol),
      })),
    [candidates, watchlist.symbols],
  );

  const desktopShell = isDesktopHost();
  const appShellClassName = useMemo(() => {
    const classes = ["app-shell"];
    if (desktopShell) classes.push("is-desktop-shell");
    if (mode === "settings") classes.push("is-settings-mode");
    return classes.join(" ");
  }, [desktopShell, mode]);

  useEffect(() => {
    let retryTimer: number | null = null;
    const applyFocus = (payload: { symbol: string | null; open_popover: boolean }) => {
      if (isDesktopPdfExporting()) {
        if (retryTimer !== null) window.clearTimeout(retryTimer);
        retryTimer = window.setTimeout(() => {
          retryTimer = null;
          applyFocus(payload);
        }, 300);
        return;
      }
      const symbolToFocus = payload.symbol?.trim();
      requestMode("workspace", () => {
        clearFeedback();
        if (symbolToFocus) {
          setSelectedSymbolId(symbolToFocus);
        }
        setOpenReportId(null);
        if (payload.open_popover) {
          window.requestAnimationFrame(() => requestOpenChartAlertsPopover());
        }
      });
    };
    const unsubscribe = subscribeDesktopFocusAlert(applyFocus);
    return () => {
      if (retryTimer !== null) window.clearTimeout(retryTimer);
      unsubscribe();
    };
  }, [clearFeedback, requestMode, setSelectedSymbolId]);

  useEffect(() => {
    const previous = previousTaskStatusRef.current;
    previousTaskStatusRef.current = taskStatus;
    const enteredRunning = previous !== "running" && taskStatus === "running";
    const exitedRunning = previous !== "idle" && taskStatus !== "running" && taskStatus !== previous;
    if (!selectedSymbolId || (!enteredRunning && !exitedRunning)) {
      return;
    }

    let disposed = false;
    void refreshWatchlistState(selectedSymbolId)
      .then(() => {
        if (!disposed) markGatewayAvailable();
      })
      .catch((error) => {
        logger.warn("refreshWatchlistState failed", { error: String(error) });
      });
    return () => {
      disposed = true;
    };
  }, [markGatewayAvailable, refreshWatchlistState, selectedSymbolId, taskStatus]);

  const previousMarketLiveRef = useRef(gateway.marketLiveStatus);
  useEffect(() => {
    const prev = previousMarketLiveRef.current;
    previousMarketLiveRef.current = gateway.marketLiveStatus;
    if (prev !== "ok" && gateway.marketLiveStatus === "ok") {
      clearFeedback();
    }
  }, [clearFeedback, gateway.marketLiveStatus]);

  // 桌面宿主看门狗耗尽时通过 prophex://boot-state 广播终态错误；工作区挂载后显式提示恢复路径。
  useEffect(() => {
    if (!isDesktopHost()) return;
    return subscribeDesktopBootState((payload) => {
      if (payload?.stage !== "error") return;
      const detail = payload.error?.message?.trim() || payload.detail?.trim();
      notifications.error(
        detail
          ? keyFact("本地网关守护进程异常停止：{detail}。请重启 Prophex 或在设置中查看日志。", { detail })
          : keyFact("本地网关守护进程异常停止且重启次数已用尽，请重新打开 Prophex 或检查网关日志。"),
        { key: "desktop-gateway-watchdog", scope: "global" },
      );
    });
  }, [notifications]);

  const handleTacticalSymbolStateChanged = useCallback(
    (changedSymbol: string) => {
      if (!changedSymbol) return;
      void refreshWatchlistState(changedSymbol)
        .then(() => {
          markGatewayAvailable();
        })
        .catch((error) => {
          logger.warn("refreshWatchlistState failed", { error: String(error), symbol: changedSymbol });
        });
    },
    [markGatewayAvailable, refreshWatchlistState],
  );

  const tacticalRuntime = useTacticalTaskRuntime({
    focusedSymbolId: selectedSymbolId || null,
    foregroundMounted: Boolean(selectedSymbolId),
    onSymbolStateChanged: handleTacticalSymbolStateChanged,
  });

  const effectiveTaskStatus: WorkspaceTaskStatus =
    tacticalRuntime.activeSymbols.length > 0 || tacticalRuntime.startingSymbols.size > 0 ? "running" : taskStatus;

  const taskStatusContextValue = useMemo(
    () => ({ status: effectiveTaskStatus, setStatus: setTaskStatus }),
    [effectiveTaskStatus],
  );

  return (
    <MarketStreamProvider
      watchlistSymbols={watchlist.watchlistSymbols}
      onQuotes={watchlist.applyStreamQuotes}
      onStatusChange={watchlist.handleStreamStatusChange}
    >
      <TaskStatusContext.Provider value={taskStatusContextValue}>
        <DesktopHandoffVeil />
        <AlertStreamBridge />
        <AlertNotificationBridge gatewayConnected={gateway.gatewayConnected} />
        <NotificationViewport />
        <SettingsLeaveDialog
          busy={leaveGuard.isMutating}
          onDiscard={leaveGuard.discardAndLeave}
          onStay={leaveGuard.stay}
          open={leaveGuard.dialogOpen}
        />
        <LiveQuoteStoreContext.Provider value={watchlist.quoteStore}>
          <AppShellView
            activeSettingsSection={activeSettingsSection}
            appShellClassName={appShellClassName}
            desktopShell={desktopShell}
            filteredSymbols={filteredSymbols}
            gatewayConnected={gateway.gatewayConnected}
            gatewayFailureReason={gateway.gatewayFailureReason}
            isAdding={watchlist.isAdding}
            isReordering={watchlist.isReordering}
            mode={mode}
            openReportId={openReportId}
            onOpenReport={handleOpenReport}
            onCloseReport={handleCloseReport}
            onAddSymbol={handleAddSymbol}
            onReorderSymbols={handleReorderSymbols}
            onRemoveSymbol={handleRemoveSymbol}
            onRetryGatewayConnection={gateway.handleRetryGatewayConnection}
            onSearchQueryChange={handleSearchQueryChange}
            onSelectSymbol={handleSelectSymbol}
            onAddCandidate={handleAddSymbol}
            symbolCandidates={symbolCandidates}
            symbolCandidatesUnavailable={candidatesUnavailable}
            searchingSymbols={isSearching}
            providerRuntimeLabel={gateway.providerRuntimeLabel}
            removingSymbols={watchlist.removingSymbols}
            retryInFlight={gateway.retryInFlight}
            runtimeAlert={gateway.runtimeAlert}
            runtimeAlertKind={gateway.runtimeAlertKind}
            searchQuery={symbol.searchQuery}
            selectedSymbolId={symbol.selectedSymbolId}
            selectedSymbolSeed={selectedSymbolSeed}
            tacticalRuntime={tacticalRuntime}
            setActiveSettingsSection={setActiveSettingsSection}
            onSettingsUnsavedChange={leaveGuard.setSettingsDirty}
            onSettingsMutatingChange={leaveGuard.setSettingsMutating}
            setMode={handleSelectMode}
            setProviderRuntimeLabel={gateway.setProviderRuntimeLabel}
            marketSourceUnavailable={gateway.marketUnavailable}
            marketSourceUnavailableDetail={gateway.marketUnavailableDetail}
            marketSourceLiveStatus={gateway.marketLiveStatus}
            marketSourceEgress={gateway.marketEgress}
            marketSourceDiagnosticsFailed={gateway.diagnosticsFailed}
            watchlistFeedback={watchlist.watchlistFeedback}
            watchlistPending={watchlistPending}
            watchlistCount={watchlist.symbols?.length ?? 0}
            watchlistSymbols={watchlist.watchlistSymbols}
          />
        </LiveQuoteStoreContext.Provider>
      </TaskStatusContext.Provider>
    </MarketStreamProvider>
  );
}

export function App() {
  return (
    <UiLanguageProvider initialLanguage={getInitialUiLanguage()} loadLanguage={loadSettings}>
      <NotificationProvider>
        <AppContent />
      </NotificationProvider>
    </UiLanguageProvider>
  );
}
