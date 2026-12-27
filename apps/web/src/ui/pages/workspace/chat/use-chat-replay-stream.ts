import { useCallback, type Dispatch, type SetStateAction } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import type { ChatContextUsage } from "@/ui/domains/chat/chat-context-types";
import { openChatReplayStream } from "@/ui/domains/chat/chat-client";
import type { ChatSseLine } from "@/ui/domains/chat/chat-types";
import type { ChatStreamStatus, ChatStreamingDraft } from "./chat-stream";
import { routeActiveSseEvent } from "./chat-stream-controllers";
import type { ChatTurnStreamRuntime } from "./use-chat-turn-stream-runtime";

export function useChatReplayStream({
  runtime,
  isCurrent,
  refreshSessions,
  setContext,
  setStreamError,
  setStreamNotice,
  setStreamStatus,
  setStreaming,
}: {
  runtime: ChatTurnStreamRuntime;
  isCurrent: (sessionId: string, epoch: number) => boolean;
  refreshSessions: () => Promise<unknown>;
  setContext: Dispatch<SetStateAction<ChatContextUsage | null>>;
  setStreamError: Dispatch<SetStateAction<ErrorFact | null>>;
  setStreamNotice: Dispatch<SetStateAction<string | null>>;
  setStreamStatus: Dispatch<SetStateAction<ChatStreamStatus>>;
  setStreaming: Dispatch<SetStateAction<ChatStreamingDraft | null>>;
}) {
  const {
    streamRef,
    reconnectAttemptsRef,
    finalizedTurnRef,
    overflowedRef,
    sawTurnEndRef,
    finalizeRef,
    ensureDeltaBatcher,
    stopStream,
    consumeStream,
    registerSessionController,
  } = runtime;

  const startReplayStream = useCallback(
    (sessionId: string, afterSeq: number, epoch: number) => {
      if (!isCurrent(sessionId, epoch)) return;
      stopStream();
      overflowedRef.current = false;
      sawTurnEndRef.current = false;
      const controller = registerSessionController(sessionId);
      streamRef.current = { sessionId, epoch, controller };
      const batcher = ensureDeltaBatcher();
      const onEvent = (line: ChatSseLine) => {
        if (!isCurrent(sessionId, epoch)) return;
        routeActiveSseEvent({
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
          deltaBatcher: batcher,
          onFinalizeTurn: () => {
            stopStream();
            void finalizeRef.current(sessionId, epoch);
            void refreshSessions();
          },
        });
      };
      const promise = openChatReplayStream(sessionId, afterSeq, onEvent, controller.signal);
      void consumeStream(promise, sessionId, epoch, controller, false);
    },
    [
      consumeStream,
      ensureDeltaBatcher,
      finalizeRef,
      finalizedTurnRef,
      isCurrent,
      overflowedRef,
      reconnectAttemptsRef,
      refreshSessions,
      registerSessionController,
      sawTurnEndRef,
      setContext,
      setStreamError,
      setStreamNotice,
      setStreamStatus,
      setStreaming,
      stopStream,
      streamRef,
    ],
  );

  return startReplayStream;
}
