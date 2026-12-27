/** 活动会话的消息与流。
 *
 * 这里只认 `activeSessionId`，不拥有会话列表或页签。
 * 切页签时 abort 当前流、推进 epoch、重载目标会话投影；旧会话的流/回调不能套到新会话。
 * 面板隐藏不改变 activeSessionId，所以流会继续；服务端 turn 本来就不依赖连接。
 * 投影落盘在 `use-chat-projection`、SSE 流消费在 `use-chat-turn-stream`、出站发送在 `use-chat-turn-send`。
 */

import { useCallback, useEffect, useRef, useState } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import type { ChatContextUsage } from "@/ui/domains/chat/chat-context-types";
import type { ChatStreamStatus, ChatStreamingDraft } from "./chat-stream";
import type { ChatSend, ChatSendToSession, ChatTurnContext, ChatUiItem } from "@/ui/domains/chat/chat-types";
import { useChatControls } from "./use-chat-controls";
import { useChatProjection } from "./use-chat-projection";
import { useChatTurnSend } from "./use-chat-turn-send";
import { useChatTurnStream } from "./use-chat-turn-stream";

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
  clearStreamNotice: () => void;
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
  const reconnectAttemptsRef = useRef(0);
  const finalizeRef = useRef<(sessionId: string, epoch: number) => Promise<void>>(async () => {});
  const loadRef = useRef<(sessionId: string, epoch: number) => Promise<void>>(async () => {});
  const startReplayRef = useRef<(sessionId: string, afterSeq: number, epoch: number) => void>(() => {});
  /** 草稿晋升后的第一次进入目标会话由发送编排显式绑定；绑定到 id，见 use-chat-turn-send。 */
  const skipSessionEffectRef = useRef<string | null>(null);

  const isCurrent = useCallback(
    (sessionId: string, epoch: number) => activeSessionIdRef.current === sessionId && epochRef.current === epoch,
    [],
  );

  const { finalizeProjection, loadProjection, retryProjection } = useChatProjection({
    activeSessionIdRef,
    epochRef,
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
    setStreamNotice,
    setProjectionError,
  });

  const { stopStream, startReplayStream, openTurnStream, stopStreamIfSession } = useChatTurnStream({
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
  });

  finalizeRef.current = finalizeProjection;
  loadRef.current = loadProjection;
  startReplayRef.current = startReplayStream;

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

  const clearStreamError = useCallback(() => setStreamError(null), []);
  const clearStreamNotice = useCallback(() => setStreamNotice(null), []);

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
    clearStreamNotice,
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
