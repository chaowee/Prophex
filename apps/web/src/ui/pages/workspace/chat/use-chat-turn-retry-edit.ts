import type { Dispatch, MutableRefObject, SetStateAction } from "react";
import { useCallback } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { editChatTurn, retryChatTurn } from "@/ui/domains/chat/chat-client";
import type { ChatTurnContext, ChatUiItem } from "@/ui/domains/chat/chat-types";
import type { ChatUiUserMessage } from "@/generated/gateway-response-contracts";
import type { ChatStreamingDraft } from "./chat-stream";
import type { OpenTurnStream } from "./chat-turn-send-types";

export function useChatTurnRetryEdit({
  openTurnStream,
  activeSessionIdRef,
  items,
  retryableTurnId,
  streaming,
  setItems,
  setRetryableTurnId,
}: {
  openTurnStream: OpenTurnStream;
  activeSessionIdRef: MutableRefObject<string | null>;
  items: ChatUiItem[];
  retryableTurnId: string | null;
  streaming: ChatStreamingDraft | null;
  setItems: Dispatch<SetStateAction<ChatUiItem[]>>;
  setRetryableTurnId: Dispatch<SetStateAction<string | null>>;
}) {
  const t = useT();

  const retryLastTurn = useCallback(async () => {
    const sessionId = activeSessionIdRef.current;
    const turnId = retryableTurnId;
    if (sessionId === null || turnId === null) throw new Error(t("当前没有可重试的轮次"));
    if (streaming !== null) throw new Error(t("本轮还在生成，请先停止或等待完成"));
    const previousItems = items;
    setItems((current) =>
      current.filter((item) => {
        if (item.kind === "assistant" || item.kind === "error" || item.kind === "turn_notice") {
          return item.turn_id !== turnId;
        }
        return true;
      }),
    );
    await openTurnStream({
      targetSessionId: sessionId,
      optimisticUser: null,
      onBeforeStartFailure: () => {
        setItems(previousItems);
        setRetryableTurnId(turnId);
      },
      open: (activeId, onEvent, signal) => retryChatTurn(activeId, turnId, onEvent, signal),
    });
  }, [activeSessionIdRef, items, openTurnStream, retryableTurnId, setItems, setRetryableTurnId, streaming, t]);

  const editLastTurn = useCallback(
    async (content: string, turnContext?: ChatTurnContext) => {
      const sessionId = activeSessionIdRef.current;
      const turnId = retryableTurnId;
      const trimmed = content.trim();
      if (sessionId === null || turnId === null) throw new Error(t("当前没有可编辑的轮次"));
      if (!trimmed) throw new Error(t("编辑后的消息不能为空"));
      if (streaming !== null) throw new Error(t("本轮还在生成，请先停止或等待完成"));
      const lastUser = [...items].reverse().find((item): item is ChatUiUserMessage => item.kind === "user");
      if (lastUser === undefined) throw new Error(t("没有可编辑的用户消息"));
      const hasTurnContext = Boolean(turnContext?.workspaceSymbol || turnContext?.workspaceTimeframe);
      const previousItems = items;
      setItems((current) =>
        current.filter(
          (item) =>
            !(item.kind === "user" && item.message_id === lastUser.message_id) &&
            !("turn_id" in item && item.turn_id === turnId),
        ),
      );
      await openTurnStream({
        targetSessionId: sessionId,
        optimisticUser: {
          kind: "user",
          seq: Number.MAX_SAFE_INTEGER,
          message_id: `optimistic-edit-${Date.now()}`,
          turn_id: "",
          content: trimmed,
          referenced_report_ids: lastUser.referenced_report_ids,
          attachments: lastUser.attachments ?? [],
          edited: true,
        },
        onBeforeStartFailure: () => {
          setItems(previousItems);
          setRetryableTurnId(turnId);
        },
        open: (activeId, onEvent, signal) =>
          hasTurnContext
            ? editChatTurn(activeId, turnId, trimmed, onEvent, signal, turnContext)
            : editChatTurn(activeId, turnId, trimmed, onEvent, signal),
      });
    },
    [activeSessionIdRef, items, openTurnStream, retryableTurnId, setItems, setRetryableTurnId, streaming, t],
  );

  return { retryLastTurn, editLastTurn };
}
