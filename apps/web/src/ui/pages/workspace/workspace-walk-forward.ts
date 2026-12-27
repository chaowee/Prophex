import { useCallback, useEffect, useRef, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import { logger } from "@/ui/lib/logger";

import { timeframeMs, type MarketTimeframe } from "./constants";
import { loadMarketChart, type MarketChartResponse } from "@/ui/domains/workspace/market-client";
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
  const forwardAbortRef = useRef<AbortController | null>(null);

  const abortForwardSlice = useCallback(() => {
    forwardAbortRef.current?.abort();
    forwardAbortRef.current = null;
    forwardSliceInFlightRef.current = false;
  }, []);

  useEffect(() => abortForwardSlice, [abortForwardSlice]);

  const resetWalkForward = useCallback(() => {
    abortForwardSlice();
    setHasTrimmedRightEdge(false);
  }, [abortForwardSlice, setHasTrimmedRightEdge]);

  const prepareReturnToLatest = useCallback(() => {
    abortForwardSlice();
    setHasTrimmedRightEdge(false);
  }, [abortForwardSlice, setHasTrimmedRightEdge]);

  const returnToLatest = useCallback(() => {
    abortForwardSlice();
    setHasTrimmedRightEdge(false);
    refreshChart(true);
  }, [abortForwardSlice, refreshChart, setHasTrimmedRightEdge]);

  const loadNewerBars = useCallback(
    (onSettled?: () => void) => {
      if (!trimmedRightEdgeRef.current || !selectedSymbolId) {
        abortForwardSlice();
        setHasTrimmedRightEdge(false);
        refreshChart(true);
        onSettled?.();
        return;
      }
      if (forwardSliceInFlightRef.current) {
        onSettled?.();
        return;
      }
      const newestTs = pointsRef.current.at(-1)?.ts;
      const stepMs = timeframeMs(timeframe);
      const newestMs = newestTs ? Date.parse(newestTs) : Number.NaN;
      const nextEndMs = newestMs + CHART_DISPLAY_LIMIT * stepMs;
      if (!Number.isFinite(nextEndMs) || stepMs <= 0 || nextEndMs >= Date.now() - stepMs) {
        abortForwardSlice();
        setHasTrimmedRightEdge(false);
        refreshChart(true);
        onSettled?.();
        return;
      }
      const expectedContext = `${selectedSymbolId}:${timeframe}`;
      const controller = new AbortController();
      forwardAbortRef.current = controller;
      forwardSliceInFlightRef.current = true;
      setIsLoadingHistory(true);
      void loadMarketChart(selectedSymbolId, timeframe, {
        limit: chartRequestLimit(warmupBarsRef.current),
        endTime: new Date(nextEndMs).toISOString(),
        signal: controller.signal,
      })
        .then((slice) => {
          if (
            controller.signal.aborted ||
            chartContextRef.current !== expectedContext ||
            !trimmedRightEdgeRef.current
          ) {
            return;
          }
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
          if (!controller.signal.aborted && !isRequestAborted(error)) {
            logger.debug("forward chart slice failed", { symbol: selectedSymbolId, timeframe, error: String(error) });
          }
        })
        .finally(() => {
          if (forwardAbortRef.current === controller) {
            forwardAbortRef.current = null;
            forwardSliceInFlightRef.current = false;
            setIsLoadingHistory(false);
          }
          onSettled?.();
        });
    },
    [
      abortForwardSlice,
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
    ],
  );

  return {
    loadNewerBars,
    prepareReturnToLatest,
    resetWalkForward,
    returnToLatest,
  };
}
