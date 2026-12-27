import { useEffect, type MutableRefObject } from "react";

import { usePollScheduler, type PollScheduler } from "@/ui/lib/use-polling";
import type { StreamStatus } from "@/ui/streams/market-stream-context";

export interface SyncTailOptions {
  fill?: boolean;
  deltaOnly?: boolean;
}

/** 断流兜底轮询的节拍：流不在时按它把屏对到库的当下。纯本机读（fill=false），一秒一拍不伤任何上游。 */
const FALLBACK_POLL_MS = 1_000;
/** 断流期间的周期性 REST 补洞节拍：行情源未完全离线时每 15 秒向网关请求 `fill=true` 拉取新 K 线。 */
const REST_BACKFILL_INTERVAL_MS = 15_000;

interface TailSyncIntervalArgs {
  isActive: boolean;
  selectedSymbolId: string;
  streamStatus: StreamStatus;
  marketOffline: boolean;
  scheduler: PollScheduler;
  viewportAtLatestRef: MutableRefObject<boolean>;
  syncTail: (jumpKey?: string, options?: SyncTailOptions) => void;
  refreshDetail: () => void;
}

function useTailSyncIntervals({
  isActive,
  selectedSymbolId,
  streamStatus,
  marketOffline,
  scheduler,
  viewportAtLatestRef,
  syncTail,
  refreshDetail,
}: TailSyncIntervalArgs): void {
  useEffect(() => {
    if (!isActive || !selectedSymbolId || streamStatus === "connected" || marketOffline) return;
    return scheduler.scheduleInterval(
      () => {
        if (viewportAtLatestRef.current) syncTail(undefined, { deltaOnly: true });
        refreshDetail();
      },
      FALLBACK_POLL_MS,
      // 回到前台由主 hook 的 visibilitychange 显式补一次（要连同 stream 状态一起判），这里只重启节拍。
      { pauseWhenHidden: true, pauseWhenGatewayOffline: true, runOnResume: false },
    );
  }, [
    isActive,
    marketOffline,
    refreshDetail,
    scheduler,
    selectedSymbolId,
    streamStatus,
    syncTail,
    viewportAtLatestRef,
  ]);

  useEffect(() => {
    if (!isActive || !selectedSymbolId || streamStatus === "connected" || marketOffline) return;
    return scheduler.scheduleInterval(
      () => {
        if (viewportAtLatestRef.current) syncTail(undefined, { fill: true });
      },
      REST_BACKFILL_INTERVAL_MS,
      { pauseWhenHidden: true, pauseWhenGatewayOffline: true, runOnResume: false },
    );
  }, [isActive, marketOffline, scheduler, selectedSymbolId, streamStatus, syncTail, viewportAtLatestRef]);
}

interface ChartTailSyncRefs {
  tailSyncBusyRef: MutableRefObject<boolean>;
  tailSyncDirtyRef: MutableRefObject<boolean>;
  pendingJumpKeyRef: MutableRefObject<string | undefined>;
  pendingFillRef: MutableRefObject<boolean>;
  inFlightJumpKeyRef: MutableRefObject<string | null>;
  inFlightFillRef: MutableRefObject<boolean>;
  unbridgedJumpKeyRef: MutableRefObject<string | null>;
  inFlightControllerRef: MutableRefObject<AbortController | null>;
}

export function useChartTailSyncEffects({
  isActive,
  selectedSymbolId,
  timeframe,
  chartAdvancedAt,
  viewportAtLatestRef,
  streamStatus,
  marketOffline,
  refreshDetail,
  syncTail,
  chartStalledSeconds,
  refs,
}: {
  isActive: boolean;
  selectedSymbolId: string;
  timeframe: string;
  chartAdvancedAt: string | null;
  viewportAtLatestRef: MutableRefObject<boolean>;
  streamStatus: StreamStatus;
  marketOffline: boolean;
  refreshDetail: () => void;
  syncTail: (jumpKey?: string, options?: SyncTailOptions) => void;
  chartStalledSeconds: number | null;
  refs: ChartTailSyncRefs;
}): void {
  const scheduler = usePollScheduler();
  const {
    tailSyncBusyRef,
    tailSyncDirtyRef,
    pendingJumpKeyRef,
    pendingFillRef,
    inFlightJumpKeyRef,
    inFlightFillRef,
    unbridgedJumpKeyRef,
    inFlightControllerRef,
  } = refs;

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
  }, [
    inFlightControllerRef,
    inFlightFillRef,
    inFlightJumpKeyRef,
    pendingFillRef,
    pendingJumpKeyRef,
    selectedSymbolId,
    tailSyncBusyRef,
    tailSyncDirtyRef,
    timeframe,
    unbridgedJumpKeyRef,
  ]);

  useEffect(() => {
    unbridgedJumpKeyRef.current = null;
  }, [chartAdvancedAt, unbridgedJumpKeyRef]);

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

  useTailSyncIntervals({
    isActive,
    selectedSymbolId,
    streamStatus,
    marketOffline,
    scheduler,
    viewportAtLatestRef,
    syncTail,
    refreshDetail,
  });
}
