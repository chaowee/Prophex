import { useCallback, useEffect, useRef, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import { logger } from "@/ui/lib/logger";
import { useChartStreamLiveness } from "@/ui/patterns/chart-panel/use-chart-stream-liveness";
import type { StreamStatus } from "@/ui/streams/market-stream-context";
import { timeframeMs, type MarketTimeframe } from "./constants";
import { loadMarketChart, type MarketChartResponse } from "./market-client";
import { mergeWindow, windowCoverageOf, type ChartWindow } from "./chart-window-coverage";
import { chartRequestLimit, chartWindowBars } from "./workspace-controller-utils";

/** 断流兜底轮询的节拍：流不在时按它把屏对到库的当下。纯本机读（fill=false），一秒一拍不伤任何上游。 */
const FALLBACK_POLL_MS = 1_000;
/** 已有窗口时的尾部增量对账根数：满足网关路由下限（100）且避免每秒重复传整窗。 */
const TAIL_DELTA_LIMIT = 100;
/** 断流期间的周期性 REST 补洞节拍：行情源未完全离线时每 15 秒向网关请求 `fill=true` 拉取新 K 线。 */
const REST_BACKFILL_INTERVAL_MS = 15_000;

interface SyncTailOptions {
  fill?: boolean;
  deltaOnly?: boolean;
}

function sameTailCoverage(current: ChartWindow, incoming: MarketChartResponse): boolean {
  const incomingFirstTs = incoming.points[0]?.ts;
  const curMissing = (current.coverage?.missing ?? []).filter(
    (gap) => !incomingFirstTs || gap.start >= incomingFirstTs,
  );
  const incMissing = incoming.coverage?.missing ?? [];
  if (curMissing.length !== incMissing.length) return false;
  for (let i = 0; i < curMissing.length; i += 1) {
    const a = curMissing[i]!;
    const b = incMissing[i]!;
    if (a.start !== b.start || a.missing !== b.missing || a.reason !== b.reason) {
      return false;
    }
  }
  return true;
}

function isDisjointTailDelta(
  currentTailTs: string | null,
  incoming: MarketChartResponse,
  timeframe: MarketTimeframe,
): boolean {
  if (!currentTailTs || incoming.points.length === 0) return false;
  const curLastMs = Date.parse(currentTailTs);
  const nextFirstMs = Date.parse(incoming.points[0]!.ts);
  const intervalMs = timeframeMs(timeframe);
  return (
    Number.isFinite(curLastMs) && Number.isFinite(nextFirstMs) && intervalMs > 0 && nextFirstMs > curLastMs + intervalMs
  );
}

function sameTailSlice(current: ChartWindow, incoming: MarketChartResponse): boolean {
  if (
    current.symbol !== incoming.symbol ||
    current.timeframe !== incoming.timeframe ||
    current.data_source !== incoming.data_source ||
    current.market_available !== incoming.market_available ||
    current.status_message !== incoming.status_message ||
    !sameTailCoverage(current, incoming)
  ) {
    return false;
  }
  const incLen = incoming.points.length;
  const curLen = current.points.length;
  if (incLen === 0 || curLen < incLen) return false;
  const offset = curLen - incLen;
  for (let i = 0; i < incLen; i += 1) {
    const a = current.points[offset + i]!;
    const b = incoming.points[i]!;
    if (
      a.ts !== b.ts ||
      a.open !== b.open ||
      a.high !== b.high ||
      a.low !== b.low ||
      a.close !== b.close ||
      a.volume !== b.volume ||
      a.taker_buy_base_volume !== b.taker_buy_base_volume
    ) {
      return false;
    }
  }
  return true;
}

interface UseChartTailSyncOptions {
  isActive: boolean;
  selectedSymbolId: string;
  timeframe: MarketTimeframe;
  /** 指标预热根数的最新镜像：对账取数按它定请求根数。 */
  warmupBarsRef: MutableRefObject<number>;
  /** 视口是否停在最右：跟随态整窗换、浏览态并入超集，判据读它。 */
  viewportAtLatestRef: MutableRefObject<boolean>;
  setChart: Dispatch<SetStateAction<ChartWindow | null>>;
  streamStatus: StreamStatus;
  streamLastEventAt: string | null;
  chartAdvancedAt: string | null;
  refreshDetail: () => void;
  /** 当前是否已有该交易对/周期的已载入窗口（用于兜底轮询走最小尾部增量而非全窗重拉）。 */
  hasLoadedWindowRef?: MutableRefObject<boolean>;
  /** 当前窗口最右一根 K 线的时间戳（用于判断增量尾部切片是否与现有窗口重叠）。 */
  currentTailTsRef?: MutableRefObject<string | null>;
  /** 网关或上游行情源已确认不可用时暂停周期性 `fill=true` 补洞。 */
  marketOffline?: boolean;
}

/**
 * **尾部对账**：把窗口对到库的当下。库是唯一真相，客户端只是缓存——任何"窗口可能不等于库"
 * 的信号都收束到 `syncTail` 这一个入口。
 */
export function useChartTailSync({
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
  marketOffline = false,
}: UseChartTailSyncOptions): {
  syncTail: (jumpKey?: string, options?: SyncTailOptions) => void;
  chartStalledSeconds: number | null;
} {
  const tailSyncBusyRef = useRef(false);
  const tailSyncDirtyRef = useRef(false);
  const pendingJumpKeyRef = useRef<string | undefined>(undefined);
  const pendingFillRef = useRef(false);
  const inFlightJumpKeyRef = useRef<string | null>(null);
  const inFlightFillRef = useRef(false);
  const unbridgedJumpKeyRef = useRef<string | null>(null);
  const syncTailRef = useRef<(jumpKey?: string, options?: SyncTailOptions) => void>(() => {});
  const activeContextRef = useRef({ symbol: selectedSymbolId, timeframe });
  const inFlightControllerRef = useRef<AbortController | null>(null);
  activeContextRef.current = { symbol: selectedSymbolId, timeframe };

  useEffect(() => {
    inFlightControllerRef.current?.abort();
    inFlightControllerRef.current = null;
    tailSyncBusyRef.current = false;
    tailSyncDirtyRef.current = false;
    pendingJumpKeyRef.current = undefined;
    pendingFillRef.current = false;
    inFlightJumpKeyRef.current = null;
    inFlightFillRef.current = false;
    unbridgedJumpKeyRef.current = null;
    return () => {
      inFlightControllerRef.current?.abort();
      inFlightControllerRef.current = null;
    };
  }, [selectedSymbolId, timeframe]);

  useEffect(() => {
    unbridgedJumpKeyRef.current = null;
  }, [chartAdvancedAt]);

  const syncTail = useCallback(
    (jumpKey?: string, options?: SyncTailOptions) => {
      if (!selectedSymbolId) return;
      const shouldFill = Boolean(options?.fill);
      if (!shouldFill && jumpKey !== undefined && unbridgedJumpKeyRef.current === jumpKey) return;
      if (tailSyncBusyRef.current) {
        if (!shouldFill && jumpKey !== undefined && inFlightJumpKeyRef.current === jumpKey) return;
        if (shouldFill && inFlightFillRef.current && jumpKey === undefined) return;
        tailSyncDirtyRef.current = true;
        pendingJumpKeyRef.current = jumpKey;
        pendingFillRef.current = pendingFillRef.current || shouldFill;
        return;
      }
      tailSyncBusyRef.current = true;
      inFlightJumpKeyRef.current = jumpKey ?? null;
      inFlightFillRef.current = shouldFill;
      const requestSymbol = selectedSymbolId;
      const requestTimeframe = timeframe;
      const controller = new AbortController();
      inFlightControllerRef.current = controller;
      const wasBrowsing = !viewportAtLatestRef.current;
      const useTailDelta =
        Boolean(options?.deltaOnly) && !shouldFill && jumpKey === undefined && Boolean(hasLoadedWindowRef?.current);
      const requestLimit = useTailDelta ? TAIL_DELTA_LIMIT : chartRequestLimit(warmupBarsRef.current ?? 0);
      void loadMarketChart(requestSymbol, requestTimeframe, {
        limit: requestLimit,
        fill: shouldFill,
        signal: controller.signal,
      })
        .then((next: MarketChartResponse) => {
          if (
            controller.signal.aborted ||
            activeContextRef.current.symbol !== requestSymbol ||
            activeContextRef.current.timeframe !== requestTimeframe ||
            next.symbol !== requestSymbol ||
            next.timeframe !== requestTimeframe
          ) {
            return;
          }
          const nextTailTs = next.points.at(-1)?.ts ?? "";
          if (jumpKey !== undefined) {
            const windowTailTs = jumpKey.split("|")[0] ?? "";
            unbridgedJumpKeyRef.current = nextTailTs === windowTailTs ? jumpKey : null;
          } else if (
            unbridgedJumpKeyRef.current !== null &&
            nextTailTs !== (unbridgedJumpKeyRef.current.split("|")[0] ?? "")
          ) {
            unbridgedJumpKeyRef.current = null;
          }
          if (useTailDelta && isDisjointTailDelta(currentTailTsRef?.current ?? null, next, requestTimeframe)) {
            tailSyncDirtyRef.current = true;
            pendingJumpKeyRef.current = undefined;
            pendingFillRef.current = false;
            return;
          }
          setChart((current) => {
            if (!shouldFill && current && sameTailSlice(current, next)) {
              return current;
            }
            const effectiveNext =
              !shouldFill &&
              current &&
              current.symbol === next.symbol &&
              current.timeframe === next.timeframe &&
              current.data_source === next.data_source &&
              (current.points.at(-1)?.ts ?? "") === nextTailTs
                ? { ...next, snapshot_at: current.snapshot_at, refreshed_at: current.refreshed_at }
                : next;
            if (!current) return { ...effectiveNext, windowCoverage: windowCoverageOf(effectiveNext) };
            if (
              useTailDelta &&
              isDisjointTailDelta(current.points.at(-1)?.ts ?? null, effectiveNext, requestTimeframe)
            ) {
              return current;
            }
            if (wasBrowsing || useTailDelta) {
              return mergeWindow(current, effectiveNext, {
                budget: useTailDelta ? chartWindowBars(warmupBarsRef.current ?? 0) : undefined,
              });
            }
            return mergeWindow(current, effectiveNext, {
              replace: true,
              budget: chartWindowBars(warmupBarsRef.current ?? 0),
            });
          });
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            logger.debug("chart tail sync failed", {
              symbol: requestSymbol,
              timeframe: requestTimeframe,
              error: String(error),
            });
          }
        })
        .finally(() => {
          if (inFlightControllerRef.current !== controller) return;
          inFlightControllerRef.current = null;
          inFlightJumpKeyRef.current = null;
          inFlightFillRef.current = false;
          tailSyncBusyRef.current = false;
          if (tailSyncDirtyRef.current) {
            const nextJumpKey = pendingJumpKeyRef.current;
            const nextFill = pendingFillRef.current;
            tailSyncDirtyRef.current = false;
            pendingJumpKeyRef.current = undefined;
            pendingFillRef.current = false;
            syncTailRef.current(nextJumpKey, { fill: nextFill });
          }
        });
    },
    [currentTailTsRef, hasLoadedWindowRef, selectedSymbolId, setChart, timeframe, viewportAtLatestRef, warmupBarsRef],
  );
  syncTailRef.current = syncTail;

  const { chartStalledSeconds } = useChartStreamLiveness({
    streamConnected: streamStatus === "connected",
    streamLastEventAt,
    chartAdvancedAt,
  });
  const isChartStalled = chartStalledSeconds !== null;

  useEffect(() => {
    if (!isChartStalled) return;
    syncTail();
  }, [isChartStalled, syncTail]);

  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState !== "visible") return;
      if (viewportAtLatestRef.current) syncTail();
      if (isActive && selectedSymbolId && streamStatus !== "connected") refreshDetail();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [isActive, refreshDetail, selectedSymbolId, streamStatus, syncTail, viewportAtLatestRef]);

  useEffect(() => {
    if (!isActive || !selectedSymbolId || streamStatus === "connected" || marketOffline) return;
    const interval = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      if (viewportAtLatestRef.current) syncTail(undefined, { deltaOnly: true });
      refreshDetail();
    }, FALLBACK_POLL_MS);
    return () => window.clearInterval(interval);
  }, [isActive, marketOffline, refreshDetail, selectedSymbolId, streamStatus, syncTail, viewportAtLatestRef]);

  useEffect(() => {
    if (!isActive || !selectedSymbolId || streamStatus === "connected" || marketOffline) return;
    const interval = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      if (viewportAtLatestRef.current) syncTail(undefined, { fill: true });
    }, REST_BACKFILL_INTERVAL_MS);
    return () => window.clearInterval(interval);
  }, [isActive, marketOffline, selectedSymbolId, streamStatus, syncTail, viewportAtLatestRef]);

  return { syncTail, chartStalledSeconds };
}
