import type { Chart, KLineData } from "klinecharts";
import type { Dispatch, MutableRefObject, SetStateAction } from "react";

import { createLogger } from "@/ui/lib/logger";

import { classifyTailUpdate, planViewportRestore } from "./chart-data-restore";
import { viewportIsAtLatest } from "./chart-follow-gate";
import { applyRightMargin, applyRightOffset } from "./chart-right-margin";
import { enqueueRealtimeBar, isRealtimeContinuation, sameTimestamps } from "./chart-panel-runtime";
import { toKLinePeriod } from "./chart-utils";
import type { KlineChartState } from "./use-kline-chart-refs";

type KlineDataSyncRefs = Pick<
  KlineChartState,
  | "dataRef"
  | "contextRef"
  | "precisionRef"
  | "rightEdgeLoadPendingRef"
  | "barFrameRef"
  | "pendingBarsRef"
  | "viewFrameRef"
  | "lastAtLatestRef"
  | "viewportFollowingRef"
  | "engineExtraBarsRef"
  | "forwardPrependedRef"
  | "returnToLatestRef"
  | "returnRequestedRef"
  | "hasTrimmedRightEdgeRef"
  | "hasNewerBarsRef"
  | "streamMetricsRef"
  | "barListenersRef"
  | "barSpaceRef"
>;

const chartLogger = createLogger("chart-panel");

interface KlineSyncContext {
  chart: Chart;
  previous: KLineData[];
  klineData: KLineData[];
  context: string;
  symbol: string;
  timeframe: string;
  dataPricePrecision: number;
  dataVolumePrecision: number;
  pricePrecision: number;
  setPricePrecision: Dispatch<SetStateAction<number>>;
  hasNewerBars: boolean;
  hasTrimmedRightEdge: boolean;
  rightMarginPercentRef: MutableRefObject<number>;
}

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

function resetChartForContextSwitch(params: KlineSyncContext, refs: KlineDataSyncRefs): boolean {
  const {
    chart,
    context,
    symbol,
    timeframe,
    dataPricePrecision,
    dataVolumePrecision,
    pricePrecision,
    setPricePrecision,
    rightMarginPercentRef,
  } = params;
  if (refs.contextRef.current === context) return false;
  refs.contextRef.current = context;
  refs.rightEdgeLoadPendingRef.current = false;
  if (refs.barFrameRef.current !== null) window.cancelAnimationFrame(refs.barFrameRef.current);
  refs.barFrameRef.current = null;
  refs.pendingBarsRef.current = [];
  refs.precisionRef.current = { context, price: dataPricePrecision, volume: dataVolumePrecision };
  if (pricePrecision !== dataPricePrecision) setPricePrecision(dataPricePrecision);
  chart.setSymbol({ ticker: symbol, pricePrecision: dataPricePrecision, volumePrecision: dataVolumePrecision });
  chart.setPeriod(toKLinePeriod(timeframe));
  chart.setStyles({
    candle: { tooltip: { title: { template: `${symbol} · ${timeframe}` } } },
  });
  chart.setBarSpace(refs.barSpaceRef.current);
  applyRightMargin(chart, rightMarginPercentRef.current);
  chart.resetData();
  if (refs.viewFrameRef.current !== null) window.cancelAnimationFrame(refs.viewFrameRef.current);
  refs.viewFrameRef.current = window.requestAnimationFrame(() => {
    refs.viewFrameRef.current = null;
    chart.resize();
    applyRightMargin(chart, rightMarginPercentRef.current);
    chart.scrollToRealTime();
    if (refs.lastAtLatestRef.current !== true) {
      refs.lastAtLatestRef.current = true;
      refs.viewportFollowingRef.current?.(true);
    }
  });
  return true;
}

function applyPrecisionUpgrade(params: KlineSyncContext, refs: KlineDataSyncRefs): void {
  const { chart, context, symbol, dataPricePrecision, dataVolumePrecision, pricePrecision, setPricePrecision } = params;
  const known = refs.precisionRef.current;
  if (known.context === context && (dataPricePrecision > known.price || dataVolumePrecision !== known.volume)) {
    const nextPrice = Math.max(known.price, dataPricePrecision);
    refs.precisionRef.current = { context, price: nextPrice, volume: dataVolumePrecision };
    if (pricePrecision !== nextPrice) setPricePrecision(nextPrice);
    chart.setSymbol({ ticker: symbol, pricePrecision: nextPrice, volumePrecision: dataVolumePrecision });
  }
}

function updateReturnToLatestFlags(params: KlineSyncContext, refs: KlineDataSyncRefs): void {
  const { previous, klineData } = params;
  const stillBrowsing =
    !sameTimestamps(previous, klineData) && (klineData.at(-1)?.timestamp ?? 0) <= (previous.at(-1)?.timestamp ?? 0);
  if (refs.returnRequestedRef.current) refs.returnToLatestRef.current = true;
  if (stillBrowsing && !refs.returnRequestedRef.current) refs.returnToLatestRef.current = false;
}

function applyReturnToLatestReset(params: KlineSyncContext, refs: KlineDataSyncRefs): boolean {
  const { chart, previous, klineData, rightMarginPercentRef } = params;
  if (!refs.returnToLatestRef.current) return false;
  refs.returnToLatestRef.current = false;
  const newest = klineData.at(-1)?.timestamp;
  const previousNewest = previous.at(-1)?.timestamp;
  if (
    newest !== undefined &&
    previousNewest !== undefined &&
    newest >= previousNewest &&
    !isFrontPrepend(previous, klineData)
  ) {
    refs.returnRequestedRef.current = false;
    refs.engineExtraBarsRef.current = 0;
    applyRightMargin(chart, rightMarginPercentRef.current);
    chart.resetData();
    if (klineData.length > 0) chart.scrollToRealTime();
    if (refs.lastAtLatestRef.current !== true) {
      refs.lastAtLatestRef.current = true;
      refs.viewportFollowingRef.current?.(true);
    }
    return true;
  }
  return false;
}

function applyTailDeltaOrRebuild(
  params: KlineSyncContext,
  refs: KlineDataSyncRefs,
  recordStreamApply: (elapsedMs: number) => void,
): void {
  const { chart, previous, klineData, rightMarginPercentRef } = params;
  const tail = classifyTailUpdate(previous, klineData);
  const shedRebuild = tail !== null && refs.engineExtraBarsRef.current + tail.droppedFront > klineData.length;
  if (tail !== null && !shedRebuild) {
    refs.engineExtraBarsRef.current += tail.droppedFront;
    for (const bar of tail.bars) {
      enqueueRealtimeBar(bar, refs.pendingBarsRef, refs.barFrameRef, refs.barListenersRef, recordStreamApply);
    }
    return;
  }
  if (sameTimestamps(previous, klineData)) return;
  refs.engineExtraBarsRef.current = 0;
  const range = chart.getVisibleRange();
  const wasAtLatest =
    !refs.hasTrimmedRightEdgeRef.current &&
    (refs.lastAtLatestRef.current ?? viewportIsAtLatest(range, chart.getDataList().length));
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

function updateRightEdgeLoadPending(params: KlineSyncContext, refs: KlineDataSyncRefs): void {
  const { previous, klineData, hasNewerBars, hasTrimmedRightEdge } = params;
  const advancedRightEdge =
    (hasNewerBars || hasTrimmedRightEdge) && (klineData.at(-1)?.timestamp ?? 0) > (previous.at(-1)?.timestamp ?? 0);
  if ((!hasNewerBars && !hasTrimmedRightEdge) || advancedRightEdge) {
    refs.rightEdgeLoadPendingRef.current = false;
  }
}

function applyChartTailUpdate(params: KlineSyncContext, refs: KlineDataSyncRefs): void {
  const { previous, klineData } = params;
  const recordStreamApply = (elapsedMs: number) => {
    const metrics = refs.streamMetricsRef.current;
    metrics.appliedBars += 1;
    metrics.elapsedMs += elapsedMs;
    if (performance.now() - metrics.windowStartedAt < 5_000) return;
    chartLogger.debug("stream frame metrics", {
      applied_bars: metrics.appliedBars,
      average_apply_ms: metrics.appliedBars ? Number((metrics.elapsedMs / metrics.appliedBars).toFixed(2)) : 0,
    });
    refs.streamMetricsRef.current = { appliedBars: 0, elapsedMs: 0, windowStartedAt: performance.now() };
  };
  if (isRealtimeContinuation(previous, klineData)) {
    const bar = klineData.at(-1);
    if (bar) enqueueRealtimeBar(bar, refs.pendingBarsRef, refs.barFrameRef, refs.barListenersRef, recordStreamApply);
    return;
  }
  const fromForwardLoad = refs.forwardPrependedRef.current && isFrontPrepend(previous, klineData);
  refs.forwardPrependedRef.current = false;
  const engineOvershot = fromForwardLoad && refs.engineExtraBarsRef.current > klineData.length;
  if (fromForwardLoad && !engineOvershot) return;
  applyTailDeltaOrRebuild(params, refs, recordStreamApply);
  updateRightEdgeLoadPending(params, refs);
}

export function syncKlineChartData(args: {
  chart: Chart | null;
  klineData: KLineData[];
  symbol: string;
  timeframe: string;
  dataPricePrecision: number;
  dataVolumePrecision: number;
  pricePrecision: number;
  setPricePrecision: Dispatch<SetStateAction<number>>;
  hasNewerBars: boolean;
  hasTrimmedRightEdge: boolean;
  rightMarginPercentRef: MutableRefObject<number>;
  refs: KlineDataSyncRefs;
}): void {
  const { chart, refs } = args;
  const previous = refs.dataRef.current;
  refs.dataRef.current = args.klineData;
  if (!chart) return;
  const context = `${args.symbol}:${args.timeframe}`;
  const params: KlineSyncContext = {
    chart,
    previous,
    klineData: args.klineData,
    context,
    symbol: args.symbol,
    timeframe: args.timeframe,
    dataPricePrecision: args.dataPricePrecision,
    dataVolumePrecision: args.dataVolumePrecision,
    pricePrecision: args.pricePrecision,
    setPricePrecision: args.setPricePrecision,
    hasNewerBars: args.hasNewerBars,
    hasTrimmedRightEdge: args.hasTrimmedRightEdge,
    rightMarginPercentRef: args.rightMarginPercentRef,
  };
  if (resetChartForContextSwitch(params, refs)) return;
  applyPrecisionUpgrade(params, refs);
  updateReturnToLatestFlags(params, refs);
  if (applyReturnToLatestReset(params, refs)) return;
  applyChartTailUpdate(params, refs);
}

export function restoreChartAfterHistoryUnlock(
  chart: Chart,
  refs: Pick<KlineDataSyncRefs, "hasTrimmedRightEdgeRef" | "lastAtLatestRef" | "dataRef" | "engineExtraBarsRef">,
): void {
  const range = chart.getVisibleRange();
  const wasAtLatest =
    !refs.hasTrimmedRightEdgeRef.current &&
    (refs.lastAtLatestRef.current ?? viewportIsAtLatest(range, chart.getDataList().length));
  const rightOffset = wasAtLatest ? chart.getOffsetRightDistance() : null;
  const anchorTimestamp = wasAtLatest ? undefined : chart.getDataList()[Math.max(0, range.to - 1)]?.timestamp;
  const plan = planViewportRestore({
    previousEmpty: false,
    wasAtLatest,
    anchorTimestamp,
    bars: refs.dataRef.current,
  });
  refs.engineExtraBarsRef.current = 0;
  chart.resetData();
  if (plan.kind === "index") chart.scrollToDataIndex(plan.index);
  else if (rightOffset !== null) applyRightOffset(chart, rightOffset);
}
