import { dispose, init, type Chart, type KLineData } from "klinecharts";
import type { Dispatch, MutableRefObject, SetStateAction } from "react";

import { formatCandleCountdown } from "./chart-axis-scale";
import { registerProphexOverlays } from "./chart-overlay-definitions";
import { createChartDataLoader, createRightEdgeSync, type OlderBarsLoader } from "./chart-engine-bridge";
import { scheduleRightMarginToWidth } from "./chart-right-margin";
import {
  CANDLE_BAR_STYLES,
  CANDLE_TEXT_STYLES,
  CHART_AXIS_STYLES,
  INDICATOR_STYLES,
  INDICATOR_TEXT_STYLES,
} from "./chart-panel-styles";
import { registerProphexIndicators } from "./indicator-registry";

interface KlineChartMountArgs {
  element: HTMLDivElement;
  chartRef: MutableRefObject<Chart | null>;
  barListenersRef: MutableRefObject<Set<(bar: KLineData) => void>>;
  overlaySignaturesRef: MutableRefObject<Map<string, string>>;
  hasNewerBarsRef: MutableRefObject<boolean>;
  hasTrimmedRightEdgeRef: MutableRefObject<boolean>;
  lastAtLatestRef: MutableRefObject<boolean | null>;
  lastVisibleRangeRef: MutableRefObject<{ from: number; to: number } | null>;
  loadNewerBarsRef: MutableRefObject<((onSettled?: () => void) => void) | undefined>;
  rightEdgeLoadPendingRef: MutableRefObject<boolean>;
  viewportFollowingRef: MutableRefObject<((atLatest: boolean) => void) | undefined>;
  localeRef: MutableRefObject<{ language: string; timezone: string }>;
  timeframeRef: MutableRefObject<string>;
  rightMarginPercentRef: MutableRefObject<number>;
  dataRef: MutableRefObject<KLineData[]>;
  engineExtraBarsRef: MutableRefObject<number>;
  forwardPrependedRef: MutableRefObject<boolean>;
  loadOlderBarsRef: MutableRefObject<OlderBarsLoader | undefined>;
  returnToLatestRef: MutableRefObject<boolean>;
  barFrameRef: MutableRefObject<number | null>;
  viewFrameRef: MutableRefObject<number | null>;
  pendingBarsRef: MutableRefObject<KLineData[]>;
  lastResizeSizeRef: MutableRefObject<{ width: number; height: number } | null>;
  contextRef: MutableRefObject<string>;
  setChartVersion: Dispatch<SetStateAction<number>>;
}

export function mountKlineChart(args: KlineChartMountArgs): () => void {
  const {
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
  } = args;
  const barListeners = barListenersRef.current;
  const overlaySignatures = overlaySignaturesRef.current;
  let chart: Chart | null = null;
  let disposed = false;
  let resizeFrame: number | null = null;
  const syncRightEdge = createRightEdgeSync({
    getChart: () => chart,
    hasNewerBarsRef,
    hasTrimmedRightEdgeRef,
    isDisposed: () => disposed,
    lastAtLatestRef,
    lastVisibleRangeRef,
    loadNewerBarsRef,
    rightEdgeLoadPendingRef,
    viewportFollowingRef,
  });
  const syncCanvas = () => {
    if (resizeFrame !== null) return;
    resizeFrame = window.requestAnimationFrame(() => {
      resizeFrame = null;
      const width = element.clientWidth;
      const height = element.clientHeight;
      if (disposed || width <= 0 || height <= 0) return;
      const previousSize = lastResizeSizeRef.current;
      if (chart !== null && previousSize?.width === width && previousSize.height === height) return;
      lastResizeSizeRef.current = { width, height };
      if (chart === null) {
        registerProphexOverlays();
        registerProphexIndicators();
        chart = init(element, { locale: localeRef.current.language, timezone: localeRef.current.timezone });
        if (!chart) return;
        chartRef.current = chart;
        chart.setStyles({
          candle: { bar: CANDLE_BAR_STYLES, ...CANDLE_TEXT_STYLES },
          indicator: { ...INDICATOR_STYLES, ...INDICATOR_TEXT_STYLES },
          ...CHART_AXIS_STYLES,
        });
        if (typeof chart.setFormatter === "function") {
          chart.setFormatter({
            formatExtendText: ({ type, data }) =>
              type === "last_price" ? formatCandleCountdown(data.timestamp, timeframeRef.current) : "",
          });
        }
        overlaySignatures.clear();
        chart.setDataLoader(
          createChartDataLoader({
            barListenersRef,
            dataRef,
            engineExtraBarsRef,
            forwardPrependedRef,
            hasTrimmedRightEdgeRef,
            isDisposed: () => disposed,
            loadNewerBarsRef,
            loadOlderBarsRef,
            returnToLatestRef,
          }),
        );
        chart.subscribeAction("onScroll", syncRightEdge);
        const initialRange = chart.getVisibleRange();
        lastVisibleRangeRef.current = { from: initialRange.from, to: initialRange.to };
        setChartVersion((version) => version + 1);
        return;
      }
      const chartSize = chart.getSize();
      if (chartSize === null || chartSize.width !== width || chartSize.height !== height) {
        chart.resize();
        scheduleRightMarginToWidth(chart, rightMarginPercentRef.current, () => disposed);
      }
    });
  };
  const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(syncCanvas);
  observer?.observe(element);
  if (!observer) window.addEventListener("resize", syncCanvas);
  syncCanvas();
  return () => {
    disposed = true;
    observer?.disconnect();
    if (!observer) window.removeEventListener("resize", syncCanvas);
    if (resizeFrame !== null) window.cancelAnimationFrame(resizeFrame);
    if (barFrameRef.current !== null) window.cancelAnimationFrame(barFrameRef.current);
    if (viewFrameRef.current !== null) window.cancelAnimationFrame(viewFrameRef.current);
    barFrameRef.current = null;
    viewFrameRef.current = null;
    pendingBarsRef.current = [];
    barListeners.clear();
    overlaySignatures.clear();
    contextRef.current = "";
    if (chart) {
      chart.unsubscribeAction("onScroll", syncRightEdge);
      dispose(chart);
    }
    if (chartRef.current === chart) chartRef.current = null;
  };
}
