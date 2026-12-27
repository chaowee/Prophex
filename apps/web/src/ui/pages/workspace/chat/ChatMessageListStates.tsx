import type { ErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { Button } from "@/ui/primitives/button";

import {
  CHAT_SESSION_EMPTY_TITLE,
  CHAT_SESSION_LOADING_TITLE,
  CHAT_SESSION_READ_FAILED_TITLE,
  ChatStateBlock,
} from "./ChatStateBlock";

interface ChatMessageListStatesProps {
  isLoadingMessages: boolean;
  isLoadingSessions: boolean;
  sessionsLoaded: boolean;
  sessionsCount: number;
  activeTabId: string | null;
  hasStreaming: boolean;
  hasItems: boolean;
  projectionError: ErrorFact | null;
  onRetryProjection?: () => void;
  listError: ErrorFact | null;
  onRetryList?: () => void;
}

export function ChatMessageListStates({
  isLoadingMessages,
  isLoadingSessions,
  sessionsLoaded,
  sessionsCount,
  activeTabId,
  hasStreaming,
  hasItems,
  projectionError,
  onRetryProjection,
  listError,
  onRetryList,
}: ChatMessageListStatesProps) {
  const t = useT();
  const baseReady = !isLoadingMessages && projectionError === null;

  return (
    <>
      {isLoadingMessages ? <ChatStateBlock title={t("正在载入会话……")} /> : null}
      {!isLoadingMessages && projectionError !== null && !hasItems && !hasStreaming ? (
        <ChatStateBlock
          title={t("会话内容没读到")}
          detail={projectionError}
          tone="error"
          action={
            onRetryProjection ? (
              <Button variant="quiet" size="dense" onClick={onRetryProjection}>
                {t("重试")}
              </Button>
            ) : null
          }
        />
      ) : null}
      {baseReady && !sessionsLoaded && isLoadingSessions && !hasItems && activeTabId === null ? (
        <ChatStateBlock title={CHAT_SESSION_LOADING_TITLE} />
      ) : null}
      {baseReady && !sessionsLoaded && !isLoadingSessions && !hasItems && activeTabId === null ? (
        <ChatStateBlock
          title={CHAT_SESSION_READ_FAILED_TITLE}
          detail={listError}
          tone="error"
          action={
            onRetryList ? (
              <Button variant="quiet" size="dense" onClick={onRetryList}>
                {t("重试")}
              </Button>
            ) : null
          }
        />
      ) : null}
      {baseReady && sessionsLoaded && sessionsCount === 0 && activeTabId === null && !hasItems && !hasStreaming ? (
        <ChatStateBlock
          title={t(CHAT_SESSION_EMPTY_TITLE)}
          detail={t("点上方「+」新建一个；也可以从报告页「在会话中提问」带一份报告进来。")}
        />
      ) : null}
      {baseReady && sessionsLoaded && sessionsCount > 0 && activeTabId === null && !hasItems && !hasStreaming ? (
        <ChatStateBlock title={t("还没有打开的会话")} detail={t("点上方「+」新建，或从「全部会话」打开一个。")} />
      ) : null}
      {baseReady && !hasItems && !hasStreaming && activeTabId !== null ? (
        <ChatStateBlock
          title={t("开始一段对话")}
          detail={t("或从报告页「在会话中提问」。跨交易对都能问；回答只读、不执行。")}
        />
      ) : null}
    </>
  );
}
