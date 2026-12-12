import { useEffect, useRef, type RefObject } from "react";

/**
 * 承接来自报告页（待引用报告 ID）与工作台研究坞（识别卡片「问助手」追问草稿）的会话跳转意图。
 * 若当前活动页签正在流式生成，自动新开草稿页签承接，消费后聚焦输入框。
 */
export function useChatWorkspaceHandoff({
  isVisible,
  isStreaming,
  activeTabId,
  currentDraft,
  pendingReferenceFromReport,
  pendingPromptFromWorkspace,
  openDraftTab,
  addPendingReference,
  setDraft,
  onPendingReferenceConsumed,
  onPendingPromptConsumed,
  panelRef,
}: {
  isVisible: boolean;
  isStreaming: boolean;
  activeTabId: string | null;
  currentDraft: string;
  pendingReferenceFromReport: string | null;
  pendingPromptFromWorkspace: string | null;
  openDraftTab: () => string;
  addPendingReference: (reportId: string, key?: string) => void;
  setDraft: (value: string, key?: string) => void;
  onPendingReferenceConsumed: () => void;
  onPendingPromptConsumed?: () => void;
  panelRef: RefObject<HTMLDivElement | null>;
}): void {
  const isStreamingRef = useRef(isStreaming);
  isStreamingRef.current = isStreaming;
  const consumedPendingRef = useRef<string | null>(null);
  const consumedPromptRef = useRef<string | null>(null);

  useEffect(() => {
    if (pendingReferenceFromReport === null) {
      consumedPendingRef.current = null;
      return;
    }
    if (!isVisible || consumedPendingRef.current === pendingReferenceFromReport) return;
    consumedPendingRef.current = pendingReferenceFromReport;
    if (isStreamingRef.current) {
      const nextDraftId = openDraftTab();
      addPendingReference(pendingReferenceFromReport, nextDraftId);
    } else {
      addPendingReference(pendingReferenceFromReport);
    }
    onPendingReferenceConsumed();
    window.requestAnimationFrame(() => {
      panelRef.current?.querySelector<HTMLTextAreaElement>(".chat-composer__input")?.focus();
    });
  }, [addPendingReference, isVisible, onPendingReferenceConsumed, openDraftTab, panelRef, pendingReferenceFromReport]);

  useEffect(() => {
    if (pendingPromptFromWorkspace === null) {
      consumedPromptRef.current = null;
      return;
    }
    if (!isVisible || consumedPromptRef.current === pendingPromptFromWorkspace) return;
    if (activeTabId === null) return;
    consumedPromptRef.current = pendingPromptFromWorkspace;
    if (isStreamingRef.current) {
      const nextDraftId = openDraftTab();
      setDraft(pendingPromptFromWorkspace, nextDraftId);
    } else {
      const nextText = currentDraft.trim()
        ? `${currentDraft.trim()}\n\n${pendingPromptFromWorkspace}`
        : pendingPromptFromWorkspace;
      setDraft(nextText);
    }
    onPendingPromptConsumed?.();
    window.requestAnimationFrame(() => {
      panelRef.current?.querySelector<HTMLTextAreaElement>(".chat-composer__input")?.focus();
    });
  }, [
    activeTabId,
    currentDraft,
    isVisible,
    onPendingPromptConsumed,
    openDraftTab,
    panelRef,
    pendingPromptFromWorkspace,
    setDraft,
  ]);
}
