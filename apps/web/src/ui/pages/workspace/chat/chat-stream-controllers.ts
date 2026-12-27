/**
 * 按 sessionId 追踪在飞 SSE 流的 AbortController，确保后台流在关页签、删会话、
 * 流交接或面板卸载时都被及时中止，不留孤儿长连接。
 */

import { useCallback, useRef, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import { gatewayErrorFact, GatewayRequestError, type ErrorFact } from "@/ui/lib/gateway-client";
import type { PollScheduler } from "@/ui/lib/use-polling";
import type { ChatSseLine } from "@/ui/domains/chat/chat-types";
import type { ChatContextUsage } from "@/ui/domains/chat/chat-context-types";
import { applySseLine, emptyDraft, type ChatStreamStatus, type ChatStreamingDraft } from "./chat-stream";

function isNonRetryableStreamError(error: unknown): boolean {
  if (!(error instanceof GatewayRequestError) || typeof error.status !== "number") {
    return false;
  }
  return (
    error.status === 401 || error.status === 403 || error.status === 404 || error.status === 409 || error.status === 422
  );
}

export interface SseDeltaBatcher {
  enqueue(line: ChatSseLine): void;
  flush(): void;
  cancel(): void;
}

const NOOP_ERROR = (): void => undefined;
const NOOP_NOTICE = (): void => undefined;

function commitSseLines(
  batch: ChatSseLine[],
  setStreaming: Dispatch<SetStateAction<ChatStreamingDraft | null>>,
  setStreamError: Dispatch<SetStateAction<ErrorFact | null>>,
  setStreamNotice: Dispatch<SetStateAction<string | null>>,
  allowInitWhenNull: boolean,
): void {
  if (batch.length === 0) return;
  const errors: ErrorFact[] = [];
  const notices: string[] = [];
  const draftLines: ChatSseLine[] = [];
  for (const item of batch) {
    if (item.event.type === "notice") {
      notices.push(item.event.message);
    } else if (item.event.type === "error") {
      if (item.event.recoverable) {
        notices.push(item.event.message || item.event.code);
      } else {
        errors.push(
          item.event.message
            ? gatewayErrorFact(new Error(item.event.message), "会话")
            : { kind: "key", zh: item.event.code },
        );
      }
    } else {
      draftLines.push(item);
    }
  }
  if (draftLines.length > 0) {
    setStreaming((current) => {
      if (current === null && !allowInitWhenNull) return null;
      let next = current ?? emptyDraft();
      for (const item of draftLines) {
        next = applySseLine(next, item, NOOP_ERROR, NOOP_NOTICE);
      }
      return next;
    });
  }
  for (const notice of notices) setStreamNotice(notice);
  for (const error of errors) setStreamError(error);
}

/**
 * 首包直通、同帧合批的 SSE 增量调度器：首个 delta 零延迟上屏，同一动画帧内后续连续
 * token 合并为一次 React 状态提交；遇到非增量事件或流收口时立即同步冲刷以保序。
 */
export function createSseDeltaBatcher(
  setStreaming: Dispatch<SetStateAction<ChatStreamingDraft | null>>,
  setStreamError: Dispatch<SetStateAction<ErrorFact | null>>,
  setStreamNotice: Dispatch<SetStateAction<string | null>>,
): SseDeltaBatcher {
  let pending: ChatSseLine[] = [];
  let rafId: number | null = null;
  let frameArmed = false;

  const commitBatch = (batch: ChatSseLine[]) => {
    commitSseLines(batch, setStreaming, setStreamError, setStreamNotice, false);
  };

  const flush = () => {
    if (rafId !== null) {
      window.cancelAnimationFrame(rafId);
      rafId = null;
    }
    frameArmed = false;
    if (pending.length === 0) return;
    const batch = pending;
    pending = [];
    commitBatch(batch);
  };

  const cancel = () => {
    if (rafId !== null) {
      window.cancelAnimationFrame(rafId);
      rafId = null;
    }
    frameArmed = false;
    pending = [];
  };

  const enqueue = (line: ChatSseLine) => {
    const isDelta = line.event.type === "text_delta" || line.event.type === "thinking_delta";
    if (!isDelta) {
      pending.push(line);
      flush();
      return;
    }
    if (!frameArmed) {
      commitBatch([line]);
      frameArmed = true;
      rafId = window.requestAnimationFrame(() => {
        rafId = null;
        frameArmed = false;
        if (pending.length === 0) return;
        const batch = pending;
        pending = [];
        commitBatch(batch);
      });
      return;
    }
    pending.push(line);
  };

  return { enqueue, flush, cancel };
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
  deltaBatcher,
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
  deltaBatcher?: SseDeltaBatcher;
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
    deltaBatcher?.flush();
    setContext(line.event);
    return;
  }
  if (line.event.type === "turn_start") {
    setStreamStatus("streaming");
    reconnectAttemptsRef.current = 0;
  }
  if (line.event.type === "turn_end") {
    deltaBatcher?.flush();
    sawTurnEndRef.current = true;
    if (finalizedTurnRef.current !== line.event.turn_id) {
      finalizedTurnRef.current = line.event.turn_id;
      onFinalizeTurn();
    }
    return;
  }
  if (deltaBatcher) {
    deltaBatcher.enqueue(line);
    return;
  }
  commitSseLines([line], setStreaming, setStreamError, setStreamNotice, true);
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
  onBeforeSettle,
  onCancelPending,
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
  onBeforeSettle?: () => void;
  onCancelPending?: () => void;
}): Promise<void> {
  try {
    await promise;
    if (controller.signal.aborted || !isCurrent(sessionId, epoch)) return;
    onBeforeSettle?.();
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
    onCancelPending?.();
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
  scheduler,
  setStreamStatus,
  reload,
}: {
  sessionId: string;
  epoch: number;
  isCurrent: (sessionId: string, epoch: number) => boolean;
  reconnectAttemptsRef: MutableRefObject<number>;
  reconnectTimerRef: MutableRefObject<(() => void) | null>;
  scheduler: PollScheduler;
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
  // 后台会话的流重连不随标签页隐藏停摆；网关明确离线时暂停，恢复在线后立即续传。
  reconnectTimerRef.current = scheduler.scheduleTimeout(
    () => {
      reconnectTimerRef.current = null;
      if (isCurrent(sessionId, epoch)) void reload(sessionId, epoch);
    },
    delay,
    { pauseWhenHidden: false, pauseWhenGatewayOffline: true, runOnResume: true },
  );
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
