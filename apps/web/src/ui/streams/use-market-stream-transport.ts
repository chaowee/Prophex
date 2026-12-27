import { useCallback, useEffect, useRef, useState } from "react";

import type { MarketStreamEvent } from "@/ui/lib/market-contracts";
import { usePollScheduler } from "@/ui/lib/use-polling";

import type { ChartSubscription, StreamStatus } from "./market-stream-context";
import {
  dispatchMarketStreamEvent,
  startMarketStreamConnection,
  type ConnectionState,
  type MarketQuoteUpdate,
  type SubscriptionState,
} from "./market-stream-transport-runtime";

export function useMarketStreamTransport(
  onQuotes: (events: MarketQuoteUpdate[]) => void,
  watchlistSymbols: string[],
): {
  status: StreamStatus;
  subscribeChart: (subscription: ChartSubscription) => () => void;
  /** 重发当前订阅（订阅被网关拒绝时的那条出路）。 */
  resubscribe: () => void;
} {
  const scheduler = usePollScheduler();
  const connectionRef = useRef<ConnectionState>({
    socket: null,
    retryTimer: null,
    handshakeTimer: null,
    retryDelay: 1_000,
    disposed: false,
    authFailed: false,
  });
  const subscriptionRef = useRef<SubscriptionState>({
    watchlist: watchlistSymbols,
    chart: null,
    onQuotes: onQuotes,
    quoteBuffer: new Map(),
    quoteFlushTimer: null,
    metrics: { quoteEvents: 0, quoteFlushes: 0, reconnects: 0, windowStartedAt: Date.now() },
  });
  const connectRef = useRef<(() => void) | null>(null);
  const [status, setStatus] = useState<StreamStatus>("connecting");

  useEffect(() => {
    subscriptionRef.current.onQuotes = onQuotes;
  }, [onQuotes]);
  useEffect(() => {
    subscriptionRef.current.watchlist = watchlistSymbols;
  }, [watchlistSymbols]);

  const sendSubscription = useCallback(() => {
    const conn = connectionRef.current;
    const sub = subscriptionRef.current;
    if (conn.socket?.readyState !== WebSocket.OPEN) return;
    const active = sub.chart;
    conn.socket.send(
      JSON.stringify({
        type: "subscribe",
        symbol: active?.symbol ?? null,
        timeframe: active?.timeframe ?? "1h",
        watchlist_symbols: sub.watchlist,
      }),
    );
  }, []);

  const dispatch = useCallback(
    (event: MarketStreamEvent) => {
      dispatchMarketStreamEvent({
        event,
        conn: connectionRef.current,
        sub: subscriptionRef.current,
        setStatus,
      });
    },
    [setStatus],
  );

  useEffect(
    () =>
      startMarketStreamConnection({
        conn: connectionRef.current,
        sub: subscriptionRef.current,
        scheduler,
        dispatch,
        sendSubscription,
        setStatus,
        connectRef,
      }),
    [connectRef, connectionRef, dispatch, scheduler, sendSubscription, setStatus, subscriptionRef],
  );

  useEffect(() => {
    sendSubscription();
  }, [sendSubscription, watchlistSymbols]);

  const subscribeChart = useCallback(
    (subscription: ChartSubscription) => {
      const sub = subscriptionRef.current;
      sub.chart = subscription;
      sendSubscription();
      return () => {
        if (sub.chart === subscription) {
          sub.chart = null;
          sendSubscription();
        }
      };
    },
    [sendSubscription],
  );

  /**
   * 重新发一次当前订阅：网关拒绝订阅时**不关连接**，客户端也不会自动重发——
   * 界面只有一句「订阅被网关拒绝 · 刷新页面重试」，而连接其实还好着，重连是错的处置。
   */
  const resubscribe = useCallback(() => {
    const conn = connectionRef.current;
    if (conn.socket?.readyState === WebSocket.OPEN) {
      sendSubscription();
      return;
    }
    if (conn.disposed || conn.authFailed || conn.socket?.readyState === WebSocket.CONNECTING) return;
    if (conn.retryTimer !== null) {
      conn.retryTimer();
      conn.retryTimer = null;
    }
    conn.retryDelay = 1_000;
    connectRef.current?.();
  }, [sendSubscription]);

  return { status, subscribeChart, resubscribe };
}
