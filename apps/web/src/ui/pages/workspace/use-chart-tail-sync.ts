import { useCallback, useEffect, useRef, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import { logger } from "@/ui/lib/logger";
import { useChartStreamLiveness } from "@/ui/patterns/chart-panel/use-chart-stream-liveness";
import type { StreamStatus } from "@/ui/streams/market-stream-context";
import type { MarketTimeframe } from "./constants";
import { loadMarketChart, type MarketChartResponse } from "./market-client";
import { mergeWindow, windowCoverageOf, type ChartWindow } from "./chart-window-coverage";
import { chartRequestLimit, chartWindowBars } from "./workspace-controller-utils";

/** 断流兜底轮询的节拍：流不在时按它把屏对到库的当下。纯本机读（fill=false），一秒一拍不伤任何上游。 */
const FALLBACK_POLL_MS = 1_000;
/** 断流期间的周期性 REST 补洞节拍：行情源未完全离线时每 15 秒向网关请求 `fill=true` 拉取新 K 线。 */
const REST_BACKFILL_INTERVAL_MS = 15_000;

interface SyncTailOptions {
  fill?: boolean;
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
      void loadMarketChart(requestSymbol, requestTimeframe, {
        limit: chartRequestLimit(warmupBarsRef.current ?? 0),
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
          setChart((current) => {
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
            if (wasBrowsing) return mergeWindow(current, effectiveNext);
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
    [selectedSymbolId, setChart, timeframe, viewportAtLatestRef, warmupBarsRef],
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
    if (!isActive || !selectedSymbolId || streamStatus === "connected") return;
    const interval = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      if (viewportAtLatestRef.current) syncTail();
      refreshDetail();
    }, FALLBACK_POLL_MS);
    return () => window.clearInterval(interval);
  }, [isActive, refreshDetail, selectedSymbolId, streamStatus, syncTail, viewportAtLatestRef]);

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
