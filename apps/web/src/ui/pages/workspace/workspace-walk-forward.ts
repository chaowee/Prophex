import { useCallback, useRef, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import { logger } from "@/ui/lib/logger";

import { timeframeMs, type MarketTimeframe } from "./constants";
import { loadMarketChart, type MarketChartResponse } from "./market-client";
import { mergeWindow, type ChartWindow } from "./chart-window-coverage";
import {
  CHART_DISPLAY_LIMIT,
  chartRequestLimit,
  chartWindowBars,
  isRequestAborted,
} from "./workspace-controller-utils";

interface UseWorkspaceWalkForwardOptions {
  selectedSymbolId: string;
  timeframe: MarketTimeframe;
  chartContextRef: MutableRefObject<string | null>;
  pointsRef: MutableRefObject<MarketChartResponse["points"]>;
  warmupBarsRef: MutableRefObject<number>;
  trimmedRightEdgeRef: MutableRefObject<boolean>;
  setHasTrimmedRightEdge: (value: boolean) => void;
  setIsLoadingHistory: Dispatch<SetStateAction<boolean>>;
  setChart: Dispatch<SetStateAction<ChartWindow | null>>;
  refreshChart: (replaceInFlight?: boolean) => void;
}

/**
 * 历史复盘右滑顺推分页与「回到最新」显式动作控制。
 *
 * 当用户深度左滑超出窗口预算导致右端 K 线被裁掉时，`trimmedRightEdge` 置为 `true`；
 * 此后向右拖至当前历史切片右缘时按 400 根步长向后顺推加载下一段历史，直至触达实时当下才恢复跟随。
 */
export function useWorkspaceWalkForward({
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
}: UseWorkspaceWalkForwardOptions) {
  const forwardSliceInFlightRef = useRef(false);

  const resetWalkForward = useCallback(() => {
    forwardSliceInFlightRef.current = false;
    setHasTrimmedRightEdge(false);
  }, [setHasTrimmedRightEdge]);

  const prepareReturnToLatest = useCallback(() => {
    setHasTrimmedRightEdge(false);
  }, [setHasTrimmedRightEdge]);

  const returnToLatest = useCallback(() => {
    setHasTrimmedRightEdge(false);
    refreshChart(true);
  }, [refreshChart, setHasTrimmedRightEdge]);

  const loadNewerBars = useCallback(() => {
    if (!trimmedRightEdgeRef.current || !selectedSymbolId) {
      setHasTrimmedRightEdge(false);
      refreshChart(true);
      return;
    }
    if (forwardSliceInFlightRef.current) return;
    const newestTs = pointsRef.current.at(-1)?.ts;
    const stepMs = timeframeMs(timeframe);
    const newestMs = newestTs ? Date.parse(newestTs) : Number.NaN;
    const nextEndMs = newestMs + CHART_DISPLAY_LIMIT * stepMs;
    if (!Number.isFinite(nextEndMs) || stepMs <= 0 || nextEndMs >= Date.now() - stepMs) {
      setHasTrimmedRightEdge(false);
      refreshChart(true);
      return;
    }
    const expectedContext = `${selectedSymbolId}:${timeframe}`;
    forwardSliceInFlightRef.current = true;
    setIsLoadingHistory(true);
    void loadMarketChart(selectedSymbolId, timeframe, {
      limit: chartRequestLimit(warmupBarsRef.current),
      endTime: new Date(nextEndMs).toISOString(),
    })
      .then((slice) => {
        if (chartContextRef.current !== expectedContext || !trimmedRightEdgeRef.current) return;
        const returnedNewest = slice.points.at(-1)?.ts;
        if (!returnedNewest || !newestTs || returnedNewest <= newestTs) {
          setHasTrimmedRightEdge(false);
          refreshChart(true);
          return;
        }
        const returnedNewestMs = Date.parse(returnedNewest);
        if (Number.isFinite(returnedNewestMs) && returnedNewestMs >= Date.now() - stepMs * 1.5) {
          setHasTrimmedRightEdge(false);
        }
        setChart((current) =>
          mergeWindow(current, slice, {
            metadataFrom: "incoming",
            budget: chartWindowBars(warmupBarsRef.current),
            keep: "newest",
          }),
        );
      })
      .catch((error: unknown) => {
        if (!isRequestAborted(error)) {
          logger.debug("forward chart slice failed", { symbol: selectedSymbolId, timeframe, error: String(error) });
        }
      })
      .finally(() => {
        forwardSliceInFlightRef.current = false;
        setIsLoadingHistory(false);
      });
  }, [
    chartContextRef,
    pointsRef,
    refreshChart,
    selectedSymbolId,
    setChart,
    setHasTrimmedRightEdge,
    setIsLoadingHistory,
    timeframe,
    trimmedRightEdgeRef,
    warmupBarsRef,
  ]);

  return {
    loadNewerBars,
    prepareReturnToLatest,
    resetWalkForward,
    returnToLatest,
  };
}
