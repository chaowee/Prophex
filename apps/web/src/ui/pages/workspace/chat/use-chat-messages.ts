/** 活动会话的消息与流。
 *
 * 从 `use-chat-session` 抽出：这里只认 `activeSessionId`，不拥有会话列表或页签。
 * 切页签时 abort 当前流、推进 epoch、重载目标会话投影；旧会话的流/回调不能套到新会话。
 * 面板隐藏不改变 activeSessionId，所以流会继续；服务端 turn 本来就不依赖连接。
 * 出站发送原语（含草稿首条 `sendToSession`）拆在 `use-chat-turn-send`。
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";
import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import {
  fetchChatMessages,
  openChatReplayStream,
  type ChatSend,
  type ChatSendToSession,
  type ChatSseLine,
  type ChatTurnContext,
  type ChatUiItem,
  type ChatUiUserMessage,
} from "./chat-client";
import type { ChatContextUsage } from "./chat-context-types";
import { useChatControls } from "./use-chat-controls";
import {
  consumeSessionStream,
  routeActiveSseEvent,
  scheduleStreamReconnect,
  useSessionStreamControllers,
} from "./chat-stream-controllers";
import { useChatProjection } from "./use-chat-projection";
import { useChatTurnSend } from "./use-chat-turn-send";
import { createTurnStartGate, emptyDraft, type ChatStreamStatus, type ChatStreamingDraft } from "./chat-stream";

interface UseChatMessagesResult {
  items: ChatUiItem[];
  referencedReports: Record<string, string>;
  retryableTurnId: string | null;
  context: ChatContextUsage | null;
  streaming: ChatStreamingDraft | null;
  streamStatus: ChatStreamStatus;
  isStopping: boolean;
  isLoadingMessages: boolean;
  streamError: ErrorFact | null;
  /** 可恢复的传输提示（如 stream_overflow）；恢复后自动消失，不占终态错误位。 */
  streamNotice: string | null;
  projectionError: ErrorFact | null;
  clearStreamError: () => void;
  retryProjection: () => void;
  send: ChatSend;
  /** 草稿首条消息：显式指定新建会话 ID。 */
  sendToSession: ChatSendToSession;
  /** 草稿晋升的同步绑定：必须在上传 await 之前调用，见 use-chat-turn-send。 */
  armDraftBinding: (sessionId: string) => void;
  /** 草稿首条消息失败且已回滚：清掉本次乐观项/流状态，不重取投影。 */
  discardFirstSend: (sessionId: string) => void;
  /** 关闭页签或清理失效会话时中止该会话在飞流（含后台流）。 */
  abortSessionStream: (sessionId: string) => void;
  retryLastTurn: () => Promise<void>;
  editLastTurn: (content: string, turnContext?: ChatTurnContext) => Promise<void>;
  stop: () => Promise<void>;
  retryConnection: () => void;
}

export function useChatMessages({
  activeSessionId,
  enabled,
  refreshSessions,
}: {
  activeSessionId: string | null;
  enabled: boolean;
  refreshSessions: () => Promise<unknown>;
}): UseChatMessagesResult {
  const t = useT();
  const [items, setItems] = useState<ChatUiItem[]>([]);
  const [referencedReports, setReferencedReports] = useState<Record<string, string>>({});
  const [retryableTurnId, setRetryableTurnId] = useState<string | null>(null);
  const [context, setContext] = useState<ChatContextUsage | null>(null);
  const [streaming, setStreaming] = useState<ChatStreamingDraft | null>(null);
  const [streamStatus, setStreamStatus] = useState<ChatStreamStatus>("idle");
  const [isStopping, setIsStopping] = useState(false);
  const [isLoadingMessages, setIsLoadingMessages] = useState(false);
  const [streamError, setStreamError] = useState<ErrorFact | null>(null);
  const [streamNotice, setStreamNotice] = useState<string | null>(null);
  const [projectionError, setProjectionError] = useState<ErrorFact | null>(null);

  const activeSessionIdRef = useRef<string | null>(activeSessionId);
  const epochRef = useRef(0);
  const streamRef = useRef<{ sessionId: string; epoch: number; controller: AbortController } | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const reconnectAttemptsRef = useRef(0);
  const finalizedTurnRef = useRef<string | null>(null);
  const overflowedRef = useRef(false);
  const sawTurnEndRef = useRef(false);
  const finalizeRef = useRef<(sessionId: string, epoch: number) => Promise<void>>(async () => {});
  const loadRef = useRef<(sessionId: string, epoch: number) => Promise<void>>(async () => {});
  const startReplayRef = useRef<(sessionId: string, afterSeq: number, epoch: number) => void>(() => {});
  const scheduleReconnectRef = useRef<(sessionId: string, epoch: number) => void>(() => {});
  /** 草稿晋升后的第一次进入目标会话由发送编排显式绑定；绑定到 id，见 use-chat-turn-send。 */
  const skipSessionEffectRef = useRef<string | null>(null);
  const { registerSessionController, releaseSessionController, abortSessionController, abortAllSessionControllers } =
    useSessionStreamControllers();

  const isCurrent = useCallback(
    (sessionId: string, epoch: number) => activeSessionIdRef.current === sessionId && epochRef.current === epoch,
    [],
  );

  const stopStream = useCallback(() => {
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
  }, [releaseSessionController]);

  const applyProjection = useChatProjection({
    isCurrent,
    startReplayRef,
    setItems,
    setReferencedReports,
    setRetryableTurnId,
    setContext,
    setStreaming,
    setStreamStatus,
    setIsLoadingMessages,
    setIsStopping,
  });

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
      }),
    [isCurrent, releaseSessionController],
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
    [isCurrent],
  );

  const startReplayStream = useCallback(
    (sessionId: string, afterSeq: number, epoch: number) => {
      if (!isCurrent(sessionId, epoch)) return;
      stopStream();
      overflowedRef.current = false;
      sawTurnEndRef.current = false;
      const controller = registerSessionController(sessionId);
      streamRef.current = { sessionId, epoch, controller };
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
    [consumeStream, isCurrent, refreshSessions, registerSessionController, stopStream],
  );

  const finalizeProjection = useCallback(
    async (sessionId: string, epoch: number) => {
      try {
        const projection = await fetchChatMessages(sessionId);
        if (!isCurrent(sessionId, epoch)) return;
        applyProjection(projection, sessionId, epoch, false);
        setStreamNotice(null);
      } catch (err) {
        if (!isCurrent(sessionId, epoch)) return;
        setProjectionError(gatewayErrorFact(err, "会话"));
        setStreaming(null);
        setStreamStatus("idle");
        setIsLoadingMessages(false);
        setIsStopping(false);
      }
    },
    [applyProjection, isCurrent],
  );

  const loadProjection = useCallback(
    async (sessionId: string, epoch: number) => {
      if (!isCurrent(sessionId, epoch)) return;
      setIsLoadingMessages(true);
      setProjectionError(null);
      try {
        const projection = await fetchChatMessages(sessionId);
        if (!isCurrent(sessionId, epoch)) return;
        applyProjection(projection, sessionId, epoch, true);
        setStreamNotice(null);
      } catch (err) {
        if (!isCurrent(sessionId, epoch)) return;
        setProjectionError(gatewayErrorFact(err, "会话"));
        setIsLoadingMessages(false);
      }
    },
    [applyProjection, isCurrent],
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
          onFinalizeTurn: () => {
            stopStream();
            void finalizeProjection(sessionId, epoch);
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
            setStreamError(gatewayErrorFact(err, "会话"));
            if (!turnStartedOnServer && onBeforeStartFailure) {
              onBeforeStartFailure();
              setStreaming(null);
              setStreamStatus("idle");
            } else if (finalizeOnFailure) {
              void finalizeProjection(sessionId, epoch);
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
      consumeStream,
      finalizeProjection,
      isCurrent,
      refreshSessions,
      registerSessionController,
      releaseSessionController,
      stopStream,
      streaming,
      t,
    ],
  );

  const stopStreamIfSession = useCallback(
    (sessionId: string) => {
      abortSessionController(sessionId);
      if (streamRef.current?.sessionId === sessionId) stopStream();
    },
    [abortSessionController, stopStream],
  );

  const { send, sendToSession, armDraftBinding, discardFirstSend, retryLastTurn, editLastTurn } = useChatTurnSend({
    openTurnStream,
    activeSessionIdRef,
    skipSessionEffectRef,
    stopStreamIfSession,
    items,
    retryableTurnId,
    streaming,
    setItems,
    setRetryableTurnId,
    setStreaming,
    setStreamStatus,
    setIsStopping,
    setIsLoadingMessages,
    setStreamError,
    setProjectionError,
  });

  const { stop, retryConnection } = useChatControls({
    activeSessionIdRef,
    epochRef,
    reconnectAttemptsRef,
    isStopping,
    setIsStopping,
    setError: setStreamError,
    setStreamStatus,
    isCurrent,
    finalizeProjection,
    loadProjection,
  });

  finalizeRef.current = finalizeProjection;
  loadRef.current = loadProjection;
  startReplayRef.current = startReplayStream;
  scheduleReconnectRef.current = scheduleReconnect;

  // 活动会话变化：停旧流、推进 epoch、清空投影、取新投影。面板隐藏不触发——流继续。
  useEffect(() => {
    // 草稿首条发送：编排层已经显式绑定目标并开流，进入该会话的这一次不能再 abort/重拉。
    // 目标对不上（回滚、用户中途切走）就不吞——按普通切换处理。
    if (skipSessionEffectRef.current !== null) {
      const bound = skipSessionEffectRef.current === activeSessionId;
      skipSessionEffectRef.current = null;
      if (bound) {
        activeSessionIdRef.current = activeSessionId;
        return;
      }
    }
    // 已有流绑定到同一个活动会话：这是回调身份变化导致的重复执行，不是切换。
    if (activeSessionIdRef.current === activeSessionId && streamRef.current?.sessionId === activeSessionId) {
      return;
    }
    stopStream();
    epochRef.current += 1;
    const epoch = epochRef.current;
    activeSessionIdRef.current = activeSessionId;
    setItems([]);
    setReferencedReports({});
    setRetryableTurnId(null);
    setContext(null);
    setStreaming(null);
    setStreamStatus("idle");
    setIsStopping(false);
    setIsLoadingMessages(false);
    setStreamError(null);
    setStreamNotice(null);
    setProjectionError(null);
    if (!enabled || activeSessionId === null) return;
    void loadProjection(activeSessionId, epoch);
    return () => {
      stopStream();
      epochRef.current += 1;
    };
  }, [activeSessionId, enabled, loadProjection, stopStream]);

  useEffect(() => () => abortAllSessionControllers(), [abortAllSessionControllers]);

  const retryProjection = useCallback(() => {
    const sessionId = activeSessionIdRef.current;
    if (sessionId === null) return;
    void loadProjection(sessionId, epochRef.current);
  }, [loadProjection]);

  const clearStreamError = useCallback(() => setStreamError(null), []);

  return {
    items,
    referencedReports,
    retryableTurnId,
    context,
    streaming,
    streamStatus,
    isStopping,
    isLoadingMessages,
    streamError,
    streamNotice,
    projectionError,
    clearStreamError,
    retryProjection,
    send,
    sendToSession,
    armDraftBinding,
    discardFirstSend,
    abortSessionStream: stopStreamIfSession,
    retryLastTurn,
    editLastTurn,
    stop,
    retryConnection,
  };
}
