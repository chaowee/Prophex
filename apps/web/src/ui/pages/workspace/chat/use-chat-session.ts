/**
 * Chat 会话的前端状态组合。
 *
 * 三个关注点分开：
 * - `use-chat-session-list`：分页列表；失败与空列表分开。
 * - `use-chat-tabs`：本次运行的工作集（页签），不持久化；页签可以是服务端会话，
 *   也可以是一张客户端草稿（首条消息才创建服务端会话）。
 * - `use-chat-messages`：活动会话的投影与 SSE。
 *
 * 这个文件负责组合、首次列表成功后的页签初始化，以及 CRUD 对列表/页签的回调。
 * 首条消息的“建会话 → 晋升页签 → 发送 → 失败回滚”由 `use-chat-session-send` 编排，
 * 避免面板/组件各自拼时序。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { ErrorFact } from "@/ui/lib/gateway-client";
import { createChatSessionActions } from "./chat-session-actions";
import { useChatDraftConfigBinding, useChatDraftConfigStore } from "./use-chat-draft-config";
import { useChatMessages } from "./use-chat-messages";
import { useChatSessionList } from "./use-chat-session-list";
import { useChatSessionSend } from "./use-chat-session-send";
import { useChatTabRestore } from "./use-chat-tab-restore";
import { useChatTabs } from "./use-chat-tabs";
import type { UseChatSessionResult } from "./use-chat-session-types";
import { NO_SESSION_DRAFT_KEY } from "./use-chat-drafts";

interface UseChatSessionOptions {
  enabled?: boolean;
  onResetDraftAttachments?: (tabId: string) => void;
  onPruneTab?: (tabId: string) => void;
}

export function useChatSession(options: boolean | UseChatSessionOptions = true): UseChatSessionResult {
  const enabled = typeof options === "boolean" ? options : (options.enabled ?? true);
  const onResetDraftAttachments = typeof options === "object" ? options.onResetDraftAttachments : undefined;
  const onPruneTab = typeof options === "object" ? options.onPruneTab : undefined;
  const [actionError, setActionError] = useState<ErrorFact | null>(null);
  const abortSessionStreamRef = useRef<(sessionId: string) => void>(() => {});
  const onPruneTabRef = useRef(onPruneTab);
  onPruneTabRef.current = onPruneTab;
  const onResetDraftAttachmentsRef = useRef(onResetDraftAttachments);
  onResetDraftAttachmentsRef.current = onResetDraftAttachments;

  const draftConfigStore = useChatDraftConfigStore();
  const clearDraftConfig = draftConfigStore.clearDraftConfig;

  const handleTabsPruned = useCallback(
    (tabIds: string[]) => {
      for (const tabId of tabIds) {
        clearDraftConfig(tabId);
        abortSessionStreamRef.current(tabId);
        onPruneTabRef.current?.(tabId);
      }
    },
    [clearDraftConfig],
  );

  const list = useChatSessionList();
  const tabs = useChatTabs(list.sessions, { onTabsPruned: handleTabsPruned });
  const activeDraftKey = tabs.activeTabId ?? NO_SESSION_DRAFT_KEY;
  const activeTabIsDraft = tabs.activeTab?.kind === "draft";
  const { draftModel, draftWebEnabled, setDraftModel, setDraftWebEnabled } = useChatDraftConfigBinding({
    draftConfigs: draftConfigStore.draftConfigs,
    setDraftConfigs: draftConfigStore.setDraftConfigs,
    activeDraftKey,
    activeTabId: tabs.activeTabId,
    activeTab: tabs.activeTab,
    activeTabIsDraft,
    updateDraftTabConfig: tabs.updateDraftConfig,
  });

  const messages = useChatMessages({
    activeSessionId: tabs.activeSessionId,
    enabled,
    refreshSessions: list.refreshSessions,
  });
  abortSessionStreamRef.current = messages.abortSessionStream;
  const refreshSessions = list.refreshSessions;
  const initializeTabs = tabs.initialize;
  const reconcileTabs = tabs.reconcile;
  const sessions = list.sessions;
  const sessionsLoaded = list.sessionsLoaded;
  const sessionsTotal = list.sessionsTotal;

  useChatTabRestore({
    restoredSessionIds: tabs.restoredSessionIds,
    loadedSessions: sessions,
    enabled: sessionsLoaded,
    onFound: tabs.rememberSession,
    onMissing: tabs.dropMissingSession,
  });

  // 首次列表成功后才初始化页签：失败（null）不能当成"没有会话"把工作集清空。
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    void (async () => {
      const page = await refreshSessions();
      if (cancelled || page === null) return;
      initializeTabs(page, { complete: page.length >= list.sessionsTotalRef.current });
    })();
    return () => {
      cancelled = true;
    };
  }, [enabled, initializeTabs, list.sessionsTotalRef, refreshSessions]);

  // 列表刷新（turn_start/turn_end、改名、删除）后让失效的会话页签退场；
  // 只有已加载条数覆盖服务端总数时才把"不在列表里"当成删除。
  useEffect(() => {
    if (!sessionsLoaded) return;
    reconcileTabs(sessions, { complete: sessions.length >= sessionsTotal });
  }, [reconcileTabs, sessions, sessionsLoaded, sessionsTotal]);

  const removeDeleted = tabs.removeDeleted;
  const handleSessionRemoved = useCallback(
    (sessionId: string) => {
      clearDraftConfig(sessionId);
      abortSessionStreamRef.current(sessionId);
      onPruneTabRef.current?.(sessionId);
      removeDeleted(sessionId);
    },
    [clearDraftConfig, removeDeleted],
  );

  const actions = useMemo(
    () =>
      createChatSessionActions({
        sessionsRef: list.sessionsRef,
        setSessions: list.setSessions,
        adjustSessionTotal: list.adjustSessionTotal,
        setActionError,
        onRemoved: handleSessionRemoved,
      }),
    [handleSessionRemoved, list.adjustSessionTotal, list.setSessions, list.sessionsRef],
  );

  const activeSession = useMemo(() => {
    const sessionId = tabs.activeSessionId;
    if (sessionId === null) return null;
    return list.sessions.find((item) => item.session_id === sessionId) ?? tabs.sessionMeta[sessionId] ?? null;
  }, [list.sessions, tabs.activeSessionId, tabs.sessionMeta]);

  const clearActionError = useCallback(() => setActionError(null), []);

  const openSession = tabs.openSession;
  const openDraft = tabs.openDraft;
  const closeTab = tabs.close;
  const closeSession = useCallback(
    (tabId: string) => {
      clearDraftConfig(tabId);
      abortSessionStreamRef.current(tabId);
      closeTab(tabId);
    },
    [clearDraftConfig, closeTab],
  );
  const promoteDraft = tabs.promoteDraft;
  const demoteDraft = tabs.demoteDraft;
  const activeTab = tabs.activeTab;
  const sendMessage = messages.send;
  const sendToSession = messages.sendToSession;
  const armDraftBinding = messages.armDraftBinding;
  const discardFirstSend = messages.discardFirstSend;

  const send = useChatSessionSend({
    activeTab,
    draftModel,
    draftWebEnabled,
    actions,
    promoteDraft,
    armDraftBinding,
    sendToSession,
    clearDraftConfig,
    onResetDraftAttachmentsRef,
    discardFirstSend,
    demoteDraft,
    setActionError,
    sendMessage,
  });

  return {
    sessions: list.sessions,
    sessionsTotal: list.sessionsTotal,
    sessionsLoaded: list.sessionsLoaded,
    activeTabId: tabs.activeTabId,
    activeTab,
    activeSessionId: tabs.activeSessionId,
    activeSession,
    tabs: tabs.tabs,
    tabsInitialized: tabs.tabsInitialized,
    openSessionIds: tabs.openSessionIds,
    hasMoreSessions: list.hasMoreSessions,
    isLoadingMoreSessions: list.isLoadingMoreSessions,
    listError: list.listError,
    loadMoreError: list.loadMoreError,
    clearListError: list.clearListError,
    clearLoadMoreError: list.clearLoadMoreError,
    items: messages.items,
    referencedReports: messages.referencedReports,
    retryableTurnId: messages.retryableTurnId,
    context: messages.context,
    streaming: messages.streaming,
    streamStatus: messages.streamStatus,
    isStopping: messages.isStopping,
    streamError: messages.streamError,
    streamNotice: messages.streamNotice,
    projectionError: messages.projectionError,
    clearStreamError: messages.clearStreamError,
    clearStreamNotice: messages.clearStreamNotice,
    retryProjection: messages.retryProjection,
    actionError,
    clearActionError,
    isLoadingSessions: list.isLoadingSessions,
    isLoadingMessages: messages.isLoadingMessages,
    draftModel,
    draftWebEnabled,
    setDraftModel,
    setDraftWebEnabled,
    selectSession: openSession,
    openDraftTab: openDraft,
    closeSession,
    loadMoreSessions: list.loadMoreSessions,
    retrySessions: list.refreshSessions,
    ...actions,
    send,
    retryLastTurn: messages.retryLastTurn,
    editLastTurn: messages.editLastTurn,
    stop: messages.stop,
    retryConnection: messages.retryConnection,
  };
}
