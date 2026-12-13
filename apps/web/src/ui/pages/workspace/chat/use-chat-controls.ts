/** 会话停止/重连两个用户动作。从 `use-chat-session` 抽出，避免状态机文件超预算。 */

import { useCallback, useEffect, useRef, type RefObject } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { stopChatTurn } from "./chat-client";
import type { ChatStreamStatus } from "./chat-stream";

const STOP_PROJECTION_FALLBACK_MS = 3_000;

export function useChatControls({
  activeSessionIdRef,
  epochRef,
  reconnectAttemptsRef,
  isStopping,
  setIsStopping,
  setError,
  setStreamStatus,
  isCurrent,
  finalizeProjection,
  loadProjection,
}: {
  activeSessionIdRef: RefObject<string | null>;
  epochRef: RefObject<number>;
  reconnectAttemptsRef: RefObject<number>;
  isStopping: boolean;
  setIsStopping: (value: boolean) => void;
  setError: (fact: ErrorFact | null) => void;
  setStreamStatus: (status: ChatStreamStatus) => void;
  isCurrent: (sessionId: string, epoch: number) => boolean;
  finalizeProjection: (sessionId: string, epoch: number) => Promise<void>;
  loadProjection: (sessionId: string, epoch: number) => Promise<void>;
}) {
  const stopFallbackTimerRef = useRef<number | null>(null);
  const isStoppingRef = useRef(isStopping);
  isStoppingRef.current = isStopping;

  const clearStopFallback = useCallback(() => {
    if (stopFallbackTimerRef.current !== null) {
      window.clearTimeout(stopFallbackTimerRef.current);
      stopFallbackTimerRef.current = null;
    }
  }, []);

  useEffect(() => {
    if (!isStopping) clearStopFallback();
  }, [clearStopFallback, isStopping]);

  useEffect(() => clearStopFallback, [clearStopFallback]);

  const stop = useCallback(async () => {
    const sessionId = activeSessionIdRef.current;
    if (sessionId === null || isStopping) return;
    const epoch = epochRef.current;
    clearStopFallback();
    setIsStopping(true);
    try {
      await stopChatTurn(sessionId);
      // 服务器应在流上发 turn_end；流若已断且仍处于停止等待，才兜底重取投影（防止覆盖随后开启的新一轮）。
      stopFallbackTimerRef.current = window.setTimeout(() => {
        stopFallbackTimerRef.current = null;
        if (isStoppingRef.current && isCurrent(sessionId, epoch)) {
          void finalizeProjection(sessionId, epoch);
        }
      }, STOP_PROJECTION_FALLBACK_MS);
    } catch (err) {
      clearStopFallback();
      setIsStopping(false);
      setError(gatewayErrorFact(err, "会话"));
      if (isCurrent(sessionId, epoch)) void finalizeProjection(sessionId, epoch);
    }
  }, [
    activeSessionIdRef,
    clearStopFallback,
    epochRef,
    finalizeProjection,
    isCurrent,
    isStopping,
    setError,
    setIsStopping,
  ]);

  const retryConnection = useCallback(() => {
    const sessionId = activeSessionIdRef.current;
    if (sessionId === null) return;
    clearStopFallback();
    reconnectAttemptsRef.current = 0;
    setStreamStatus("reconnecting");
    void loadProjection(sessionId, epochRef.current);
  }, [activeSessionIdRef, clearStopFallback, epochRef, loadProjection, reconnectAttemptsRef, setStreamStatus]);

  return { stop, retryConnection };
}
