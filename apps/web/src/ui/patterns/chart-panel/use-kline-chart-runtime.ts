import { dispose, init, type Chart, type KLineData } from "klinecharts";
import { useEffect, useRef, useState } from "react";

import { createLogger } from "@/ui/lib/logger";

import { applyYAxisMode, formatCandleCountdown } from "./chart-axis-scale";
import { classifyTailUpdate, planViewportRestore } from "./chart-data-restore";
import { registerProphexOverlays } from "./chart-overlay-definitions";
import { createChartDataLoader, createRightEdgeSync } from "./chart-engine-bridge";
import { viewportIsAtLatest } from "./chart-follow-gate";
import { DEFAULT_BAR_SPACE } from "./chart-layers-hidden";
import {
  DEFAULT_RIGHT_MARGIN_PERCENT,
  applyRightMargin,
  applyRightOffset,
  scheduleRightMarginToWidth,
} from "./chart-right-margin";
import { useChartIndicatorSync } from "./use-chart-indicator-sync";
import { useChartRightMargin } from "./use-chart-right-margin";
import {
  CANDLE_BAR_STYLES,
  CANDLE_TEXT_STYLES,
  CHART_AXIS_STYLES,
  INDICATOR_STYLES,
  INDICATOR_TEXT_STYLES,
} from "./chart-panel-styles";
import { enqueueRealtimeBar, isRealtimeContinuation, sameTimestamps } from "./chart-panel-runtime";
import { registerProphexIndicators } from "./indicator-registry";
import { toKLinePeriod } from "./chart-utils";
import type { KlineChartRuntime, RuntimeOptions } from "./kline-chart-runtime-types";

const chartLogger = createLogger("chart-panel");

/** 只在最前面新增了 K 线（历史前插）：最旧变早且末尾未变新。 */
function isFrontPrepend(previous: KLineData[], next: KLineData[]) {
  if (!previous.length || !next.length) return false;
  const firstPrevious = previous[0]?.timestamp;
  const firstNext = next[0]?.timestamp;
  if (firstPrevious === undefined || firstNext === undefined || firstNext >= firstPrevious) return false;
  const lastPrevious = previous[previous.length - 1]?.timestamp;
  const lastNext = next[next.length - 1]?.timestamp;
  return lastPrevious !== undefined && lastNext !== undefined && lastNext <= lastPrevious;
}

export function useKlineChartRuntime({
  dataPricePrecision,
  dataVolumePrecision = 2,
  hasNewerBars = false,
  hasTrimmedRightEdge = false,
  barSpace = DEFAULT_BAR_SPACE,
  onBarSpaceChange,
  yAxisMode = "normal",
  onIndicatorPaneHeightChange,
  instances,
  isActive,
  klineData,
  language,
  loadNewerBars,
  loadOlderBars,
  onViewportFollowingChange,
  returnToLatestToken = 0,
  historyUnlockToken = 0,
  rightMarginPercent = DEFAULT_RIGHT_MARGIN_PERCENT,
  onRightMarginChange,
  symbol,
  timeframe,
  timezone,
}: RuntimeOptions): KlineChartRuntime {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<Chart | null>(null);
  const dataRef = useRef<KLineData[]>([]);
  const loadOlderBarsRef = useRef(loadOlderBars);
  loadOlderBarsRef.current = loadOlderBars;
  const loadNewerBarsRef = useRef(loadNewerBars);
  loadNewerBarsRef.current = loadNewerBars;
  const hasNewerBarsRef = useRef(false);
  hasNewerBarsRef.current = hasNewerBars;
  const hasTrimmedRightEdgeRef = useRef(false);
  hasTrimmedRightEdgeRef.current = hasTrimmedRightEdge;
  const barSpaceRef = useRef(barSpace);
  barSpaceRef.current = barSpace;
  const timeframeRef = useRef(timeframe);
  timeframeRef.current = timeframe;
  const viewportFollowingRef = useRef(onViewportFollowingChange);
  viewportFollowingRef.current = onViewportFollowingChange;
  const lastAtLatestRef = useRef<boolean | null>(null);
  const rightEdgeLoadPendingRef = useRef(false);
  const lastVisibleRangeRef = useRef<{ from: number; to: number } | null>(null);
  const forwardPrependedRef = useRef(false);
  const engineExtraBarsRef = useRef(0);
  const returnToLatestRef = useRef(false);
  const returnRequestedRef = useRef(false);
  const contextRef = useRef("");
  const precisionRef = useRef({ context: "", price: 2, volume: 2 });
  const localeRef = useRef({ language, timezone });
  localeRef.current = { language, timezone };
  const barListenersRef = useRef(new Set<(bar: KLineData) => void>());
  const pendingBarsRef = useRef<KLineData[]>([]);
  const barFrameRef = useRef<number | null>(null);
  const viewFrameRef = useRef<number | null>(null);
  const lastResizeSizeRef = useRef<{ width: number; height: number } | null>(null);
  const wasHiddenRef = useRef(!isActive);
  const overlaySignaturesRef = useRef(new Map<string, string>());
  const streamMetricsRef = useRef({ appliedBars: 0, elapsedMs: 0, windowStartedAt: performance.now() });
  const [chartVersion, setChartVersion] = useState(0);
  const [pricePrecision, setPricePrecision] = useState(dataPricePrecision);
  const rightMarginPercentRef = useChartRightMargin({
    chartRef,
    chartVersion,
    percent: rightMarginPercent,
    onChange: onRightMarginChange,
    onBarSpaceChange,
  });
  const indicatorError = useChartIndicatorSync({
    chartRef,
    chartVersion,
    instances,
    pricePrecision,
    onIndicatorPaneHeightChange,
  });

  useEffect(() => {
    localeRef.current = { language, timezone };
    const chart = chartRef.current;
    if (!chart) return;
    if (typeof chart.setLocale === "function") chart.setLocale(language);
    if (typeof chart.setTimezone === "function") chart.setTimezone(timezone);
  }, [chartVersion, language, timezone]);

  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    applyYAxisMode(chart, yAxisMode);
  }, [chartVersion, yAxisMode]);

  useEffect(() => {
    const element = containerRef.current;
    if (!element) return;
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
  }, [rightMarginPercentRef]);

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
  }, [chartVersion, isActive, rightMarginPercentRef]);

  useEffect(() => {
    const chart = chartRef.current;
    const previous = dataRef.current;
    dataRef.current = klineData;
    if (!chart) return;
    const context = `${symbol}:${timeframe}`;
    if (contextRef.current !== context) {
      contextRef.current = context;
      rightEdgeLoadPendingRef.current = false;
      if (barFrameRef.current !== null) window.cancelAnimationFrame(barFrameRef.current);
      barFrameRef.current = null;
      pendingBarsRef.current = [];
      precisionRef.current = { context, price: dataPricePrecision, volume: dataVolumePrecision };
      if (pricePrecision !== dataPricePrecision) setPricePrecision(dataPricePrecision);
      chart.setSymbol({ ticker: symbol, pricePrecision: dataPricePrecision, volumePrecision: dataVolumePrecision });
      chart.setPeriod(toKLinePeriod(timeframe));
      chart.setStyles({
        candle: { tooltip: { title: { template: `${symbol} · ${timeframe}` } } },
      });
      chart.setBarSpace(barSpaceRef.current);
      applyRightMargin(chart, rightMarginPercentRef.current);
      chart.resetData();
      if (viewFrameRef.current !== null) window.cancelAnimationFrame(viewFrameRef.current);
      viewFrameRef.current = window.requestAnimationFrame(() => {
        viewFrameRef.current = null;
        chart.resize();
        applyRightMargin(chart, rightMarginPercentRef.current);
        chart.scrollToRealTime();
        if (lastAtLatestRef.current !== true) {
          lastAtLatestRef.current = true;
          viewportFollowingRef.current?.(true);
        }
      });
      return;
    }
    const known = precisionRef.current;
    if (known.context === context && (dataPricePrecision > known.price || dataVolumePrecision !== known.volume)) {
      const nextPrice = Math.max(known.price, dataPricePrecision);
      precisionRef.current = { context, price: nextPrice, volume: dataVolumePrecision };
      if (pricePrecision !== nextPrice) setPricePrecision(nextPrice);
      chart.setSymbol({ ticker: symbol, pricePrecision: nextPrice, volumePrecision: dataVolumePrecision });
    }
    const stillBrowsing =
      !sameTimestamps(previous, klineData) && (klineData.at(-1)?.timestamp ?? 0) <= (previous.at(-1)?.timestamp ?? 0);
    if (returnRequestedRef.current) returnToLatestRef.current = true;
    if (stillBrowsing && !returnRequestedRef.current) returnToLatestRef.current = false;
    if (returnToLatestRef.current) {
      returnToLatestRef.current = false;
      const newest = klineData.at(-1)?.timestamp;
      const previousNewest = previous.at(-1)?.timestamp;
      if (
        newest !== undefined &&
        previousNewest !== undefined &&
        newest >= previousNewest &&
        !isFrontPrepend(previous, klineData)
      ) {
        returnRequestedRef.current = false;
        engineExtraBarsRef.current = 0;
        applyRightMargin(chart, rightMarginPercentRef.current);
        chart.resetData();
        if (klineData.length > 0) chart.scrollToRealTime();
        if (lastAtLatestRef.current !== true) {
          lastAtLatestRef.current = true;
          viewportFollowingRef.current?.(true);
        }
        return;
      }
    }
    const recordStreamApply = (elapsedMs: number) => {
      const metrics = streamMetricsRef.current;
      metrics.appliedBars += 1;
      metrics.elapsedMs += elapsedMs;
      if (performance.now() - metrics.windowStartedAt < 5_000) return;
      chartLogger.debug("stream frame metrics", {
        applied_bars: metrics.appliedBars,
        average_apply_ms: metrics.appliedBars ? Number((metrics.elapsedMs / metrics.appliedBars).toFixed(2)) : 0,
      });
      streamMetricsRef.current = { appliedBars: 0, elapsedMs: 0, windowStartedAt: performance.now() };
    };
    if (isRealtimeContinuation(previous, klineData)) {
      const bar = klineData.at(-1);
      if (bar) enqueueRealtimeBar(bar, pendingBarsRef, barFrameRef, barListenersRef, recordStreamApply);
      return;
    }
    const fromForwardLoad = forwardPrependedRef.current && isFrontPrepend(previous, klineData);
    forwardPrependedRef.current = false;
    const engineOvershot = fromForwardLoad && engineExtraBarsRef.current > klineData.length;
    if (fromForwardLoad && !engineOvershot) return;
    const tail = classifyTailUpdate(previous, klineData);
    const shedRebuild = tail !== null && engineExtraBarsRef.current + tail.droppedFront > klineData.length;
    if (tail !== null && !shedRebuild) {
      engineExtraBarsRef.current += tail.droppedFront;
      for (const bar of tail.bars) {
        enqueueRealtimeBar(bar, pendingBarsRef, barFrameRef, barListenersRef, recordStreamApply);
      }
    } else if (!sameTimestamps(previous, klineData)) {
      engineExtraBarsRef.current = 0;
      const range = chart.getVisibleRange();
      const wasAtLatest =
        !hasTrimmedRightEdgeRef.current &&
        (lastAtLatestRef.current ?? viewportIsAtLatest(range, chart.getDataList().length));
      const rightOffsetBeforeReset = wasAtLatest ? chart.getOffsetRightDistance() : null;
      const plan = planViewportRestore({
        previousEmpty: previous.length === 0,
        wasAtLatest,
        anchorTimestamp: wasAtLatest ? undefined : chart.getDataList()[Math.max(0, range.to - 1)]?.timestamp,
        bars: klineData,
      });
      chart.resetData();
      if (plan.kind === "realtime") {
        applyRightMargin(chart, rightMarginPercentRef.current);
        chart.scrollToRealTime();
      } else if (plan.kind === "index") {
        chart.scrollToDataIndex(plan.index);
      } else if (rightOffsetBeforeReset !== null) {
        applyRightOffset(chart, rightOffsetBeforeReset);
      }
    }
    const advancedRightEdge =
      (hasNewerBars || hasTrimmedRightEdge) && (klineData.at(-1)?.timestamp ?? 0) > (previous.at(-1)?.timestamp ?? 0);
    if ((!hasNewerBars && !hasTrimmedRightEdge) || advancedRightEdge) {
      rightEdgeLoadPendingRef.current = false;
    }
  }, [
    chartVersion,
    dataPricePrecision,
    dataVolumePrecision,
    hasNewerBars,
    hasTrimmedRightEdge,
    klineData,
    pricePrecision,
    symbol,
    timeframe,
    rightMarginPercentRef,
  ]);

  useEffect(() => {
    if (returnToLatestToken === 0) return;
    returnRequestedRef.current = true;
    loadNewerBarsRef.current?.();
  }, [returnToLatestToken]);

  useEffect(() => {
    if (historyUnlockToken === 0) return;
    const chart = chartRef.current;
    if (!chart || dataRef.current.length === 0) return;
    const range = chart.getVisibleRange();
    const wasAtLatest =
      !hasTrimmedRightEdgeRef.current &&
      (lastAtLatestRef.current ?? viewportIsAtLatest(range, chart.getDataList().length));
    const rightOffset = wasAtLatest ? chart.getOffsetRightDistance() : null;
    const anchorTimestamp = wasAtLatest ? undefined : chart.getDataList()[Math.max(0, range.to - 1)]?.timestamp;
    const plan = planViewportRestore({
      previousEmpty: false,
      wasAtLatest,
      anchorTimestamp,
      bars: dataRef.current,
    });
    engineExtraBarsRef.current = 0;
    chart.resetData();
    if (plan.kind === "index") chart.scrollToDataIndex(plan.index);
    else if (rightOffset !== null) applyRightOffset(chart, rightOffset);
  }, [historyUnlockToken]);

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
  }, [rightMarginPercentRef]);

  return {
    barListenersRef,
    chartRef,
    chartVersion,
    containerRef,
    indicatorError,
    overlaySignaturesRef,
  };
}
