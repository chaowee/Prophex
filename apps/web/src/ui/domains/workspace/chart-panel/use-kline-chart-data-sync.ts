import { useEffect, type MutableRefObject } from "react";
import type { KLineData } from "klinecharts";

import { syncKlineChartData } from "./kline-chart-data-sync";
import type { KlineChartState } from "./use-kline-chart-refs";

export function useKlineChartDataSync({
  state,
  rightMarginPercentRef,
  dataPricePrecision,
  dataVolumePrecision,
  hasNewerBars,
  hasTrimmedRightEdge,
  klineData,
  symbol,
  timeframe,
  returnToLatestToken,
}: {
  state: KlineChartState;
  rightMarginPercentRef: MutableRefObject<number>;
  dataPricePrecision: number;
  dataVolumePrecision: number;
  hasNewerBars: boolean;
  hasTrimmedRightEdge: boolean;
  klineData: KLineData[];
  symbol: string;
  timeframe: string;
  returnToLatestToken: number;
}) {
  const {
    chartRef,
    chartVersion,
    dataRef,
    contextRef,
    precisionRef,
    rightEdgeLoadPendingRef,
    barFrameRef,
    pendingBarsRef,
    viewFrameRef,
    lastAtLatestRef,
    viewportFollowingRef,
    engineExtraBarsRef,
    forwardPrependedRef,
    returnToLatestRef,
    returnRequestedRef,
    hasTrimmedRightEdgeRef,
    hasNewerBarsRef,
    streamMetricsRef,
    barListenersRef,
    barSpaceRef,
    loadNewerBarsRef,
    pricePrecision,
    setPricePrecision,
  } = state;

  useEffect(() => {
    syncKlineChartData({
      chart: chartRef.current,
      klineData,
      symbol,
      timeframe,
      dataPricePrecision,
      dataVolumePrecision,
      pricePrecision,
      setPricePrecision,
      hasNewerBars,
      hasTrimmedRightEdge,
      rightMarginPercentRef,
      refs: {
        dataRef,
        contextRef,
        precisionRef,
        rightEdgeLoadPendingRef,
        barFrameRef,
        pendingBarsRef,
        viewFrameRef,
        lastAtLatestRef,
        viewportFollowingRef,
        engineExtraBarsRef,
        forwardPrependedRef,
        returnToLatestRef,
        returnRequestedRef,
        hasTrimmedRightEdgeRef,
        hasNewerBarsRef,
        streamMetricsRef,
        barListenersRef,
        barSpaceRef,
      },
    });
  }, [
    barFrameRef,
    barListenersRef,
    barSpaceRef,
    chartRef,
    chartVersion,
    contextRef,
    dataPricePrecision,
    dataVolumePrecision,
    dataRef,
    engineExtraBarsRef,
    forwardPrependedRef,
    hasNewerBars,
    hasNewerBarsRef,
    hasTrimmedRightEdge,
    hasTrimmedRightEdgeRef,
    klineData,
    lastAtLatestRef,
    pendingBarsRef,
    precisionRef,
    pricePrecision,
    returnRequestedRef,
    returnToLatestRef,
    rightEdgeLoadPendingRef,
    rightMarginPercentRef,
    setPricePrecision,
    streamMetricsRef,
    symbol,
    timeframe,
    viewFrameRef,
    viewportFollowingRef,
  ]);

  useEffect(() => {
    if (returnToLatestToken === 0) return;
    returnRequestedRef.current = true;
    loadNewerBarsRef.current?.();
  }, [loadNewerBarsRef, returnRequestedRef, returnToLatestToken]);
}
