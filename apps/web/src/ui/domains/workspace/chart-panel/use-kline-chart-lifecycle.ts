import { useEffect, type MutableRefObject } from "react";

import { applyYAxisMode } from "./chart-axis-scale";
import type { ChartYAxisMode } from "./chart-layers-hidden";
import { scheduleRightMarginToWidth } from "./chart-right-margin";
import { restoreChartAfterHistoryUnlock } from "./kline-chart-data-sync";
import { mountKlineChart } from "./kline-chart-engine";
import type { KlineChartState } from "./use-kline-chart-refs";

export function useKlineChartLifecycle({
  state,
  rightMarginPercentRef,
  language,
  timezone,
  yAxisMode,
  isActive,
  historyUnlockToken,
}: {
  state: KlineChartState;
  rightMarginPercentRef: MutableRefObject<number>;
  language: string;
  timezone: string;
  yAxisMode: ChartYAxisMode;
  isActive: boolean;
  historyUnlockToken: number;
}) {
  const {
    containerRef,
    chartRef,
    dataRef,
    loadOlderBarsRef,
    loadNewerBarsRef,
    hasNewerBarsRef,
    hasTrimmedRightEdgeRef,
    timeframeRef,
    viewportFollowingRef,
    lastAtLatestRef,
    rightEdgeLoadPendingRef,
    lastVisibleRangeRef,
    forwardPrependedRef,
    engineExtraBarsRef,
    returnToLatestRef,
    contextRef,
    localeRef,
    barListenersRef,
    pendingBarsRef,
    barFrameRef,
    viewFrameRef,
    lastResizeSizeRef,
    wasHiddenRef,
    overlaySignaturesRef,
    chartVersion,
    setChartVersion,
  } = state;

  useEffect(() => {
    localeRef.current = { language, timezone };
    const chart = chartRef.current;
    if (!chart) return;
    if (typeof chart.setLocale === "function") chart.setLocale(language);
    if (typeof chart.setTimezone === "function") chart.setTimezone(timezone);
  }, [chartRef, chartVersion, language, localeRef, timezone]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    applyYAxisMode(chart, yAxisMode);
  }, [chartRef, chartVersion, yAxisMode]);

  useEffect(() => {
    const element = containerRef.current;
    if (!element) return;
    return mountKlineChart({
      element,
      chartRef,
      barListenersRef,
      overlaySignaturesRef,
      hasNewerBarsRef,
      hasTrimmedRightEdgeRef,
      lastAtLatestRef,
      lastVisibleRangeRef,
      loadNewerBarsRef,
      rightEdgeLoadPendingRef,
      viewportFollowingRef,
      localeRef,
      timeframeRef,
      rightMarginPercentRef,
      dataRef,
      engineExtraBarsRef,
      forwardPrependedRef,
      loadOlderBarsRef,
      returnToLatestRef,
      barFrameRef,
      viewFrameRef,
      pendingBarsRef,
      lastResizeSizeRef,
      contextRef,
      setChartVersion,
    });
  }, [
    barFrameRef,
    barListenersRef,
    chartRef,
    containerRef,
    contextRef,
    dataRef,
    engineExtraBarsRef,
    forwardPrependedRef,
    hasNewerBarsRef,
    hasTrimmedRightEdgeRef,
    lastAtLatestRef,
    lastResizeSizeRef,
    lastVisibleRangeRef,
    loadNewerBarsRef,
    loadOlderBarsRef,
    localeRef,
    overlaySignaturesRef,
    pendingBarsRef,
    returnToLatestRef,
    rightEdgeLoadPendingRef,
    rightMarginPercentRef,
    setChartVersion,
    timeframeRef,
    viewFrameRef,
    viewportFollowingRef,
  ]);

  useEffect(() => {
    if (!isActive) {
      wasHiddenRef.current = true;
      return;
    }
    const chart = chartRef.current;
    const element = containerRef.current;
    if (!chart || !element || !wasHiddenRef.current) return;
    const frame = window.requestAnimationFrame(() => {
      if (element.clientWidth <= 0 || element.clientHeight <= 0) return;
      wasHiddenRef.current = false;
      lastResizeSizeRef.current = { width: element.clientWidth, height: element.clientHeight };
      chart.resize();
      scheduleRightMarginToWidth(chart, rightMarginPercentRef.current, () => chartRef.current !== chart);
    });
    return () => window.cancelAnimationFrame(frame);
  }, [chartRef, chartVersion, containerRef, isActive, lastResizeSizeRef, rightMarginPercentRef, wasHiddenRef]);

  useEffect(() => {
    if (historyUnlockToken === 0) return;
    const chart = chartRef.current;
    if (!chart || dataRef.current.length === 0) return;
    restoreChartAfterHistoryUnlock(chart, {
      hasTrimmedRightEdgeRef,
      lastAtLatestRef,
      dataRef,
      engineExtraBarsRef,
    });
  }, [chartRef, dataRef, engineExtraBarsRef, hasTrimmedRightEdgeRef, historyUnlockToken, lastAtLatestRef]);

  useEffect(() => {
    if (typeof document === "undefined" || !document.fonts) return;
    let cancelled = false;
    void document.fonts.ready.then(() => {
      if (cancelled) return;
      const chart = chartRef.current;
      if (!chart) return;
      chart.resize();
      scheduleRightMarginToWidth(chart, rightMarginPercentRef.current, () => cancelled || chartRef.current !== chart);
    });
    return () => {
      cancelled = true;
    };
  }, [chartRef, rightMarginPercentRef]);
}
