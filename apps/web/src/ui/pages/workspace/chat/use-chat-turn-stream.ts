/** 活跃会话与后台会话的 SSE 流打开、重连续传与控制器中止生命周期。 */

import {
  useCallback,
  useEffect,
  useRef,
  type Dispatch,
  type MutableRefObject,
  type RefObject,
  type SetStateAction,
} from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";
import { openChatReplayStream } from "./chat-client";
import type { ChatContextUsage } from "./chat-context-types";
import { createTurnStartGate, emptyDraft, type ChatStreamStatus, type ChatStreamingDraft } from "./chat-stream";
import {
  consumeSessionStream,
  createSseDeltaBatcher,
  routeActiveSseEvent,
  scheduleStreamReconnect,
  useSessionStreamControllers,
  type SseDeltaBatcher,
} from "./chat-stream-controllers";
import type { ChatSseLine, ChatUiItem, ChatUiUserMessage } from "./chat-types";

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
  const t = useT();
  const reconnectTimerRef = useRef<number | null>(null);
  const finalizedTurnRef = useRef<string | null>(null);
  const overflowedRef = useRef(false);
  const sawTurnEndRef = useRef(false);
  const deltaBatcherRef = useRef<SseDeltaBatcher | null>(null);
  const scheduleReconnectRef = useRef<(sessionId: string, epoch: number) => void>(() => {});
  const { registerSessionController, releaseSessionController, abortSessionController, abortAllSessionControllers } =
    useSessionStreamControllers();

  const ensureDeltaBatcher = useCallback(() => {
    if (deltaBatcherRef.current === null) {
      deltaBatcherRef.current = createSseDeltaBatcher(setStreaming, setStreamError, setStreamNotice);
    }
    return deltaBatcherRef.current;
  }, [setStreamError, setStreamNotice, setStreaming]);

  const stopStream = useCallback(() => {
    deltaBatcherRef.current?.cancel();
    const active = streamRef.current;
    if (active !== null) {
      releaseSessionController(active.sessionId, active.controller);
      active.controller.abort();
      streamRef.current = null;
    }
    if (reconnectTimerRef.current !== null) {
      window.clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
  }, [releaseSessionController, streamRef]);

  const consumeStream = useCallback(
    (
      promise: Promise<number | null>,
      sessionId: string,
      epoch: number,
      controller: AbortController,
      recoverPrematureEnd: boolean,
    ) =>
      consumeSessionStream({
        promise,
        sessionId,
        epoch,
        controller,
        recoverPrematureEnd,
        isCurrent,
        overflowedRef,
        sawTurnEndRef,
        scheduleReconnect: (sid, ep) => scheduleReconnectRef.current(sid, ep),
        finalize: (sid, ep) => finalizeRef.current(sid, ep),
        releaseSessionController,
        setStreamError,
        setStreaming,
        setStreamStatus,
        setIsStopping,
        onBeforeSettle: () => deltaBatcherRef.current?.flush(),
        onCancelPending: () => deltaBatcherRef.current?.cancel(),
      }),
    [finalizeRef, isCurrent, releaseSessionController, setIsStopping, setStreamError, setStreamStatus, setStreaming],
  );

  const scheduleReconnect = useCallback(
    (sessionId: string, epoch: number) =>
      scheduleStreamReconnect({
        sessionId,
        epoch,
        isCurrent,
        reconnectAttemptsRef,
        reconnectTimerRef,
        setStreamStatus,
        reload: (sid, ep) => loadRef.current(sid, ep),
      }),
    [isCurrent, loadRef, reconnectAttemptsRef, setStreamStatus],
  );
  scheduleReconnectRef.current = scheduleReconnect;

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
      isCurrent,
      reconnectAttemptsRef,
      refreshSessions,
      registerSessionController,
      setContext,
      setStreamError,
      setStreamNotice,
      setStreamStatus,
      setStreaming,
      stopStream,
      streamRef,
    ],
  );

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
      ensureDeltaBatcher,
      epochRef,
      finalizeRef,
      isCurrent,
      reconnectAttemptsRef,
      refreshSessions,
      registerSessionController,
      releaseSessionController,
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

  const stopStreamIfSession = useCallback(
    (sessionId: string) => {
      abortSessionController(sessionId);
      if (streamRef.current?.sessionId === sessionId) stopStream();
    },
    [abortSessionController, stopStream, streamRef],
  );

  useEffect(
    () => () => {
      deltaBatcherRef.current?.cancel();
      abortAllSessionControllers();
    },
    [abortAllSessionControllers],
  );

  return { stopStream, startReplayStream, openTurnStream, stopStreamIfSession };
}
