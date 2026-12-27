import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

import { captureChatScroll, restoreChatScroll, type ChatScrollPosition } from "./chat-scroll-memory";
import { useChatSessionFade } from "./use-chat-session-fade";

interface ChatMessageListScrollInput {
  activeSessionId: string | null;
  activeTabId: string | null;
  isVisible: boolean;
  isLoadingMessages: boolean;
  scrollToBottomToken: number;
  hasStreaming: boolean;
  itemsLength: number;
  streamLength: number;
  streamThinkingLength: number;
  streamToolCount: number;
  streamStepNotice: number | null;
  streamCompactionCount: number;
}

export function useChatMessageListScroll({
  activeSessionId,
  activeTabId,
  isVisible,
  isLoadingMessages,
  scrollToBottomToken,
  hasStreaming,
  itemsLength,
  streamLength,
  streamThinkingLength,
  streamToolCount,
  streamStepNotice,
  streamCompactionCount,
}: ChatMessageListScrollInput) {
  const [showJump, setShowJump] = useState(false);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const followRef = useRef(true);
  const lastScrollTopRef = useRef<number | null>(null);
  const frameRef = useRef<number | null>(null);
  const scrollMemoryRef = useRef<Map<string, ChatScrollPosition | null>>(new Map());
  const activeTabIdRef = useRef(activeTabId);
  const isVisibleRef = useRef(isVisible);

  useChatSessionFade({
    containerRef: scrollRef,
    activeSessionId,
    isLoadingMessages,
    isVisible,
  });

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

  useEffect(() => {
    scheduleScroll();
  }, [
    hasStreaming,
    itemsLength,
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

  return { scrollRef, showJump, scrollToBottom, handleScroll };
}
