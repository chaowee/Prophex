import {
  useCallback,
  useEffect,
  useRef,
  type Dispatch,
  type MutableRefObject,
  type RefObject,
  type SetStateAction,
} from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import { usePollScheduler } from "@/ui/lib/use-polling";
import type { ChatStreamStatus, ChatStreamingDraft } from "./chat-stream";
import {
  consumeSessionStream,
  createSseDeltaBatcher,
  scheduleStreamReconnect,
  useSessionStreamControllers,
  type SseDeltaBatcher,
} from "./chat-stream-controllers";

function ensureDeltaBatcherRef(
  ref: MutableRefObject<SseDeltaBatcher | null>,
  setStreaming: Dispatch<SetStateAction<ChatStreamingDraft | null>>,
  setStreamError: Dispatch<SetStateAction<ErrorFact | null>>,
  setStreamNotice: Dispatch<SetStateAction<string | null>>,
): SseDeltaBatcher {
  if (ref.current === null) {
    ref.current = createSseDeltaBatcher(setStreaming, setStreamError, setStreamNotice);
  }
  return ref.current;
}

export interface ChatTurnStreamRuntime {
  streamRef: MutableRefObject<{ sessionId: string; epoch: number; controller: AbortController } | null>;
  reconnectAttemptsRef: MutableRefObject<number>;
  finalizedTurnRef: MutableRefObject<string | null>;
  overflowedRef: MutableRefObject<boolean>;
  sawTurnEndRef: MutableRefObject<boolean>;
  deltaBatcherRef: MutableRefObject<SseDeltaBatcher | null>;
  scheduleReconnectRef: MutableRefObject<(sessionId: string, epoch: number) => void>;
  finalizeRef: RefObject<(sessionId: string, epoch: number) => Promise<void>>;
  ensureDeltaBatcher: () => SseDeltaBatcher;
  stopStream: () => void;
  consumeStream: (
    promise: Promise<number | null>,
    sessionId: string,
    epoch: number,
    controller: AbortController,
    recoverPrematureEnd: boolean,
  ) => void;
  registerSessionController: (sessionId: string) => AbortController;
  releaseSessionController: (sessionId: string, controller: AbortController) => void;
  stopStreamIfSession: (sessionId: string) => void;
}

export function useChatTurnStreamRuntime({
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
}: {
  streamRef: MutableRefObject<{ sessionId: string; epoch: number; controller: AbortController } | null>;
  reconnectAttemptsRef: MutableRefObject<number>;
  finalizeRef: RefObject<(sessionId: string, epoch: number) => Promise<void>>;
  loadRef: RefObject<(sessionId: string, epoch: number) => Promise<void>>;
  isCurrent: (sessionId: string, epoch: number) => boolean;
  setStreaming: Dispatch<SetStateAction<ChatStreamingDraft | null>>;
  setStreamStatus: Dispatch<SetStateAction<ChatStreamStatus>>;
  setIsStopping: Dispatch<SetStateAction<boolean>>;
  setStreamError: Dispatch<SetStateAction<ErrorFact | null>>;
  setStreamNotice: Dispatch<SetStateAction<string | null>>;
}): ChatTurnStreamRuntime {
  const scheduler = usePollScheduler();
  const reconnectTimerRef = useRef<(() => void) | null>(null);
  const finalizedTurnRef = useRef<string | null>(null);
  const overflowedRef = useRef(false);
  const sawTurnEndRef = useRef(false);
  const deltaBatcherRef = useRef<SseDeltaBatcher | null>(null);
  const scheduleReconnectRef = useRef<(sessionId: string, epoch: number) => void>(() => {});
  const { registerSessionController, releaseSessionController, abortSessionController, abortAllSessionControllers } =
    useSessionStreamControllers();

  const ensureDeltaBatcher = useCallback(
    () => ensureDeltaBatcherRef(deltaBatcherRef, setStreaming, setStreamError, setStreamNotice),
    [setStreamError, setStreamNotice, setStreaming],
  );

  const stopStream = useCallback(() => {
    deltaBatcherRef.current?.cancel();
    const active = streamRef.current;
    if (active !== null) {
      releaseSessionController(active.sessionId, active.controller);
      active.controller.abort();
      streamRef.current = null;
    }
    if (reconnectTimerRef.current !== null) {
      reconnectTimerRef.current();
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
        scheduler,
        setStreamStatus,
        reload: (sid, ep) => loadRef.current(sid, ep),
      }),
    [isCurrent, loadRef, reconnectAttemptsRef, scheduler, setStreamStatus],
  );
  scheduleReconnectRef.current = scheduleReconnect;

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

  return {
    streamRef,
    reconnectAttemptsRef,
    finalizedTurnRef,
    overflowedRef,
    sawTurnEndRef,
    deltaBatcherRef,
    scheduleReconnectRef,
    finalizeRef,
    ensureDeltaBatcher,
    stopStream,
    consumeStream,
    registerSessionController,
    releaseSessionController,
    stopStreamIfSession,
  };
}
