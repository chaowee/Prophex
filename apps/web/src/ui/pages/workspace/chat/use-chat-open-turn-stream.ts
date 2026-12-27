import { useCallback, type Dispatch, type RefObject, type SetStateAction } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";
import type { ChatContextUsage } from "@/ui/domains/chat/chat-context-types";
import type { ChatSseLine, ChatUiItem } from "@/ui/domains/chat/chat-types";
import type { ChatUiUserMessage } from "@/generated/gateway-response-contracts";
import { createTurnStartGate, emptyDraft, type ChatStreamStatus, type ChatStreamingDraft } from "./chat-stream";
import { routeActiveSseEvent } from "./chat-stream-controllers";
import type { ChatTurnStreamRuntime } from "./use-chat-turn-stream-runtime";

export function useChatOpenTurnStream({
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
}: {
  runtime: ChatTurnStreamRuntime;
  activeSessionIdRef: RefObject<string | null>;
  epochRef: RefObject<number>;
  isCurrent: (sessionId: string, epoch: number) => boolean;
  streaming: ChatStreamingDraft | null;
  refreshSessions: () => Promise<unknown>;
  setItems: Dispatch<SetStateAction<ChatUiItem[]>>;
  setRetryableTurnId: Dispatch<SetStateAction<string | null>>;
  setIsStopping: Dispatch<SetStateAction<boolean>>;
  setContext: Dispatch<SetStateAction<ChatContextUsage | null>>;
  setStreamError: Dispatch<SetStateAction<ErrorFact | null>>;
  setStreamNotice: Dispatch<SetStateAction<string | null>>;
  setStreamStatus: Dispatch<SetStateAction<ChatStreamStatus>>;
  setStreaming: Dispatch<SetStateAction<ChatStreamingDraft | null>>;
}) {
  const t = useT();
  const {
    streamRef,
    reconnectAttemptsRef,
    finalizedTurnRef,
    overflowedRef,
    sawTurnEndRef,
    deltaBatcherRef,
    finalizeRef,
    ensureDeltaBatcher,
    stopStream,
    consumeStream,
    registerSessionController,
    releaseSessionController,
  } = runtime;

  const openTurnStream = useCallback(
    async ({
      targetSessionId,
      optimisticUser,
      open,
      finalizeOnFailure = true,
      onBeforeStartFailure,
    }: {
      targetSessionId?: string;
      optimisticUser: ChatUiUserMessage | null;
      open: (sessionId: string, onEvent: (line: ChatSseLine) => void, signal: AbortSignal) => Promise<number | null>;
      finalizeOnFailure?: boolean;
      onBeforeStartFailure?: () => void;
    }) => {
      const sessionId = targetSessionId ?? activeSessionIdRef.current;
      if (sessionId === null) throw new Error(t("请先新建会话"));
      const matchesActive = activeSessionIdRef.current === sessionId;
      if (matchesActive && streaming !== null) throw new Error(t("本轮还在生成，请先停止或等待完成"));
      const epoch = epochRef.current;
      if (matchesActive) {
        if (optimisticUser !== null) {
          setItems((current) => [...current, optimisticUser]);
        }
        setStreamError(null);
        setStreamNotice(null);
        setRetryableTurnId(null);
        finalizedTurnRef.current = null;
        setIsStopping(false);
        stopStream();
        overflowedRef.current = false;
        sawTurnEndRef.current = false;
        setStreaming(emptyDraft());
        setStreamStatus("connecting");
        reconnectAttemptsRef.current = 0;
      }
      const controller = registerSessionController(sessionId);
      if (matchesActive) {
        streamRef.current = { sessionId, epoch, controller };
      }

      const gate = createTurnStartGate();
      let turnStartedOnServer = false;
      let listed = false;
      const refreshListOnce = () => {
        if (listed) return;
        listed = true;
        void refreshSessions();
      };
      const batcher = ensureDeltaBatcher();
      const onEvent = (line: ChatSseLine) => {
        if (line.event.type === "turn_start" || line.event.type === "turn_end") {
          turnStartedOnServer = true;
          gate.markStarted();
        }
        if (line.event.type !== "error") refreshListOnce();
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
      const promise = open(sessionId, onEvent, controller.signal)
        .then((seq) => {
          turnStartedOnServer = true;
          gate.markStarted();
          return seq;
        })
        .catch((err: unknown) => {
          gate.failStarted(err);
          if (!controller.signal.aborted && isCurrent(sessionId, epoch)) {
            deltaBatcherRef.current?.cancel();
            setStreamError(gatewayErrorFact(err, "会话"));
            if (!turnStartedOnServer && onBeforeStartFailure) {
              onBeforeStartFailure();
              setStreaming(null);
              setStreamStatus("idle");
            } else if (finalizeOnFailure) {
              void finalizeRef.current(sessionId, epoch);
            }
          }
          throw err;
        });
      if (matchesActive) {
        void consumeStream(promise, sessionId, epoch, controller, true);
      } else {
        void promise
          .catch((err: unknown) => {
            logger.debug("background chat stream closed with error", { sessionId, error: String(err) });
          })
          .finally(() => {
            releaseSessionController(sessionId, controller);
          });
      }
      await gate.started;
    },
    [
      activeSessionIdRef,
      consumeStream,
      deltaBatcherRef,
      ensureDeltaBatcher,
      epochRef,
      finalizeRef,
      finalizedTurnRef,
      isCurrent,
      overflowedRef,
      reconnectAttemptsRef,
      refreshSessions,
      registerSessionController,
      releaseSessionController,
      sawTurnEndRef,
      setContext,
      setIsStopping,
      setItems,
      setRetryableTurnId,
      setStreamError,
      setStreamNotice,
      setStreamStatus,
      setStreaming,
      stopStream,
      streamRef,
      streaming,
      t,
    ],
  );

  return openTurnStream;
}
