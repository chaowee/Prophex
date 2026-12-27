import { useCallback, useEffect, useRef } from "react";

import { logger } from "@/ui/lib/logger";
import { KLINE_FETCH_FAILED_DETAIL } from "@/ui/lib/market-notices";
import { loadMarketChart } from "@/ui/domains/workspace/market-client";
import { mergeWindow } from "./chart-window-coverage";
import {
  chartRequestLimit,
  chartWindowBars,
  CHART_DISPLAY_LIMIT,
  isRequestAborted,
} from "./workspace-controller-utils";
import type { WorkspaceChartStore } from "./use-workspace-chart-store";
import type { MarketTimeframe } from "./constants";

export function useWorkspaceChartRefresh({
  store,
  selectedSymbolId,
  timeframe,
  abortHistoryRequest,
  cancelHistoryRequest,
  resetExhaustedHistory,
  loadOlderBatch,
}: {
  store: WorkspaceChartStore;
  selectedSymbolId: string;
  timeframe: MarketTimeframe;
  abortHistoryRequest: () => void;
  cancelHistoryRequest: () => void;
  resetExhaustedHistory: () => void;
  loadOlderBatch: (limit: number) => Promise<unknown> | void;
}) {
  const {
    warmupBarsRef,
    sizedWarmupRef,
    viewportAtLatestRef,
    trimmedRightEdgeRef,
    chartFailureKindRef,
    chartPointCountRef,
    setChart,
    setIsLoading,
    setIsLoadingHistory,
    setChartRefreshMessage,
    setChartAdvancedAt,
    setReachedLibraryStart,
    setHasTrimmedRightEdge,
    setViewportFollowing,
  } = store;
  const chartRequestRef = useRef<{ controller: AbortController; sequence: number } | null>(null);
  const chartRequestSequenceRef = useRef(0);
  const localChartRequestRef = useRef<AbortController | null>(null);
  const fullChartAppliedRef = useRef(false);
  const chartContextRef = useRef<string | null>(null);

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
    [
      abortHistoryRequest,
      chartFailureKindRef,
      chartPointCountRef,
      selectedSymbolId,
      setChart,
      setChartAdvancedAt,
      setChartRefreshMessage,
      setHasTrimmedRightEdge,
      setIsLoading,
      setReachedLibraryStart,
      setViewportFollowing,
      sizedWarmupRef,
      timeframe,
      trimmedRightEdgeRef,
      viewportAtLatestRef,
      warmupBarsRef,
    ],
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
  }, [
    cancelHistoryRequest,
    chartFailureKindRef,
    resetExhaustedHistory,
    selectedSymbolId,
    setChart,
    setChartAdvancedAt,
    setChartRefreshMessage,
    setIsLoadingHistory,
  ]);

  const retryChartFailure = useCallback(() => {
    if (chartFailureKindRef.current === "history") {
      void loadOlderBatch(CHART_DISPLAY_LIMIT);
      return;
    }
    refreshChart(true);
  }, [chartFailureKindRef, loadOlderBatch, refreshChart]);

  return { refreshChart, retryChartFailure, chartContextRef };
}
