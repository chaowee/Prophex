/**
 * 会话消息区：已提交消息的 log、流式草稿、空/加载/错误状态、重试/编辑、
 * 滚动跟随与切会话淡入。
 *
 * `role="log"` 只包已提交消息；流式 draft 放在 log 外，避免每个 delta 都被朗读。
 * 回底键在非滚动包裹层里绝对定位，不参与 `scrollHeight`。
 */

import { memo } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";

import { Button } from "@/ui/primitives/button";

import type { ChatUiItem } from "@/ui/domains/chat/chat-types";
import { ChatMessageRow } from "./ChatMessage";
import { ChatMessageListStates } from "./ChatMessageListStates";
import { ChatMessageRetryEditor } from "./ChatMessageRetryEditor";
import { ChatMessageStreamingDraft } from "./ChatMessageStreamingDraft";
import { draftHasContent, type ChatStreamStatus, type ChatStreamingDraft } from "./chat-stream";
import { useChatMessageListScroll } from "./use-chat-message-list-scroll";

export const ChatMessageList = memo(function ChatMessageList({
  items,
  referencedReports,
  retryableTurnId,
  streaming,
  streamStatus,
  isLoadingMessages,
  isLoadingSessions,
  sessionsLoaded,
  sessionsCount,
  activeSessionId,
  activeTabId,
  isVisible,
  scrollToBottomToken,
  projectionError = null,
  onRetryProjection,
  listError = null,
  onRetryList,
  onRetryTurn,
  onEditTurn,
}: {
  items: ChatUiItem[];
  referencedReports: Record<string, string>;
  retryableTurnId: string | null;
  streaming: ChatStreamingDraft | null;
  streamStatus: ChatStreamStatus;
  isLoadingMessages: boolean;
  isLoadingSessions: boolean;
  sessionsLoaded: boolean;
  sessionsCount: number;
  activeSessionId: string | null;
  /** 草稿页签（或会话页签）的稳定 ID；空态矩阵用它区分“没有页签”和“草稿页签”。 */
  activeTabId: string | null;
  isVisible: boolean;
  scrollToBottomToken: number;
  projectionError?: ErrorFact | null;
  onRetryProjection?: () => void;
  listError?: ErrorFact | null;
  onRetryList?: () => void;
  onRetryTurn: () => Promise<void>;
  onEditTurn: (content: string) => Promise<void>;
}) {
  const t = useT();
  const hasStreaming = streaming !== null;
  const streamLength = streaming?.text.length ?? 0;
  const streamThinkingLength = streaming?.thinking.length ?? 0;
  const streamToolCount = streaming?.toolTrace.length ?? 0;
  const streamStepNotice = streaming?.stepNotice ?? null;
  const streamCompactionCount = streaming?.compactionCount ?? 0;

  const { scrollRef, showJump, scrollToBottom, handleScroll } = useChatMessageListScroll({
    activeSessionId,
    activeTabId,
    isVisible,
    isLoadingMessages,
    scrollToBottomToken,
    hasStreaming,
    itemsLength: items.length,
    streamLength,
    streamThinkingLength,
    streamToolCount,
    streamStepNotice,
    streamCompactionCount,
  });

  const hasDraft = draftHasContent(streaming);
  const hasGeneratingItem = items.some((item) => item.kind === "generating");
  const showDraft = streaming !== null && (!hasGeneratingItem || hasDraft);
  const visibleItems = hasDraft ? items.filter((item) => item.kind !== "generating") : items;

  return (
    <div className="chat-panel__message-area">
      <div className="chat-panel__messages" ref={scrollRef} onScroll={handleScroll}>
        <ChatMessageListStates
          activeTabId={activeTabId}
          hasItems={items.length > 0}
          hasStreaming={hasStreaming}
          isLoadingMessages={isLoadingMessages}
          isLoadingSessions={isLoadingSessions}
          listError={listError}
          onRetryList={onRetryList}
          onRetryProjection={onRetryProjection}
          projectionError={projectionError}
          sessionsCount={sessionsCount}
          sessionsLoaded={sessionsLoaded}
        />
        {visibleItems.length > 0 ? (
          <div className="chat-panel__log" role="log" aria-live="polite" aria-relevant="additions">
            {visibleItems.map((item) => (
              <ChatMessageRow item={item} referencedReports={referencedReports} key={`${item.kind}-${item.seq}`} />
            ))}
          </div>
        ) : null}
        {showDraft && streaming !== null ? (
          <ChatMessageStreamingDraft streaming={streaming} streamStatus={streamStatus} />
        ) : null}
        <ChatMessageRetryEditor
          activeSessionId={activeSessionId}
          isLoadingMessages={isLoadingMessages}
          isStreaming={streaming !== null}
          isVisible={isVisible}
          items={items}
          onEditTurn={onEditTurn}
          onRetryTurn={onRetryTurn}
          retryableTurnId={retryableTurnId}
        />
      </div>
      {showJump ? (
        <div className="chat-panel__jump">
          <Button variant="solid" size="dense" onClick={scrollToBottom}>
            {t("回到底部")}
          </Button>
        </div>
      ) : null}
    </div>
  );
});
