/**
 * 按 sessionId 追踪在飞 SSE 流的 AbortController，确保后台流在关页签、删会话、
 * 流交接或面板卸载时都被及时中止，不留孤儿长连接。
 */

import { useCallback, useRef, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import { gatewayErrorFact, GatewayRequestError, type ErrorFact } from "@/ui/lib/gateway-client";
import type { ChatSseLine } from "./chat-client";
import type { ChatContextUsage } from "./chat-context-types";
import { applySseLine, emptyDraft, type ChatStreamStatus, type ChatStreamingDraft } from "./chat-stream";

export function isNonRetryableStreamError(error: unknown): boolean {
  if (!(error instanceof GatewayRequestError) || typeof error.status !== "number") {
    return false;
  }
  return (
    error.status === 401 || error.status === 403 || error.status === 404 || error.status === 409 || error.status === 422
  );
}

export function routeActiveSseEvent({
  line,
  overflowedRef,
  sawTurnEndRef,
  finalizedTurnRef,
  reconnectAttemptsRef,
  setStreamNotice,
  setContext,
  setStreamStatus,
  setStreaming,
  setStreamError,
  onFinalizeTurn,
}: {
  line: ChatSseLine;
  overflowedRef: MutableRefObject<boolean>;
  sawTurnEndRef: MutableRefObject<boolean>;
  finalizedTurnRef: MutableRefObject<string | null>;
  reconnectAttemptsRef: MutableRefObject<number>;
  setStreamNotice: Dispatch<SetStateAction<string | null>>;
  setContext: Dispatch<SetStateAction<ChatContextUsage | null>>;
  setStreamStatus: Dispatch<SetStateAction<ChatStreamStatus>>;
  setStreaming: Dispatch<SetStateAction<ChatStreamingDraft | null>>;
  setStreamError: Dispatch<SetStateAction<ErrorFact | null>>;
  onFinalizeTurn: () => void;
}): void {
  if (line.event.type === "error") {
    if (line.event.code === "stream_overflow") overflowedRef.current = true;
    if (!line.event.recoverable) setStreamNotice(null);
  } else {
    setStreamNotice(null);
    reconnectAttemptsRef.current = 0;
  }
  if (line.event.type === "context") {
    setContext(line.event);
    return;
  }
  if (line.event.type === "turn_start") {
    setStreamStatus("streaming");
    reconnectAttemptsRef.current = 0;
  }
  if (line.event.type === "turn_end") {
    sawTurnEndRef.current = true;
    if (finalizedTurnRef.current !== line.event.turn_id) {
      finalizedTurnRef.current = line.event.turn_id;
      onFinalizeTurn();
    }
    return;
  }
  setStreaming((current) => applySseLine(current ?? emptyDraft(), line, setStreamError, setStreamNotice));
}

export async function consumeSessionStream({
  promise,
  sessionId,
  epoch,
  controller,
  recoverPrematureEnd,
  isCurrent,
  overflowedRef,
  sawTurnEndRef,
  scheduleReconnect,
  finalize,
  releaseSessionController,
  setStreamError,
  setStreaming,
  setStreamStatus,
  setIsStopping,
}: {
  promise: Promise<number | null>;
  sessionId: string;
  epoch: number;
  controller: AbortController;
  recoverPrematureEnd: boolean;
  isCurrent: (sessionId: string, epoch: number) => boolean;
  overflowedRef: MutableRefObject<boolean>;
  sawTurnEndRef: MutableRefObject<boolean>;
  scheduleReconnect: (sessionId: string, epoch: number) => void;
  finalize: (sessionId: string, epoch: number) => Promise<void>;
  releaseSessionController: (sessionId: string, controller: AbortController) => void;
  setStreamError: Dispatch<SetStateAction<ErrorFact | null>>;
  setStreaming: Dispatch<SetStateAction<ChatStreamingDraft | null>>;
  setStreamStatus: Dispatch<SetStateAction<ChatStreamStatus>>;
  setIsStopping: Dispatch<SetStateAction<boolean>>;
}): Promise<void> {
  try {
    await promise;
    if (controller.signal.aborted || !isCurrent(sessionId, epoch)) return;
    if (overflowedRef.current) {
      overflowedRef.current = false;
      setStreamStatus("reconnecting");
      scheduleReconnect(sessionId, epoch);
      return;
    }
    if (sawTurnEndRef.current) return;
    if (recoverPrematureEnd) {
      setStreamStatus("reconnecting");
      scheduleReconnect(sessionId, epoch);
      return;
    }
    await finalize(sessionId, epoch);
  } catch (err) {
    if (controller.signal.aborted || !isCurrent(sessionId, epoch)) return;
    if (err instanceof DOMException && err.name === "AbortError") return;
    if (isNonRetryableStreamError(err)) {
      setStreamError(gatewayErrorFact(err, "会话"));
      setStreaming(null);
      setStreamStatus("idle");
      setIsStopping(false);
      return;
    }
    setStreamError(gatewayErrorFact(err, "会话"));
    setStreamStatus("reconnecting");
    scheduleReconnect(sessionId, epoch);
  } finally {
    releaseSessionController(sessionId, controller);
  }
}

const MAX_RECONNECT_ATTEMPTS = 3;
const RECONNECT_BASE_MS = 500;
const RECONNECT_MAX_MS = 8_000;

export function scheduleStreamReconnect({
  sessionId,
  epoch,
  isCurrent,
  reconnectAttemptsRef,
  reconnectTimerRef,
  setStreamStatus,
  reload,
}: {
  sessionId: string;
  epoch: number;
  isCurrent: (sessionId: string, epoch: number) => boolean;
  reconnectAttemptsRef: MutableRefObject<number>;
  reconnectTimerRef: MutableRefObject<number | null>;
  setStreamStatus: Dispatch<SetStateAction<ChatStreamStatus>>;
  reload: (sessionId: string, epoch: number) => Promise<void>;
}): void {
  if (!isCurrent(sessionId, epoch)) return;
  if (reconnectAttemptsRef.current >= MAX_RECONNECT_ATTEMPTS) {
    setStreamStatus("stalled");
    return;
  }
  const attempt = reconnectAttemptsRef.current;
  reconnectAttemptsRef.current += 1;
  const delay = Math.min(RECONNECT_MAX_MS, RECONNECT_BASE_MS * 2 ** attempt);
  reconnectTimerRef.current = window.setTimeout(() => {
    reconnectTimerRef.current = null;
    if (isCurrent(sessionId, epoch)) void reload(sessionId, epoch);
  }, delay);
}

export function useSessionStreamControllers() {
  const mapRef = useRef<Map<string, AbortController>>(new Map());

  const registerSessionController = useCallback((sessionId: string): AbortController => {
    const existing = mapRef.current.get(sessionId);
    if (existing !== undefined) {
      existing.abort();
    }
    const controller = new AbortController();
    mapRef.current.set(sessionId, controller);
    return controller;
  }, []);

  const releaseSessionController = useCallback((sessionId: string, controller: AbortController): void => {
    if (mapRef.current.get(sessionId) === controller) {
      mapRef.current.delete(sessionId);
    }
  }, []);

  const abortSessionController = useCallback((sessionId: string): void => {
    const existing = mapRef.current.get(sessionId);
    if (existing !== undefined) {
      mapRef.current.delete(sessionId);
      existing.abort();
    }
  }, []);

  const abortAllSessionControllers = useCallback((): void => {
    for (const controller of mapRef.current.values()) {
      controller.abort();
    }
    mapRef.current.clear();
  }, []);

  return {
    registerSessionController,
    releaseSessionController,
    abortSessionController,
    abortAllSessionControllers,
  };
}
