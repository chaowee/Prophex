/** 把 `/messages` 投影落到会话状态。从 `use-chat-session` 抽出以守住行数预算。 */

import { useCallback, type Dispatch, type RefObject, type SetStateAction } from "react";

import type { ChatMessagesResponse, ChatUiGenerating, ChatUiItem } from "./chat-client";
import type { ChatContextUsage } from "./chat-context-types";
import { applyLiveBaseline, emptyDraft, type ChatStreamStatus, type ChatStreamingDraft } from "./chat-stream";

export function useChatProjection({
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
}: {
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
}) {
  return useCallback(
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
      setItems,
      setIsLoadingMessages,
      setIsStopping,
      setReferencedReports,
      setRetryableTurnId,
      setStreamStatus,
      setStreaming,
      startReplayRef,
    ],
  );
}
