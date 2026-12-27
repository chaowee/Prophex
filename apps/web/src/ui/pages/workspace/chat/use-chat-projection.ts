/** 把 `/messages` 投影落到会话状态，并封装首屏载入、轮次终稿对齐与投影重试。 */

import { useCallback, type Dispatch, type RefObject, type SetStateAction } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { fetchChatMessages } from "@/ui/domains/chat/chat-client";
import type { ChatContextUsage } from "@/ui/domains/chat/chat-context-types";
import { applyLiveBaseline, emptyDraft, type ChatStreamStatus, type ChatStreamingDraft } from "./chat-stream";
import type { ChatUiItem } from "@/ui/domains/chat/chat-types";
import type { ChatMessagesResponse, ChatUiGenerating } from "@/generated/gateway-response-contracts";

export function useChatProjection({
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
}: {
  activeSessionIdRef: RefObject<string | null>;
  epochRef: RefObject<number>;
  isCurrent: (sessionId: string, epoch: number) => boolean;
  startReplayRef: RefObject<(sessionId: string, afterSeq: number, epoch: number) => void>;
  setItems: Dispatch<SetStateAction<ChatUiItem[]>>;
  setReferencedReports: Dispatch<SetStateAction<Record<string, string>>>;
  setRetryableTurnId: Dispatch<SetStateAction<string | null>>;
  setContext: Dispatch<SetStateAction<ChatContextUsage | null>>;
  setStreaming: Dispatch<SetStateAction<ChatStreamingDraft | null>>;
  setStreamStatus: Dispatch<SetStateAction<ChatStreamStatus>>;
  setIsLoadingMessages: Dispatch<SetStateAction<boolean>>;
  setIsStopping: Dispatch<SetStateAction<boolean>>;
  setStreamNotice: Dispatch<SetStateAction<string | null>>;
  setProjectionError: Dispatch<SetStateAction<ErrorFact | null>>;
}) {
  const applyProjection = useCallback(
    (projection: ChatMessagesResponse, sessionId: string, epoch: number, allowReplay: boolean) => {
      if (!isCurrent(sessionId, epoch)) return;
      setItems(projection.items);
      setReferencedReports(projection.referenced_reports);
      setRetryableTurnId(projection.retryable_turn_id ?? null);
      setContext(projection.context ?? null);
      setIsLoadingMessages(false);
      const generatingItem = projection.items.find((item): item is ChatUiGenerating => item.kind === "generating");
      if (generatingItem !== undefined) {
        // 投影里的 live 基线先落进草稿；generating.seq 即活跃轮 turn/start 序号，即使本轮中途写入了更高 seq 的压缩分隔线也不漏重放工具事件。
        setStreaming((current) => applyLiveBaseline(current ?? emptyDraft(), generatingItem));
        setStreamStatus(allowReplay ? "reconnecting" : "stalled");
        if (allowReplay) startReplayRef.current(sessionId, generatingItem.seq, epoch);
        return;
      }
      setStreaming(null);
      setStreamStatus("idle");
      setIsStopping(false);
    },
    [
      isCurrent,
      setContext,
      setIsLoadingMessages,
      setIsStopping,
      setItems,
      setReferencedReports,
      setRetryableTurnId,
      setStreamStatus,
      setStreaming,
      startReplayRef,
    ],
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
    [
      applyProjection,
      isCurrent,
      setIsLoadingMessages,
      setIsStopping,
      setProjectionError,
      setStreamNotice,
      setStreamStatus,
      setStreaming,
    ],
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
        setStreamStatus((current) => (current === "reconnecting" ? "stalled" : current));
        setIsLoadingMessages(false);
      }
    },
    [applyProjection, isCurrent, setIsLoadingMessages, setProjectionError, setStreamNotice, setStreamStatus],
  );

  const retryProjection = useCallback(() => {
    const sessionId = activeSessionIdRef.current;
    if (sessionId === null) return;
    void loadProjection(sessionId, epochRef.current);
  }, [activeSessionIdRef, epochRef, loadProjection]);

  return { finalizeProjection, loadProjection, retryProjection };
}
