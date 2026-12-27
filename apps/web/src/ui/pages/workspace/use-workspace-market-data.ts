import { useEffect, useRef } from "react";

import { EMPTY_WINDOW_COVERAGE, mergeWindow } from "./chart-window-coverage";
import { useChartTailSync } from "./use-chart-tail-sync";
import { useChartWarmupRefill } from "./use-chart-warmup-refill";
import { useChartGapHeal } from "./use-chart-gap-heal";
import { useGatewaySettings } from "./use-gateway-settings";
import { useMarketSymbolDetail } from "./use-market-symbol-detail";
import { useWorkspaceChartHistory } from "./use-workspace-chart-history";
import { useWorkspaceChartRefresh } from "./use-workspace-chart-refresh";
import { useWorkspaceChartStore } from "./use-workspace-chart-store";
import { useWorkspaceChartStream } from "./use-workspace-chart-stream";
import { useWorkspaceWalkForward } from "./workspace-walk-forward";
import { useMarketStream } from "@/ui/streams/market-stream-context";
import { chartWindowBars } from "./workspace-controller-utils";

interface UseWorkspaceMarketDataOptions {
  isActive: boolean;
  selectedSymbolId: string;
  /** 已启用指标要求的预热根数（由 WorkspacePage 从指标实例推导后下传）。 */
  warmupBars: number;
  /** 网关此刻够不够得着（`null` = 这一轮没有失败结论）：由「够不着」变可达时要重读设置。 */
  gatewayFailure?: "auth" | "unreachable" | null;
  /** 诊断层确认行情源实时可用（`market_live === "ok"`）。 */
  marketLive?: boolean;
  /** 诊断层已确认行情源不可用。 */
  marketUnavailable?: boolean | null;
  /** 缺口弹层与自愈共用的"行情源不可用/降级"事实。 */
  gapSourceUnavailable?: boolean;
}

export function useWorkspaceMarketData({
  isActive,
  selectedSymbolId,
  warmupBars,
  gatewayFailure = null,
  marketLive,
  marketUnavailable = null,
  gapSourceUnavailable = false,
}: UseWorkspaceMarketDataOptions) {
  const store = useWorkspaceChartStore();
  const {
    chart,
    timeframe,
    setTimeframe,
    setChart,
    isLoading,
    isLoadingHistory,
    historyUnlockToken,
    viewportAtLatest,
    hasTrimmedRightEdge,
    setViewportFollowing,
    reachedLibraryStart,
    chartPointCountRef,
    oldestPointRef,
    pointsRef,
    warmupBarsRef,
    sizedWarmupRef,
    chartRefreshMessage,
    setChartRefreshMessage,
    streamStatus,
    streamLastEventAt,
    setStreamLastEventAt,
    chartAdvancedAt,
    setReachedLibraryStart,
    viewportAtLatestRef,
    trimmedRightEdgeRef,
  } = store;
  const { outputLanguage, availableModels, chatVisionModels, defaultModel, settingsLoadFailed, retryLoadSettings } =
    useGatewaySettings({ gatewayFailure });
  const { applyLivePrice, detail, livePriceStore, marketError, refreshDetail } =
    useMarketSymbolDetail(selectedSymbolId);
  const { status: sharedStreamStatus, subscribeChart, resubscribe: resubscribeStream } = useMarketStream();

  const history = useWorkspaceChartHistory({ store, isActive, selectedSymbolId, timeframe });
  const { abortHistoryRequest, cancelHistoryRequest, loadOlderBatch, loadOlderBars, resetExhaustedHistory } = history;
  const refresh = useWorkspaceChartRefresh({
    store,
    selectedSymbolId,
    timeframe,
    abortHistoryRequest,
    cancelHistoryRequest,
    resetExhaustedHistory,
    loadOlderBatch,
  });
  const { refreshChart, retryChartFailure, chartContextRef } = refresh;

  const marketOffline =
    gatewayFailure !== null ||
    marketUnavailable === true ||
    (!marketLive && chart?.market_available === false && detail?.market_available === false);

  const hasLoadedWindowRef = useRef(false);
  hasLoadedWindowRef.current =
    chart !== null && chart.symbol === selectedSymbolId && chart.timeframe === timeframe && chart.points.length > 0;
  const currentTailTsRef = useRef<string | null>(null);
  currentTailTsRef.current =
    chart !== null && chart.symbol === selectedSymbolId && chart.timeframe === timeframe
      ? (chart.points.at(-1)?.ts ?? null)
      : null;

  const { syncTail, chartStalledSeconds } = useChartTailSync({
    isActive,
    selectedSymbolId,
    timeframe,
    warmupBarsRef,
    viewportAtLatestRef,
    setChart,
    streamStatus,
    streamLastEventAt,
    chartAdvancedAt,
    refreshDetail,
    hasLoadedWindowRef,
    currentTailTsRef,
    marketOffline,
  });

  const { loadNewerBars, prepareReturnToLatest, resetWalkForward, returnToLatest } = useWorkspaceWalkForward({
    selectedSymbolId,
    timeframe,
    chartContextRef,
    pointsRef,
    warmupBarsRef,
    trimmedRightEdgeRef,
    setHasTrimmedRightEdge: store.setHasTrimmedRightEdge,
    setIsLoadingHistory: store.setIsLoadingHistory,
    setChart,
    refreshChart,
  });

  useEffect(() => {
    abortHistoryRequest();
    setChart(null);
    setChartRefreshMessage(null);
    setStreamLastEventAt(null);
    resetExhaustedHistory();
    resetWalkForward();
    setReachedLibraryStart(false);
    setViewportFollowing(true);
    refreshChart(true);
  }, [
    abortHistoryRequest,
    refreshChart,
    resetExhaustedHistory,
    resetWalkForward,
    setChart,
    setChartRefreshMessage,
    setReachedLibraryStart,
    setStreamLastEventAt,
    setViewportFollowing,
  ]);

  useWorkspaceChartStream({
    store,
    selectedSymbolId,
    timeframe,
    subscribeChart,
    applyLivePrice,
    syncTail,
    sharedStreamStatus,
    detailSymbol: detail?.symbol ?? null,
    detailDataSource: detail?.data_source ?? null,
    marketLive,
    refreshDetail,
  });

  const chartPointCount = chart?.points.length ?? 0;
  chartPointCountRef.current = chartPointCount;
  const oldestPoint = chart?.points[0]?.ts;
  oldestPointRef.current =
    chart && oldestPoint ? { symbol: chart.symbol, timeframe: chart.timeframe, ts: oldestPoint } : null;
  pointsRef.current = chart?.points ?? [];
  warmupBarsRef.current = Math.max(0, warmupBars);

  const { warmupShortfall } = useChartWarmupRefill({
    chartPointCount,
    chartPointsLength: chart?.points.length ?? null,
    reachedLibraryStart,
    loadOlderBatch,
    selectedSymbolId,
    sizedWarmupRef,
    warmupBars,
    warmupBarsRef,
  });

  const windowCoverage = chart?.windowCoverage ?? EMPTY_WINDOW_COVERAGE;
  useChartGapHeal({
    symbol: selectedSymbolId,
    timeframe,
    coverage: windowCoverage,
    sourceUnavailable: gapSourceUnavailable,
    applySlice: (response) =>
      setChart((current) => mergeWindow(current, response, { budget: chartWindowBars(warmupBarsRef.current) })),
  });

  return {
    chart,
    chartAdvancedAt,
    chartRefreshMessage,
    chartStalledSeconds,
    detail,
    livePriceStore,
    hasNewerBars: !viewportAtLatest || hasTrimmedRightEdge,
    hasTrimmedRightEdge,
    historyUnlockToken,
    availableModels,
    chatVisionModels,
    defaultModel,
    settingsLoadFailed,
    retryLoadSettings,
    isLoading,
    isLoadingHistory,
    loadNewerBars,
    loadOlderBars,
    prepareReturnToLatest,
    returnToLatest,
    marketError,
    outputLanguage,
    refreshChart,
    refreshDetail,
    retryChartFailure,
    setViewportFollowing,
    streamStatus,
    streamLastEventAt,
    resubscribeStream,
    setTimeframe,
    timeframe,
    warmupShortfall,
    windowCoverage,
  };
}
