/** 出站 turn 的发送原语。
 *
 * 发送流程：普通发送、草稿首条发送（显式绑定目标会话）与首条失败
 * 的本地清理。SSE 生命周期、投影与重连仍由 `use-chat-messages` 持有。
 */

import type { Dispatch, MutableRefObject, SetStateAction } from "react";
import { useCallback } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import { openChatMessageStream } from "@/ui/domains/chat/chat-client";
import type { ChatTurnContext, ChatUiItem } from "@/ui/domains/chat/chat-types";
import type { ChatAttachmentModel, ChatUiUserMessage } from "@/generated/gateway-response-contracts";
import type { ChatStreamStatus, ChatStreamingDraft } from "./chat-stream";
import type { OpenTurnStream } from "./chat-turn-send-types";
import { useChatTurnRetryEdit } from "./use-chat-turn-retry-edit";

interface ChatTurnSendState {
  openTurnStream: OpenTurnStream;
  activeSessionIdRef: MutableRefObject<string | null>;
  /**
   * 草稿晋升后的第一次 activeSessionId 变化由本层显式绑定，effect 需跳过一次。
   * 绑定的是**目标会话 id**而不是布尔：编排里晋升与开流之间隔着上传 await，
   * effect 可能提前跑——布尔会让下一跳真切换被误吞，id 只吞"进入该会话"这一次。
   */
  skipSessionEffectRef: MutableRefObject<string | null>;
  stopStreamIfSession: (sessionId: string) => void;
  /** 当前投影的条目与可重试轮次：重试/编辑的先验与乐观删除都要读它们。 */
  items: ChatUiItem[];
  retryableTurnId: string | null;
  streaming: ChatStreamingDraft | null;
  setItems: Dispatch<SetStateAction<ChatUiItem[]>>;
  setRetryableTurnId: Dispatch<SetStateAction<string | null>>;
  setStreaming: Dispatch<SetStateAction<ChatStreamingDraft | null>>;
  setStreamStatus: Dispatch<SetStateAction<ChatStreamStatus>>;
  setIsStopping: Dispatch<SetStateAction<boolean>>;
  setIsLoadingMessages: Dispatch<SetStateAction<boolean>>;
  setStreamError: Dispatch<SetStateAction<ErrorFact | null>>;
  setProjectionError: Dispatch<SetStateAction<ErrorFact | null>>;
}

function optimisticUser(
  content: string,
  referencedReportIds: string[],
  attachments: ChatAttachmentModel[],
): ChatUiUserMessage {
  return {
    kind: "user",
    seq: Number.MAX_SAFE_INTEGER,
    message_id: `optimistic-${Date.now()}`,
    turn_id: "",
    content,
    referenced_report_ids: referencedReportIds,
    attachments,
    edited: false,
  };
}

export function useChatTurnSend({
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
}: ChatTurnSendState) {
  const send = useCallback(
    async (
      content: string,
      referencedReportIds: string[],
      attachments: ChatAttachmentModel[] = [],
      targetSessionId?: string,
      turnContext?: ChatTurnContext,
    ) => {
      const resolvedSessionId = targetSessionId ?? activeSessionIdRef.current ?? undefined;
      const attachmentIds = attachments.map((attachment) => attachment.attachment_id);
      const optimistic = optimisticUser(content, referencedReportIds, attachments);
      await openTurnStream({
        targetSessionId: resolvedSessionId,
        optimisticUser: optimistic,
        onBeforeStartFailure: () => {
          setItems((current) => current.filter((item) => item !== optimistic));
        },
        open: (sessionId, onEvent, signal) =>
          openChatMessageStream(
            sessionId,
            {
              content,
              referenced_report_ids: referencedReportIds,
              ...(attachmentIds.length > 0 ? { attachment_ids: attachmentIds } : {}),
              ...(turnContext?.workspaceSymbol ? { workspace_symbol: turnContext.workspaceSymbol } : {}),
              ...(turnContext?.workspaceTimeframe ? { workspace_timeframe: turnContext.workspaceTimeframe } : {}),
            },
            onEvent,
            signal,
          ),
      });
    },
    [activeSessionIdRef, openTurnStream, setItems],
  );

  /**
   * 草稿晋升的同步绑定：置 ref 与一次性 skip（绑定到目标会话 id）。
   *
   * 必须在上传 await 之前调用——promoteDraft 触发的 activeSessionId effect 可能在
   * 上传期间就 flush，skip 不在位它就会对新空会话做一次重置加重拉。
   */
  const armDraftBinding = useCallback(
    (sessionId: string) => {
      activeSessionIdRef.current = sessionId;
      skipSessionEffectRef.current = sessionId;
    },
    [activeSessionIdRef, skipSessionEffectRef],
  );

  /**
   * 草稿首条消息：目标会话由编排层创建并显式指定。
   *
   * 编排层已在上传 await 前完成绑定（`armDraftBinding`）；若上传期间用户已切到别的页签，
   * 此处不再篡改 `activeSessionIdRef`，而是以显式 `targetSessionId` 在后台发起该会话的流。
   */
  const sendToSession = useCallback(
    async (
      sessionId: string,
      content: string,
      referencedReportIds: string[],
      attachments: ChatAttachmentModel[] = [],
      turnContext?: ChatTurnContext,
    ) => {
      const attachmentIds = attachments.map((attachment) => attachment.attachment_id);
      if (activeSessionIdRef.current === null) {
        armDraftBinding(sessionId);
      }
      await openTurnStream({
        targetSessionId: sessionId,
        optimisticUser: optimisticUser(content, referencedReportIds, attachments),
        finalizeOnFailure: false,
        open: (target, onEvent, signal) =>
          openChatMessageStream(
            target,
            {
              content,
              referenced_report_ids: referencedReportIds,
              ...(attachmentIds.length > 0 ? { attachment_ids: attachmentIds } : {}),
              ...(turnContext?.workspaceSymbol ? { workspace_symbol: turnContext.workspaceSymbol } : {}),
              ...(turnContext?.workspaceTimeframe ? { workspace_timeframe: turnContext.workspaceTimeframe } : {}),
            },
            onEvent,
            signal,
          ),
      });
    },
    [activeSessionIdRef, armDraftBinding, openTurnStream],
  );

  /** 草稿首条消息失败且服务端行已回滚：清掉本次乐观项与流状态，草稿正文由上层保留。 */
  const discardFirstSend = useCallback(
    (sessionId: string) => {
      if (skipSessionEffectRef.current === sessionId) {
        skipSessionEffectRef.current = null;
      }
      stopStreamIfSession(sessionId);
      if (activeSessionIdRef.current !== null && activeSessionIdRef.current !== sessionId) {
        return;
      }
      setItems((current) =>
        current.filter((item) => !(item.kind === "user" && item.message_id.startsWith("optimistic-"))),
      );
      setStreaming(null);
      setStreamStatus("idle");
      setIsStopping(false);
      setIsLoadingMessages(false);
      setStreamError(null);
      setProjectionError(null);
    },
    [
      activeSessionIdRef,
      setItems,
      setIsLoadingMessages,
      setIsStopping,
      setProjectionError,
      setStreamError,
      setStreamStatus,
      setStreaming,
      skipSessionEffectRef,
      stopStreamIfSession,
    ],
  );

  const { retryLastTurn, editLastTurn } = useChatTurnRetryEdit({
    openTurnStream,
    activeSessionIdRef,
    items,
    retryableTurnId,
    streaming,
    setItems,
    setRetryableTurnId,
  });

  return { send, sendToSession, armDraftBinding, discardFirstSend, retryLastTurn, editLastTurn };
}
