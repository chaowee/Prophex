import { useCallback, useEffect, useRef, useState } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import { logger } from "@/ui/lib/logger";
import { type MarketTimeframe } from "./constants";
import { loadMarketChart, type MarketChartResponse } from "./market-client";
import { readWorkspaceView, useWorkspaceView, writeWorkspaceView } from "./workspace-view";
import { useMarketSymbolDetail } from "./use-market-symbol-detail";
import { useChartHistoryLoad } from "./use-chart-history-load";
import { useChartWarmupRefill } from "./use-chart-warmup-refill";
import { useChartGapHeal } from "./use-chart-gap-heal";
import { EMPTY_WINDOW_COVERAGE, mergeWindow, type ChartWindow } from "./chart-window-coverage";
import type { PendingRequest, WorkspaceGatewayFailure } from "./workspace-controller-types";
import {
  chartRequestLimit,
  chartWindowBars,
  CHART_DISPLAY_LIMIT,
  isRequestAborted,
  liveFramePrice,
  mergeRealtimeChartPoint,
  normalizePointTs,
  realtimeMergeVerdict,
} from "./workspace-controller-utils";
import { useGatewaySettings } from "./use-gateway-settings";
import { useChartTailSync } from "./use-chart-tail-sync";
import { useWorkspaceWalkForward } from "./workspace-walk-forward";
import { streamStatusForConnection, useMarketStream, type StreamStatus } from "@/ui/streams/market-stream-context";
import { KLINE_FETCH_FAILED_DETAIL } from "@/ui/lib/market-notices";
import type { MarketStreamEvent } from "@/ui/lib/market-contracts";

interface UseWorkspaceMarketDataOptions {
  isActive: boolean;
  selectedSymbolId: string;
  /** 已启用指标要求的预热根数（由 WorkspacePage 从指标实例推导后下传）。 */
  warmupBars: number;
  /** 网关此刻够不够得着（`null` = 这一轮没有失败结论）：由「够不着」变可达时要重读设置。 */
  gatewayFailure?: WorkspaceGatewayFailure;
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
  const workspaceView = useWorkspaceView();
  const [timeframe, setTimeframeState] = useState<MarketTimeframe>(() => readWorkspaceView().chartTimeframe);
  useEffect(() => {
    setTimeframeState((current) => (current === workspaceView.chartTimeframe ? current : workspaceView.chartTimeframe));
  }, [workspaceView.chartTimeframe]);
  const setTimeframe = useCallback((next: MarketTimeframe) => {
    setTimeframeState(next);
    writeWorkspaceView({ chartTimeframe: next });
  }, []);
  const [chart, setChart] = useState<ChartWindow | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [historyUnlockToken, setHistoryUnlockToken] = useState(0);
  const [viewportAtLatest, setViewportAtLatestState] = useState(true);
  const viewportAtLatestRef = useRef(true);
  const [hasTrimmedRightEdge, setHasTrimmedRightEdgeState] = useState(false);
  const trimmedRightEdgeRef = useRef(false);
  const setHasTrimmedRightEdge = useCallback((next: boolean) => {
    trimmedRightEdgeRef.current = next;
    setHasTrimmedRightEdgeState(next);
  }, []);
  const wasInactiveRef = useRef(!isActive);
  const setViewportFollowing = useCallback(
    (atLatest: boolean) => {
      viewportAtLatestRef.current = atLatest;
      if (atLatest) setHasTrimmedRightEdge(false);
      setViewportAtLatestState(atLatest);
    },
    [setHasTrimmedRightEdge],
  );
  const [reachedLibraryStart, setReachedLibraryStart] = useState(false);
  const chartPointCountRef = useRef(0);
  const oldestPointRef = useRef<{ symbol: string; timeframe: string; ts: string } | null>(null);
  const pointsRef = useRef<MarketChartResponse["points"]>([]);
  const warmupBarsRef = useRef(0);
  const sizedWarmupRef = useRef(0);
  const [chartRefreshMessage, setChartRefreshMessage] = useState<ErrorFact | null>(null);
  const chartFailureKindRef = useRef<"chart" | "history" | null>(null);
  const [streamStatus, setStreamStatus] = useState<StreamStatus>("connecting");
  const [streamLastEventAt, setStreamLastEventAt] = useState<string | null>(null);
  const [chartAdvancedAt, setChartAdvancedAt] = useState<string | null>(null);
  const { outputLanguage, availableModels, chatVisionModels, defaultModel, settingsLoadFailed, retryLoadSettings } =
    useGatewaySettings({
      gatewayFailure,
    });
  const { applyLivePrice, detail, livePriceStore, marketError, refreshDetail } =
    useMarketSymbolDetail(selectedSymbolId);
  const chartDataSourceRef = useRef<MarketChartResponse["data_source"] | undefined>(undefined);
  chartDataSourceRef.current = chart?.data_source;
  const chartRequestRef = useRef<PendingRequest | null>(null);
  const chartRequestSequenceRef = useRef(0);
  const localChartRequestRef = useRef<AbortController | null>(null);
  const fullChartAppliedRef = useRef(false);
  const chartContextRef = useRef<string | null>(null);
  const { status: sharedStreamStatus, subscribeChart, resubscribe: resubscribeStream } = useMarketStream();

  const markTrimmedRightEdge = useCallback(() => setHasTrimmedRightEdge(true), [setHasTrimmedRightEdge]);
  const { abortHistoryRequest, cancelHistoryRequest, loadOlderBatch, loadOlderBars, resetExhaustedHistory } =
    useChartHistoryLoad({
      selectedSymbolId,
      timeframe,
      oldestPointRef,
      viewportAtLatestRef,
      trimmedRightEdgeRef,
      onTrimRightEdge: markTrimmedRightEdge,
      warmupBarsRef,
      chartFailureKindRef,
      setChart,
      setIsLoadingHistory,
      setReachedLibraryStart,
      setChartRefreshMessage,
    });

  const unlockHistoryBoundary = useCallback(() => {
    resetExhaustedHistory();
    setReachedLibraryStart((reached) => {
      if (reached) sizedWarmupRef.current = 0;
      return false;
    });
    setHistoryUnlockToken((token) => token + 1);
  }, [resetExhaustedHistory]);

  useEffect(() => {
    if (!isActive) {
      wasInactiveRef.current = true;
      return;
    }
    if (wasInactiveRef.current) {
      wasInactiveRef.current = false;
      unlockHistoryBoundary();
    }
  }, [isActive, unlockHistoryBoundary]);

  const refreshChart = useCallback(
    (replaceInFlight = false) => {
      if (!selectedSymbolId) return;
      const context = `${selectedSymbolId}:${timeframe}`;
      const contextChanged = chartContextRef.current !== context;
      chartContextRef.current = context;
      const activeRequest = chartRequestRef.current;
      if (activeRequest) {
        if (!replaceInFlight) return;
        activeRequest.controller.abort();
      }
      const controller = new AbortController();
      const sequence = ++chartRequestSequenceRef.current;
      chartRequestRef.current = { controller, sequence };
      setIsLoading(true);
      fullChartAppliedRef.current = false;
      localChartRequestRef.current?.abort();
      if (replaceInFlight && contextChanged) {
        const localController = new AbortController();
        localChartRequestRef.current = localController;
        void loadMarketChart(selectedSymbolId, timeframe, {
          limit: chartRequestLimit(warmupBarsRef.current),
          fill: false,
          signal: localController.signal,
        })
          .then((localChart) => {
            if (
              localController.signal.aborted ||
              fullChartAppliedRef.current ||
              chartRequestRef.current?.sequence !== sequence ||
              localChart.symbol !== selectedSymbolId ||
              localChart.timeframe !== timeframe
            )
              return;
            setChart((current) =>
              mergeWindow(current, localChart, {
                replace: true,
                budget: chartWindowBars(warmupBarsRef.current),
              }),
            );
          })
          .catch((error: unknown) => {
            if (!localController.signal.aborted && !isRequestAborted(error)) {
              logger.debug("local chart seed failed", { symbol: selectedSymbolId, timeframe, error: String(error) });
            }
          })
          .finally(() => {
            if (localChartRequestRef.current === localController) {
              localChartRequestRef.current = null;
            }
          });
      }
      const requestedLimit = chartRequestLimit(warmupBarsRef.current);
      // 记本次请求**实际能提供的预热根数**（受单次接口上限 1000 钳制），大周期均线（如 MA360/MA1200）
      // 剩余不足的预热段由 `useChartWarmupRefill` 自动分批向左补齐，不再被误判为已满足。
      sizedWarmupRef.current = Math.max(0, requestedLimit - CHART_DISPLAY_LIMIT);
      void loadMarketChart(selectedSymbolId, timeframe, {
        limit: requestedLimit,
        signal: controller.signal,
      })
        .then((nextChart) => {
          if (
            chartRequestRef.current?.sequence !== sequence ||
            nextChart.symbol !== selectedSymbolId ||
            nextChart.timeframe !== timeframe
          )
            return;
          fullChartAppliedRef.current = true;
          const wasBrowsing = !viewportAtLatestRef.current || trimmedRightEdgeRef.current;
          setHasTrimmedRightEdge(false);
          setViewportFollowing(true);
          setReachedLibraryStart(false);
          abortHistoryRequest();
          setChart((current) =>
            mergeWindow(current, nextChart, {
              replace: wasBrowsing,
              budget: chartWindowBars(warmupBarsRef.current),
            }),
          );
          if (nextChart.data_source === "live" && nextChart.points.length < requestedLimit)
            setReachedLibraryStart(true);
          setChartAdvancedAt(new Date().toISOString());
          if (chartFailureKindRef.current !== "history") {
            chartFailureKindRef.current = null;
            setChartRefreshMessage(null);
          }
        })
        .catch((cause) => {
          if (isRequestAborted(cause) || chartRequestRef.current?.sequence !== sequence) return;
          chartFailureKindRef.current = "chart";
          setChartRefreshMessage({
            kind: "key",
            zh: chartPointCountRef.current > 0 ? "行情更新失败，显示上一份数据。" : KLINE_FETCH_FAILED_DETAIL,
          });
        })
        .finally(() => {
          if (chartRequestRef.current?.sequence === sequence) {
            chartRequestRef.current = null;
            setIsLoading(false);
          }
        });
    },
    [abortHistoryRequest, selectedSymbolId, setHasTrimmedRightEdge, setViewportFollowing, timeframe],
  );

  useEffect(() => {
    setChart(null);
    resetExhaustedHistory();
    setIsLoadingHistory(false);
    setChartAdvancedAt(null);
    chartFailureKindRef.current = null;
    setChartRefreshMessage(null);
    return () => {
      chartRequestRef.current?.controller.abort();
      localChartRequestRef.current?.abort();
      cancelHistoryRequest();
    };
  }, [cancelHistoryRequest, resetExhaustedHistory, selectedSymbolId]);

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
    setHasTrimmedRightEdge,
    setIsLoadingHistory,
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
  }, [abortHistoryRequest, refreshChart, resetExhaustedHistory, resetWalkForward, setViewportFollowing]);

  useEffect(() => {
    if (!selectedSymbolId) return;
    let disposed = false;
    const applyEvent = (event: MarketStreamEvent) => {
      if (disposed) return;
      const live = liveFramePrice(event, selectedSymbolId);
      if (live) applyLivePrice(live.symbol, live.price);
      if (event.type === "connection") {
        setStreamStatus(streamStatusForConnection(event));
        if (event.status === "connected" && viewportAtLatestRef.current && !trimmedRightEdgeRef.current) {
          syncTail();
        }
        return;
      }
      if (event.type === "snapshot") {
        setStreamStatus(event.connection);
        for (const item of event.klines) applyEvent(item);
        return;
      }
      if (event.type === "kline" && event.symbol === selectedSymbolId && event.timeframe === timeframe) {
        const point = { ...event.point, ts: normalizePointTs(event.point.ts) };
        setStreamLastEventAt(event.event_at);
        // 右端已被裁掉处于纯历史段时，实时流帧与历史段存在大跨度时间断层，绝不误触尾部刷新或拼接。
        if (trimmedRightEdgeRef.current) return;
        const verdict = realtimeMergeVerdict(pointsRef.current, point.ts);
        if (verdict === "sync") {
          syncTail(`${pointsRef.current.at(-1)?.ts ?? ""}|${point.ts}`);
          return;
        }
        if (verdict === "drop") return;
        setChart((current) => {
          const merged = mergeRealtimeChartPoint(current, {
            symbol: event.symbol,
            timeframe: event.timeframe,
            point,
            snapshotAt: event.event_at,
          });
          return merged && current ? { ...merged, windowCoverage: current.windowCoverage } : null;
        });
        if (chartDataSourceRef.current === "cached" && viewportAtLatestRef.current) {
          syncTail("kline-live-promote");
        }
        setChartAdvancedAt(event.event_at);
      }
    };
    const unsubscribe = subscribeChart({ symbol: selectedSymbolId, timeframe, onEvent: applyEvent });
    return () => {
      disposed = true;
      unsubscribe();
    };
  }, [applyLivePrice, syncTail, selectedSymbolId, subscribeChart, timeframe]);

  useEffect(() => {
    setStreamStatus(sharedStreamStatus);
  }, [sharedStreamStatus]);

  const detailSymbol = detail?.symbol ?? null;
  const detailDataSource = detail?.data_source ?? null;

  useEffect(() => {
    if (!marketLive || !selectedSymbolId) return;
    if (detailSymbol !== selectedSymbolId || detailDataSource !== "live") {
      refreshDetail(false);
    }
    if (chartDataSourceRef.current === "cached" && viewportAtLatestRef.current && !trimmedRightEdgeRef.current) {
      syncTail();
    }
  }, [detailDataSource, detailSymbol, marketLive, refreshDetail, selectedSymbolId, syncTail]);

  const retryChartFailure = useCallback(() => {
    if (chartFailureKindRef.current === "history") {
      void loadOlderBatch(CHART_DISPLAY_LIMIT);
      return;
    }
    refreshChart(true);
  }, [loadOlderBatch, refreshChart]);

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
