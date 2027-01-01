import { useEffect, useRef } from "react";

import type { PriceAlertItem } from "@/generated/gateway-response-contracts";
import { createLogger } from "@/ui/lib/logger";
import type { AlertStreamEvent, AlertStreamStatus } from "@/ui/lib/market-contracts";
import { usePollScheduler, type PollScheduler } from "@/ui/lib/use-polling";
import { openAlertStream } from "./alert-stream-socket";

const alertLogger = createLogger("alert-stream");
const INITIAL_RETRY_DELAY_MS = 1_000;
const MAX_RETRY_DELAY_MS = 15_000;
const CONNECT_TIMEOUT_MS = 10_000;

export interface AlertEventTransportCallbacks {
  onStatusChange?: (status: AlertStreamStatus) => void;
  onOpen?: (reconnected: boolean) => void;
}

interface AlertStreamState {
  socket: WebSocket | null;
  retryTimer: (() => void) | null;
  connectTimer: (() => void) | null;
  retryDelay: number;
  disposed: boolean;
  authFailed: boolean;
  hasOpened: boolean;
  onAlertTriggered: (alert: PriceAlertItem) => void;
  onStatusChange?: (status: AlertStreamStatus) => void;
  onOpen?: (reconnected: boolean) => void;
}

function clearConnectTimeout(state: AlertStreamState): void {
  if (state.connectTimer !== null) {
    state.connectTimer();
    state.connectTimer = null;
  }
}

function scheduleReconnect(state: AlertStreamState, scheduler: PollScheduler): void {
  if (state.disposed || state.authFailed || state.retryTimer !== null) return;
  const delay = state.retryDelay;
  state.retryDelay = Math.min(delay * 2, MAX_RETRY_DELAY_MS);
  state.retryTimer = scheduler.scheduleTimeout(
    () => {
      state.retryTimer = null;
      connectAlertStream(state, scheduler);
    },
    delay,
    { pauseWhenHidden: false, pauseWhenGatewayOffline: true, runOnResume: true },
  );
}

function connectAlertStream(state: AlertStreamState, scheduler: PollScheduler): void {
  if (state.disposed) return;
  let socket: WebSocket | null = null;
  const isCurrentSocket = () => socket !== null && state.socket === socket;
  const nextSocket = openAlertStream(
    (event: AlertStreamEvent) => {
      if (!isCurrentSocket()) return;
      if (event.type === "connection") {
        if (event.reason === "auth_failed") {
          state.authFailed = true;
          if (state.retryTimer !== null) state.retryTimer();
          state.retryTimer = null;
          state.onStatusChange?.("auth_failed");
          socket?.close();
          return;
        }
        if (event.reason === "server_busy") {
          state.onStatusChange?.("server_busy");
        }
        return;
      }
      if (event.type === "alert_triggered") {
        state.onAlertTriggered(event.alert);
      }
    },
    () => {
      const current = isCurrentSocket();
      if (current) {
        clearConnectTimeout(state);
        state.socket = null;
      }
      if (!current) return;
      if (!state.authFailed) state.onStatusChange?.("reconnecting");
      scheduleReconnect(state, scheduler);
    },
  );
  socket = nextSocket;
  if (!socket) {
    state.authFailed = true;
    state.onStatusChange?.("auth_failed");
    alertLogger.warn("alert stream not opened: local token missing");
    return;
  }
  state.socket = socket;
  clearConnectTimeout(state);
  state.connectTimer = scheduler.scheduleTimeout(
    () => {
      state.connectTimer = null;
      if (!isCurrentSocket()) return;
      alertLogger.warn("alert stream handshake timed out; closing and reconnecting");
      state.socket = null;
      socket?.close();
      if (!state.authFailed) state.onStatusChange?.("reconnecting");
      scheduleReconnect(state, scheduler);
    },
    CONNECT_TIMEOUT_MS,
    { pauseWhenHidden: false, pauseWhenGatewayOffline: false },
  );
  socket.addEventListener("open", () => {
    if (!isCurrentSocket()) return;
    clearConnectTimeout(state);
    state.retryDelay = INITIAL_RETRY_DELAY_MS;
    const reconnected = state.hasOpened;
    state.hasOpened = true;
    state.onStatusChange?.("connected");
    state.onOpen?.(reconnected);
  });
}

export function useAlertEventTransport(
  onAlertTriggered: (alert: PriceAlertItem) => void,
  callbacks: AlertEventTransportCallbacks = {},
): void {
  const scheduler = usePollScheduler();
  const callbackRef = useRef(onAlertTriggered);
  useEffect(() => {
    callbackRef.current = onAlertTriggered;
  }, [onAlertTriggered]);
  const callbacksRef = useRef(callbacks);
  useEffect(() => {
    callbacksRef.current = callbacks;
  }, [callbacks]);

  useEffect(() => {
    const state: AlertStreamState = {
      socket: null,
      retryTimer: null,
      connectTimer: null,
      retryDelay: INITIAL_RETRY_DELAY_MS,
      disposed: false,
      authFailed: false,
      hasOpened: false,
      onAlertTriggered: (alert) => callbackRef.current(alert),
      onStatusChange: (status) => callbacksRef.current.onStatusChange?.(status),
      onOpen: (reconnected) => callbacksRef.current.onOpen?.(reconnected),
    };
    connectAlertStream(state, scheduler);
    return () => {
      state.disposed = true;
      clearConnectTimeout(state);
      if (state.retryTimer !== null) state.retryTimer();
      state.retryTimer = null;
      const socket = state.socket;
      state.socket = null;
      socket?.close();
    };
  }, [scheduler]);
}
