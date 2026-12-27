/** 活跃会话与后台会话的 SSE 流打开、重连续传与控制器中止生命周期。 */

import type { Dispatch, MutableRefObject, RefObject, SetStateAction } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import type { ChatContextUsage } from "@/ui/domains/chat/chat-context-types";
import type { ChatStreamStatus, ChatStreamingDraft } from "./chat-stream";
import type { ChatUiItem } from "@/ui/domains/chat/chat-types";
import { useChatOpenTurnStream } from "./use-chat-open-turn-stream";
import { useChatReplayStream } from "./use-chat-replay-stream";
import { useChatTurnStreamRuntime } from "./use-chat-turn-stream-runtime";

export function useChatTurnStream({
  activeSessionIdRef,
  epochRef,
  streamRef,
  reconnectAttemptsRef,
  finalizeRef,
  loadRef,
  isCurrent,
  refreshSessions,
  streaming,
  setItems,
  setRetryableTurnId,
  setContext,
  setStreaming,
  setStreamStatus,
  setIsStopping,
  setStreamError,
  setStreamNotice,
}: {
  activeSessionIdRef: RefObject<string | null>;
  epochRef: RefObject<number>;
  streamRef: MutableRefObject<{ sessionId: string; epoch: number; controller: AbortController } | null>;
  reconnectAttemptsRef: MutableRefObject<number>;
  finalizeRef: RefObject<(sessionId: string, epoch: number) => Promise<void>>;
  loadRef: RefObject<(sessionId: string, epoch: number) => Promise<void>>;
  isCurrent: (sessionId: string, epoch: number) => boolean;
  refreshSessions: () => Promise<unknown>;
  streaming: ChatStreamingDraft | null;
  setItems: Dispatch<SetStateAction<ChatUiItem[]>>;
  setRetryableTurnId: Dispatch<SetStateAction<string | null>>;
  setContext: Dispatch<SetStateAction<ChatContextUsage | null>>;
  setStreaming: Dispatch<SetStateAction<ChatStreamingDraft | null>>;
  setStreamStatus: Dispatch<SetStateAction<ChatStreamStatus>>;
  setIsStopping: Dispatch<SetStateAction<boolean>>;
  setStreamError: Dispatch<SetStateAction<ErrorFact | null>>;
  setStreamNotice: Dispatch<SetStateAction<string | null>>;
}) {
  const runtime = useChatTurnStreamRuntime({
    streamRef,
    reconnectAttemptsRef,
    finalizeRef,
    loadRef,
    isCurrent,
    setStreaming,
    setStreamStatus,
    setIsStopping,
    setStreamError,
    setStreamNotice,
  });

  const startReplayStream = useChatReplayStream({
    runtime,
    isCurrent,
    refreshSessions,
    setContext,
    setStreamError,
    setStreamNotice,
    setStreamStatus,
    setStreaming,
  });

  const openTurnStream = useChatOpenTurnStream({
    runtime,
    activeSessionIdRef,
    epochRef,
    isCurrent,
    streaming,
    refreshSessions,
    setItems,
    setRetryableTurnId,
    setIsStopping,
    setContext,
    setStreamError,
    setStreamNotice,
    setStreamStatus,
    setStreaming,
  });

  return {
    stopStream: runtime.stopStream,
    startReplayStream,
    openTurnStream,
    stopStreamIfSession: runtime.stopStreamIfSession,
  };
}
