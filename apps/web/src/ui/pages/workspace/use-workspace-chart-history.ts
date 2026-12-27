import { useCallback, useEffect, useRef } from "react";

import { useChartHistoryLoad } from "./use-chart-history-load";
import type { WorkspaceChartStore } from "./use-workspace-chart-store";
import type { MarketTimeframe } from "./constants";

export function useWorkspaceChartHistory({
  store,
  isActive,
  selectedSymbolId,
  timeframe,
}: {
  store: WorkspaceChartStore;
  isActive: boolean;
  selectedSymbolId: string;
  timeframe: MarketTimeframe;
}) {
  const {
    oldestPointRef,
    viewportAtLatestRef,
    trimmedRightEdgeRef,
    markTrimmedRightEdge,
    warmupBarsRef,
    chartFailureKindRef,
    setChart,
    setIsLoadingHistory,
    setReachedLibraryStart,
    setChartRefreshMessage,
    sizedWarmupRef,
    setHistoryUnlockToken,
  } = store;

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
  }, [resetExhaustedHistory, setHistoryUnlockToken, setReachedLibraryStart, sizedWarmupRef]);

  const wasInactiveRef = useRef(!isActive);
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

  return { abortHistoryRequest, cancelHistoryRequest, loadOlderBatch, loadOlderBars, resetExhaustedHistory };
}
