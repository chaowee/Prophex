/**
 * 会话消息区：已提交消息的 log、流式草稿、空/加载/错误状态、重试/编辑、
 * 滚动跟随与切会话淡入。从 `ChatPanel` 拆出，避免壳层文件越过行数预算。
 *
 * `role="log"` 只包已提交消息；流式 draft 放在 log 外，避免每个 delta 都被朗读。
 * 回底键在非滚动包裹层里绝对定位，不参与 `scrollHeight`。
 */

import { Pencil, RefreshCw } from "lucide-react";
import { memo, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";

import { Button } from "@/ui/primitives/button";
import { IconButton } from "@/ui/primitives/icon-button";
import { Textarea } from "@/ui/primitives/textarea/Textarea";

import type { ChatUiItem } from "./chat-types";
import { ChatDisclosure } from "./ChatDisclosure";
import { StreamingChatMarkdown } from "./ChatMarkdown";
import { ChatMessageRow } from "./ChatMessage";
import { captureChatScroll, restoreChatScroll, type ChatScrollPosition } from "./chat-scroll-memory";
import {
  CHAT_SESSION_EMPTY_TITLE,
  CHAT_SESSION_LOADING_TITLE,
  CHAT_SESSION_READ_FAILED_TITLE,
  ChatStateBlock,
} from "./ChatStateBlock";
import { draftHasContent, type ChatStreamStatus, type ChatStreamingDraft } from "./chat-stream";
import { useChatSessionFade } from "./use-chat-session-fade";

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
  const [isEditing, setIsEditing] = useState(false);
  const [editDraft, setEditDraft] = useState("");
  const [showJump, setShowJump] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const followRef = useRef(true);
  const lastScrollTopRef = useRef<number | null>(null);
  const frameRef = useRef<number | null>(null);
  const scrollMemoryRef = useRef<Map<string, ChatScrollPosition | null>>(new Map());
  const activeTabIdRef = useRef(activeTabId);
  const isVisibleRef = useRef(isVisible);
  const editFormRef = useRef<HTMLFormElement | null>(null);

  useEffect(() => {
    if (!isEditing) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const form = editFormRef.current;
      if (form === null || !form.contains(document.activeElement)) return;
      event.preventDefault();
      event.stopPropagation();
      setIsEditing(false);
    };
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [isEditing]);

  useChatSessionFade({
    containerRef: scrollRef,
    activeSessionId,
    isLoadingMessages,
    isVisible,
  });

  useEffect(() => {
    setIsEditing(false);
    setEditDraft("");
  }, [activeSessionId, isVisible]);

  useLayoutEffect(() => {
    activeTabIdRef.current = activeTabId;
  }, [activeTabId]);

  useEffect(() => {
    isVisibleRef.current = isVisible;
  }, [isVisible]);

  const scrollToBottom = useCallback(() => {
    followRef.current = true;
    setShowJump(false);
    const container = scrollRef.current;
    if (container !== null) {
      container.scrollTop = container.scrollHeight;
      lastScrollTopRef.current = container.scrollTop;
    }
  }, []);

  const restoreForTab = useCallback(
    (tabId: string | null) => {
      const container = scrollRef.current;
      if (container === null) return;
      const position = scrollMemoryRef.current.get(tabId ?? "none") ?? null;
      if (position === null) {
        scrollToBottom();
        return;
      }
      restoreChatScroll(container, position);
      lastScrollTopRef.current = container.scrollTop;
      const nearBottom = container.scrollHeight - container.scrollTop - container.clientHeight < 48;
      followRef.current = nearBottom;
      setShowJump(!nearBottom);
    },
    [scrollToBottom],
  );

  const scheduleScroll = useCallback(() => {
    if (!isVisible || !followRef.current || frameRef.current !== null) return;
    frameRef.current = window.requestAnimationFrame(() => {
      frameRef.current = null;
      const container = scrollRef.current;
      if (container !== null) {
        container.scrollTop = container.scrollHeight;
        lastScrollTopRef.current = container.scrollTop;
      }
    });
  }, [isVisible]);

  const hasStreaming = streaming !== null;
  const streamLength = streaming?.text.length ?? 0;
  const streamThinkingLength = streaming?.thinking.length ?? 0;
  const streamToolCount = streaming?.toolTrace.length ?? 0;
  const streamStepNotice = streaming?.stepNotice ?? null;
  const streamCompactionCount = streaming?.compactionCount ?? 0;
  useEffect(() => {
    scheduleScroll();
  }, [
    hasStreaming,
    items.length,
    scheduleScroll,
    streamCompactionCount,
    streamLength,
    streamStepNotice,
    streamThinkingLength,
    streamToolCount,
  ]);

  // 切页签 / 面板重新可见：按该页签的语义锚点恢复，而不是无条件回底。
  useLayoutEffect(() => {
    if (!isVisible || isLoadingMessages) return;
    restoreForTab(activeTabId);
  }, [activeTabId, isLoadingMessages, isVisible, restoreForTab]);

  // 发送成功才强制回底；切页签不经过这里，否则会覆盖刚恢复的位置。
  useEffect(() => {
    scrollMemoryRef.current.set(activeTabIdRef.current ?? "none", null);
    followRef.current = true;
    setShowJump(false);
    if (!isVisibleRef.current) return;
    window.requestAnimationFrame(scrollToBottom);
  }, [scrollToBottom, scrollToBottomToken]);

  useEffect(
    () => () => {
      if (frameRef.current !== null) window.cancelAnimationFrame(frameRef.current);
    },
    [],
  );

  const handleScroll = () => {
    const container = scrollRef.current;
    if (container === null) return;
    const previousScrollTop = lastScrollTopRef.current;
    const currentScrollTop = container.scrollTop;
    lastScrollTopRef.current = currentScrollTop;
    const nearBottom = container.scrollHeight - currentScrollTop - container.clientHeight < 48;
    if (nearBottom) {
      followRef.current = true;
      setShowJump(false);
    } else if (previousScrollTop === null || currentScrollTop < previousScrollTop - 2) {
      followRef.current = false;
      setShowJump(true);
    }
    if (isLoadingMessages) return;
    scrollMemoryRef.current.set(
      activeTabIdRef.current ?? "none",
      followRef.current ? null : captureChatScroll(container),
    );
  };

  const isStreaming = streaming !== null;
  const hasDraft = draftHasContent(streaming);
  const hasGeneratingItem = items.some((item) => item.kind === "generating");
  const showDraft = streaming !== null && (!hasGeneratingItem || hasDraft);
  const visibleItems = hasDraft ? items.filter((item) => item.kind !== "generating") : items;
  const liveTool = streaming === null ? null : (streaming.toolTrace[streaming.toolTrace.length - 1] ?? null);

  return (
    <div className="chat-panel__message-area">
      <div className="chat-panel__messages" ref={scrollRef} onScroll={handleScroll}>
        {isLoadingMessages ? <ChatStateBlock title={t("正在载入会话……")} /> : null}
        {!isLoadingMessages && projectionError !== null && items.length === 0 && streaming === null ? (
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
        {!isLoadingMessages &&
        projectionError === null &&
        !sessionsLoaded &&
        isLoadingSessions &&
        items.length === 0 &&
        activeTabId === null ? (
          <ChatStateBlock title={CHAT_SESSION_LOADING_TITLE} />
        ) : null}
        {!isLoadingMessages &&
        projectionError === null &&
        !sessionsLoaded &&
        !isLoadingSessions &&
        items.length === 0 &&
        activeTabId === null ? (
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
        {!isLoadingMessages &&
        projectionError === null &&
        sessionsLoaded &&
        sessionsCount === 0 &&
        activeTabId === null &&
        items.length === 0 &&
        streaming === null ? (
          <ChatStateBlock
            title={t(CHAT_SESSION_EMPTY_TITLE)}
            detail={t("点上方「+」新建一个；也可以从报告页「在会话中提问」带一份报告进来。")}
          />
        ) : null}
        {!isLoadingMessages &&
        projectionError === null &&
        sessionsLoaded &&
        sessionsCount > 0 &&
        activeTabId === null &&
        items.length === 0 &&
        streaming === null ? (
          <ChatStateBlock title={t("还没有打开的会话")} detail={t("点上方「+」新建，或从「全部会话」打开一个。")} />
        ) : null}
        {!isLoadingMessages &&
        projectionError === null &&
        items.length === 0 &&
        streaming === null &&
        activeTabId !== null ? (
          <ChatStateBlock
            title={t("开始一段对话")}
            detail={t("或从报告页「在会话中提问」。跨交易对都能问；回答只读、不执行。")}
          />
        ) : null}
        {visibleItems.length > 0 ? (
          <div className="chat-panel__log" role="log" aria-live="polite" aria-relevant="additions">
            {visibleItems.map((item) => (
              <ChatMessageRow item={item} referencedReports={referencedReports} key={`${item.kind}-${item.seq}`} />
            ))}
          </div>
        ) : null}
        {showDraft && streaming !== null ? (
          <div className="chat-message chat-message--assistant" data-streaming="true">
            {streaming.compactionCount > 0 ? (
              <p className="chat-message__trace-inline">
                {t("早期对话已压缩（{count} 条）", { count: streaming.compactionCount })}
              </p>
            ) : null}
            {streaming.stepNotice !== null ? (
              <p className="chat-message__trace-inline">
                {t("已进行到第 {step} 步，仍在查；可随时停止。", { step: streaming.stepNotice })}
              </p>
            ) : null}
            {streaming.thinking.length > 0 ? (
              <div className="chat-message__thinking">
                <ChatDisclosure summary={t("思考过程")}>
                  <p className="chat-message__thinking-body">{streaming.thinking}</p>
                </ChatDisclosure>
              </div>
            ) : null}
            {liveTool !== null ? (
              <p className="chat-message__trace-inline">
                {t("工具 {name}", { name: liveTool.name })}
                {liveTool.args_summary ? ` · ${liveTool.args_summary}` : ""}
                {liveTool.status === "error" ? t(" · 失败") : liveTool.status === "ok" ? t(" · 完成") : t(" · 执行中")}
                {streaming.toolTrace.length > 1 ? t(" · 共 {count} 项", { count: streaming.toolTrace.length }) : ""}
                {liveTool.as_of ? ` · ${liveTool.as_of}` : ""}
                {liveTool.source ? ` · ${liveTool.source}` : ""}
                {liveTool.truncated ? t(" · 截断") : ""}
              </p>
            ) : null}
            <div className="chat-message__bubble">
              {streaming.text.length > 0 ? (
                <StreamingChatMarkdown text={streaming.text} />
              ) : (
                <span className="chat-message__bubble--muted shimmer-text">
                  {streamStatus === "connecting"
                    ? t("正在连接……")
                    : streamStatus === "reconnecting"
                      ? t("正在重连……")
                      : t("正在生成……")}
                </span>
              )}
            </div>
          </div>
        ) : null}
        {retryableTurnId !== null && !isStreaming && !isLoadingMessages && !isEditing ? (
          <div className="chat-panel__retry">
            <IconButton
              icon={<RefreshCw />}
              label={t("重新生成")}
              size="dense"
              variant="subtle"
              onClick={() => {
                void onRetryTurn().catch((error: unknown) => {
                  logger.debug("chat retry turn rejected", { error: String(error) });
                });
              }}
            />
            <IconButton
              icon={<Pencil />}
              label={t("编辑重发")}
              size="dense"
              variant="subtle"
              onClick={() => {
                const lastUser = [...items].reverse().find((item) => item.kind === "user");
                setEditDraft(lastUser?.kind === "user" ? lastUser.content : "");
                setIsEditing(true);
              }}
            />
          </div>
        ) : null}
        {isEditing && !isStreaming ? (
          <form
            ref={editFormRef}
            className="chat-panel__edit"
            data-chat-inner-layer="true"
            onSubmit={(event) => {
              event.preventDefault();
              const trimmed = editDraft.trim();
              if (!trimmed) return;
              void onEditTurn(trimmed).then(
                () => setIsEditing(false),
                () => undefined,
              );
            }}
          >
            <Textarea
              aria-label={t("编辑最后一条消息")}
              className="chat-panel__edit-input resize-none"
              rows={3}
              value={editDraft}
              onChange={(event) => setEditDraft(event.target.value)}
            />
            <div className="chat-panel__retry">
              <Button variant="solid" size="dense" type="submit" disabled={editDraft.trim().length === 0}>
                {t("保存并重发")}
              </Button>
              <Button variant="quiet" size="dense" onClick={() => setIsEditing(false)}>
                {t("取消")}
              </Button>
            </div>
          </form>
        ) : null}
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
