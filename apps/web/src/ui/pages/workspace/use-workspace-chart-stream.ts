import { useEffect } from "react";

import type { MarketStreamEvent } from "@/ui/lib/market-contracts";
import {
  streamStatusForConnection,
  type ChartSubscription,
  type StreamStatus,
} from "@/ui/streams/market-stream-context";
import {
  liveFramePrice,
  mergeRealtimeChartPoint,
  normalizePointTs,
  realtimeMergeVerdict,
} from "./workspace-controller-utils";
import type { WorkspaceChartStore } from "./use-workspace-chart-store";
import type { MarketTimeframe } from "./constants";

function normalizedRealtimePoint(point: Extract<MarketStreamEvent, { type: "kline" }>["point"]) {
  return {
    ...point,
    ts: normalizePointTs(point.ts),
    taker_buy_base_volume: point.taker_buy_base_volume ?? null,
    taker_buy_quote_volume: null,
    quote_volume: null,
    trade_count: null,
  };
}

export function useWorkspaceChartStream({
  store,
  selectedSymbolId,
  timeframe,
  subscribeChart,
  applyLivePrice,
  syncTail,
  sharedStreamStatus,
  detailSymbol,
  detailDataSource,
  marketLive,
  refreshDetail,
}: {
  store: WorkspaceChartStore;
  selectedSymbolId: string;
  timeframe: MarketTimeframe;
  subscribeChart: (subscription: ChartSubscription) => () => void;
  applyLivePrice: (symbol: string, price: string) => void;
  syncTail: (jumpKey?: string, options?: { fill?: boolean; deltaOnly?: boolean }) => void;
  sharedStreamStatus: StreamStatus;
  detailSymbol: string | null;
  detailDataSource: string | null;
  marketLive: boolean | undefined;
  refreshDetail: (force?: boolean) => void;
}) {
  const {
    setStreamStatus,
    setStreamLastEventAt,
    setChart,
    setChartAdvancedAt,
    viewportAtLatestRef,
    trimmedRightEdgeRef,
    pointsRef,
    chartDataSourceRef,
  } = store;

  useEffect(() => {
    if (!selectedSymbolId) return;
    let disposed = false;
    const applyEvent = (event: MarketStreamEvent) => {
      if (disposed) return;
      const live = liveFramePrice(event, selectedSymbolId);
      if (live) applyLivePrice(live.symbol, live.price);
      if (event.type === "connection") {
        setStreamStatus(streamStatusForConnection(event));
        if (event.status === "connected" && viewportAtLatestRef.current && !trimmedRightEdgeRef.current) {
          syncTail();
        }
        return;
      }
      if (event.type === "snapshot") {
        setStreamStatus(event.connection);
        for (const item of event.klines) applyEvent(item);
        return;
      }
      if (event.type === "kline" && event.symbol === selectedSymbolId && event.timeframe === timeframe) {
        const point = normalizedRealtimePoint(event.point);
        setStreamLastEventAt(event.event_at);
        // 右端已被裁掉处于纯历史段时，实时流帧与历史段存在大跨度时间断层，绝不误触尾部刷新或拼接。
        if (trimmedRightEdgeRef.current) return;
        const verdict = realtimeMergeVerdict(pointsRef.current, point.ts);
        if (verdict === "sync") {
          syncTail(`${pointsRef.current.at(-1)?.ts ?? ""}|${point.ts}`);
          return;
        }
        if (verdict === "drop") return;
        setChart((current) => {
          const merged = mergeRealtimeChartPoint(current, {
            symbol: event.symbol,
            timeframe: event.timeframe,
            point,
            snapshotAt: event.event_at,
          });
          return merged && current ? { ...merged, windowCoverage: current.windowCoverage } : null;
        });
        if (chartDataSourceRef.current === "cached" && viewportAtLatestRef.current) {
          syncTail("kline-live-promote");
        }
        setChartAdvancedAt(event.event_at);
      }
    };
    const unsubscribe = subscribeChart({ symbol: selectedSymbolId, timeframe, onEvent: applyEvent });
    return () => {
      disposed = true;
      unsubscribe();
    };
  }, [
    applyLivePrice,
    chartDataSourceRef,
    pointsRef,
    selectedSymbolId,
    setChart,
    setChartAdvancedAt,
    setStreamLastEventAt,
    setStreamStatus,
    subscribeChart,
    syncTail,
    timeframe,
    trimmedRightEdgeRef,
    viewportAtLatestRef,
  ]);

  useEffect(() => {
    setStreamStatus(sharedStreamStatus);
  }, [setStreamStatus, sharedStreamStatus]);

  useEffect(() => {
    if (!marketLive || !selectedSymbolId) return;
    if (detailSymbol !== selectedSymbolId || detailDataSource !== "live") {
      refreshDetail(false);
    }
    if (chartDataSourceRef.current === "cached" && viewportAtLatestRef.current && !trimmedRightEdgeRef.current) {
      syncTail();
    }
  }, [
    chartDataSourceRef,
    detailDataSource,
    detailSymbol,
    marketLive,
    refreshDetail,
    selectedSymbolId,
    syncTail,
    trimmedRightEdgeRef,
    viewportAtLatestRef,
  ]);
}
