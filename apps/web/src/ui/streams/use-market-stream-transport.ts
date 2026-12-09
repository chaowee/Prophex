import { useCallback, useEffect, useRef, useState } from "react";

import { createLogger } from "@/ui/lib/logger";
import type { PriceAlertItem } from "@/generated/gateway-response-contracts";
import type { MarketStreamEvent } from "@/ui/lib/market-contracts";
import { openMarketStream } from "./market-stream-socket";
import { streamStatusForConnection, type ChartSubscription, type StreamStatus } from "./market-stream-context";

const streamLogger = createLogger("market-stream");

/**
 * 握手超时：超过它还没 `open` 就当成这一趟失败，走退避重连。
 *
 * 网关在本机，正常握手是毫秒级；10 秒是"明显不对但也不冤枉慢启动"的一档。
 * 它治的是"TCP 通、upgrade 不回"那一类：只挂 open/close，界面可以永远停在「正在连接」。
 */
const HANDSHAKE_TIMEOUT_MS = 10_000;

interface ConnectionState {
  socket: WebSocket | null;
  retryTimer: number | null;
  /** 握手计时器：到点仍未 open 就关掉这只 socket，由 close 那条路排重连。 */
  handshakeTimer: number | null;
  retryDelay: number;
  disposed: boolean;
  authFailed: boolean;
}

interface SubscriptionState {
  watchlist: string[];
  chart: ChartSubscription | null;
  onQuotes: (events: MarketQuoteUpdate[]) => void;
  onAlertTriggered?: (alert: PriceAlertItem) => void;
  quoteBuffer: Map<string, MarketQuoteUpdate>;
  quoteFlushTimer: number | null;
  metrics: { quoteEvents: number; quoteFlushes: number; reconnects: number; windowStartedAt: number };
}

/**
 * 喂给侧栏自选列表的**价格更新**：`@ticker` 与 `@kline` 两条流都写它，所以它是"这个标的
 * 此刻的价"，不是"这条 ticker 事件"。`change_24h` 只有 `@ticker` 带得动（K 线帧里没有 24h 统计），
 * 缺席时由调用方保留上一个值。
 */
export interface MarketQuoteUpdate {
  symbol: string;
  price: string;
  change_24h?: string;
  event_at: string;
}

export function useMarketStreamTransport(
  onQuotes: (events: MarketQuoteUpdate[]) => void,
  watchlistSymbols: string[],
  onAlertTriggered?: (alert: PriceAlertItem) => void,
): {
  status: StreamStatus;
  subscribeChart: (subscription: ChartSubscription) => () => void;
  /** 重发当前订阅（订阅被网关拒绝时的那条出路）。 */
  resubscribe: () => void;
} {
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
    onAlertTriggered,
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
    subscriptionRef.current.onAlertTriggered = onAlertTriggered;
  }, [onAlertTriggered]);
  useEffect(() => {
    subscriptionRef.current.watchlist = watchlistSymbols;
  }, [watchlistSymbols]);

  const reportMetrics = useCallback(() => {
    const metrics = subscriptionRef.current.metrics;
    const elapsedMs = Date.now() - metrics.windowStartedAt;
    if (elapsedMs < 5_000) return;
    streamLogger.debug("stream batch metrics", {
      elapsed_ms: elapsedMs,
      reconnects: metrics.reconnects,
      quote_events: metrics.quoteEvents,
      quote_flushes: metrics.quoteFlushes,
    });
    subscriptionRef.current.metrics = { quoteEvents: 0, quoteFlushes: 0, reconnects: 0, windowStartedAt: Date.now() };
  }, []);

  const enqueueQuote = useCallback(
    (update: MarketQuoteUpdate) => {
      const sub = subscriptionRef.current;
      sub.metrics.quoteEvents += 1;
      // 同一个标的按 symbol 去重、后到的价格覆盖先到的；K 线帧不带 24h 涨跌幅，保留同一批内已到的 change_24h。
      const previous = sub.quoteBuffer.get(update.symbol);
      const mergedChange = update.change_24h ?? previous?.change_24h;
      sub.quoteBuffer.set(update.symbol, {
        symbol: update.symbol,
        price: update.price,
        ...(mergedChange !== undefined ? { change_24h: mergedChange } : {}),
        event_at: update.event_at,
      });
      if (sub.quoteFlushTimer !== null) return;
      sub.quoteFlushTimer = window.setTimeout(() => {
        sub.quoteFlushTimer = null;
        const updates = [...sub.quoteBuffer.values()];
        sub.quoteBuffer.clear();
        if (updates.length) {
          sub.metrics.quoteFlushes += 1;
          sub.onQuotes(updates);
        }
        reportMetrics();
      }, 120);
    },
    [reportMetrics],
  );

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
      const conn = connectionRef.current;
      const sub = subscriptionRef.current;
      // connection 事件只驱动外层状态机，不放行到 onEvent——它不是行情数据，不该占那条
      // 用户数据通道。把它和 ticker/snapshot 分开，上层才能区分"连接状态变了"与"来了新行情"。
      if (event.type === "connection") {
        // auth_failed 是终态：原地 return，之后任何 generic connection 事件（例如又一次
        // "disconnected"）都无法把外层状态改写回去（不复位），transport 也借 authFailed 停掉重连。
        if (event.reason === "auth_failed") {
          conn.authFailed = true;
          if (conn.retryTimer !== null) window.clearTimeout(conn.retryTimer);
          conn.retryTimer = null;
          setStatus("auth_failed");
          return;
        }
        setStatus(streamStatusForConnection(event));
      }
      // 侧栏那一行的价：两条流都带现价（`@ticker` 的 `price`、`@kline` 的收盘价），都喂进同一个缓冲，
      // **谁后到谁算**。K 线只订了当前标的，别的标的仍由 `@ticker` 承担。
      if (event.type === "ticker")
        enqueueQuote({
          symbol: event.symbol,
          price: event.price,
          change_24h: event.change_24h,
          event_at: event.event_at,
        });
      if (event.type === "kline")
        enqueueQuote({ symbol: event.symbol, price: event.point.close, event_at: event.event_at });
      if (event.type === "snapshot") {
        event.tickers.forEach((ticker) =>
          enqueueQuote({
            symbol: ticker.symbol,
            price: ticker.price,
            change_24h: ticker.change_24h,
            event_at: ticker.event_at ?? event.event_at,
          }),
        );
        event.klines.forEach((kline) =>
          enqueueQuote({ symbol: kline.symbol, price: kline.point.close, event_at: kline.event_at }),
        );
      }
      if (event.type === "alert_triggered") {
        sub.onAlertTriggered?.(event.alert);
        return;
      }
      sub.chart?.onEvent(event);
    },
    [enqueueQuote],
  );

  useEffect(() => {
    const conn = connectionRef.current;
    const sub = subscriptionRef.current;
    const scheduleReconnect = () => {
      if (conn.disposed || conn.retryTimer !== null) return;
      if (conn.authFailed) return;
      sub.metrics.reconnects += 1;
      reportMetrics();
      setStatus("reconnecting");
      const delay = conn.retryDelay;
      conn.retryDelay = Math.min(delay * 2, 15_000);
      conn.retryTimer = window.setTimeout(() => {
        conn.retryTimer = null;
        connect();
      }, delay);
    };
    function connect() {
      if (conn.disposed) return;
      setStatus("connecting");
      let socket: WebSocket | null = null;
      const isCurrentSocket = () => socket !== null && conn.socket === socket;
      const nextSocket = openMarketStream(
        (event) => {
          if (isCurrentSocket()) dispatch(event);
        },
        () => {
          if (isCurrentSocket()) scheduleReconnect();
        },
      );
      socket = nextSocket;
      if (!socket) {
        // `openMarketStream` 返回 null = 本机没拿到 token（运行时配置与 dev 环境变量都为空）。
        // **原因与真正的鉴权失败不同，处置逐字相同**：都是"去把本机 token 弄对，然后重启 Prophex"，
        // 而重试不会让它自己好起来——所以这里照 `auth_failed` 那一档办（终态、不排重连），
        // 界面上那句「行情鉴权失败 · 请检查本机 token」也正是要说的话。不新造第八个状态：
        // 状态值集是跨端钉住的，多一档就要多一套出口，而这一档没有自己的处置。
        conn.authFailed = true;
        streamLogger.warn("market stream not opened: local token missing; reporting auth_failed");
        setStatus("auth_failed");
        return;
      }
      conn.socket = socket;
      // 握手超时：只挂 open/close 的话，"TCP 通、upgrade 不回"会让界面永远停在
      // 「正在连接」（对端静默则永远「已连接」）。到点仍未 open ⇒ 当成失败，走既有的退避重连。
      const clearHandshakeTimer = () => {
        if (conn.handshakeTimer !== null) window.clearTimeout(conn.handshakeTimer);
        conn.handshakeTimer = null;
      };
      conn.handshakeTimer = window.setTimeout(() => {
        conn.handshakeTimer = null;
        if (!isCurrentSocket()) return;
        streamLogger.warn("market stream handshake timed out; retrying", { timeout_ms: HANDSHAKE_TIMEOUT_MS });
        // 关掉它并让 close 那条路去排重连：这里不直接排，免得同一次失败排两遍期。
        socket.close();
      }, HANDSHAKE_TIMEOUT_MS);
      socket.addEventListener("open", () => {
        clearHandshakeTimer();
        conn.retryDelay = 1_000;
        sendSubscription();
      });
      socket.addEventListener("close", () => {
        clearHandshakeTimer();
        if (conn.socket === socket) conn.socket = null;
      });
    }
    conn.disposed = false;
    connectRef.current = connect;
    connect();
    return () => {
      conn.disposed = true;
      connectRef.current = null;
      if (conn.retryTimer !== null) window.clearTimeout(conn.retryTimer);
      conn.retryTimer = null;
      if (conn.handshakeTimer !== null) window.clearTimeout(conn.handshakeTimer);
      conn.handshakeTimer = null;
      if (sub.quoteFlushTimer !== null) window.clearTimeout(sub.quoteFlushTimer);
      sub.quoteFlushTimer = null;
      sub.quoteBuffer.clear();
      conn.socket?.close();
      conn.socket = null;
    };
  }, [dispatch, reportMetrics, sendSubscription]);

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
      window.clearTimeout(conn.retryTimer);
      conn.retryTimer = null;
    }
    conn.retryDelay = 1_000;
    connectRef.current?.();
  }, [sendSubscription]);

  return { status, subscribeChart, resubscribe };
}
