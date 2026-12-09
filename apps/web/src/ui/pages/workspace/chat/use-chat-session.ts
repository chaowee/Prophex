/**
 * Chat 会话的前端状态组合。
 *
 * 三个关注点分开：
 * - `use-chat-session-list`：分页列表；失败与空列表分开。
 * - `use-chat-tabs`：本次运行的工作集（页签），不持久化；页签可以是服务端会话，
 * 也可以是一张客户端草稿（首条消息才创建服务端会话）。
 * - `use-chat-messages`：活动会话的投影与 SSE。
 *
 * 这个文件负责组合、首次列表成功后的页签初始化，以及 CRUD 对列表/页签的回调。
 * 首条消息的“建会话 → 晋升页签 → 发送 → 失败回滚”也在这里编排，避免面板/组件
 * 各自拼时序。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { ChatAttachmentUploadError } from "./chat-attachment-client";
import type { ChatAttachment, ChatSession, ChatTurnContext } from "./chat-types";
import { createChatSessionActions } from "./chat-session-actions";
import { useChatMessages } from "./use-chat-messages";
import { useChatSessionList } from "./use-chat-session-list";
import { useChatTabRestore } from "./use-chat-tab-restore";
import { useChatTabs } from "./use-chat-tabs";
import type { UseChatSessionResult } from "./use-chat-session-types";
import { NO_SESSION_DRAFT_KEY } from "./use-chat-drafts";

type DraftSessionSettings = {
  model: string | null;
  webEnabled: boolean;
};

interface UseChatSessionOptions {
  enabled?: boolean;
  onResetDraftAttachments?: (tabId: string) => void;
  onPruneTab?: (tabId: string) => void;
}

export function useChatSession(options: boolean | UseChatSessionOptions = true): UseChatSessionResult {
  const enabled = typeof options === "boolean" ? options : (options.enabled ?? true);
  const onResetDraftAttachments = typeof options === "object" ? options.onResetDraftAttachments : undefined;
  const onPruneTab = typeof options === "object" ? options.onPruneTab : undefined;
  const t = useT();
  const [actionError, setActionError] = useState<ErrorFact | null>(null);
  const [draftConfigs, setDraftConfigs] = useState<Record<string, DraftSessionSettings>>({});
  const creatingSessionRef = useRef(false);
  const abortSessionStreamRef = useRef<(sessionId: string) => void>(() => {});
  const onPruneTabRef = useRef(onPruneTab);
  onPruneTabRef.current = onPruneTab;
  const onResetDraftAttachmentsRef = useRef(onResetDraftAttachments);
  onResetDraftAttachmentsRef.current = onResetDraftAttachments;

  const clearDraftConfig = useCallback((tabKey: string) => {
    setDraftConfigs((current) => {
      if (!(tabKey in current)) return current;
      const next = { ...current };
      delete next[tabKey];
      return next;
    });
  }, []);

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
  const draftModel = activeTabIsDraft
    ? (tabs.activeTab?.model ?? draftConfigs[activeDraftKey]?.model ?? null)
    : (draftConfigs[activeDraftKey]?.model ?? null);
  const draftWebEnabled = activeTabIsDraft
    ? (tabs.activeTab?.webEnabled ?? draftConfigs[activeDraftKey]?.webEnabled ?? false)
    : (draftConfigs[activeDraftKey]?.webEnabled ?? false);

  const updateDraftTabConfig = tabs.updateDraftConfig;
  const setDraftModel = useCallback(
    (model: string | null) => {
      if (activeTabIsDraft && tabs.activeTabId !== null) {
        updateDraftTabConfig(tabs.activeTabId, { model });
      }
      setDraftConfigs((current) => ({
        ...current,
        [activeDraftKey]: { model, webEnabled: current[activeDraftKey]?.webEnabled ?? draftWebEnabled },
      }));
    },
    [activeDraftKey, activeTabIsDraft, draftWebEnabled, tabs.activeTabId, updateDraftTabConfig],
  );

  const setDraftWebEnabled = useCallback(
    (webEnabled: boolean) => {
      if (activeTabIsDraft && tabs.activeTabId !== null) {
        updateDraftTabConfig(tabs.activeTabId, { webEnabled });
      }
      setDraftConfigs((current) => ({
        ...current,
        [activeDraftKey]: { model: current[activeDraftKey]?.model ?? draftModel, webEnabled },
      }));
    },
    [activeDraftKey, activeTabIsDraft, draftModel, tabs.activeTabId, updateDraftTabConfig],
  );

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

  /**
   * 发送入口：
   * - 会话页签：原路径；
   * - 草稿页签：创建服务端会话（客户端预分配 ID）→ 原地晋升 → 用显式 ID 发送。
   * 发送失败时若会话尚未开始 turn，回滚刚建的空会话并退回草稿；回滚无法确认
   * （409 turn_active / 网络）则保留会话页签，如实显示错误。
   *
   * `prepareAttachments` 在会话就绪后、消息发出前执行（草稿的本地图片在这里上传）；
   * 抛错按发送失败处理，不会发出只带一半附件的消息。
   */
  const send = useCallback(
    async (
      content: string,
      referencedReportIds: string[],
      prepareAttachments?: (sessionId: string) => Promise<ChatAttachment[]>,
      turnContext?: ChatTurnContext,
    ) => {
      const targetTab = activeTab;
      if (targetTab === null) throw new Error(t("请先新建会话"));
      if (targetTab.kind === "session") {
        const targetSessionId = targetTab.id;
        const attachments = prepareAttachments ? await prepareAttachments(targetSessionId) : [];
        await sendMessage(content, referencedReportIds, attachments, targetSessionId, turnContext);
        return;
      }
      if (creatingSessionRef.current) throw new Error(t("正在创建会话，请稍候"));
      creatingSessionRef.current = true;
      let created: ChatSession | null = null;
      const targetModel = targetTab.model ?? draftConfigs[targetTab.id]?.model ?? draftModel;
      const targetWebEnabled = targetTab.webEnabled ?? draftConfigs[targetTab.id]?.webEnabled ?? draftWebEnabled;
      try {
        created = await actions.createSessionForDraft({
          sessionId: targetTab.id,
          model: targetModel,
          webEnabled: targetWebEnabled,
        });
        promoteDraft(created.session_id);
        armDraftBinding(created.session_id);
        const attachments = prepareAttachments ? await prepareAttachments(created.session_id) : [];
        await sendToSession(created.session_id, content, referencedReportIds, attachments, turnContext);
        clearDraftConfig(targetTab.id);
        clearDraftConfig(NO_SESSION_DRAFT_KEY);
      } catch (err) {
        if (created !== null) {
          try {
            await actions.deleteCreatedSession(created.session_id);
            demoteDraft(created.session_id, { model: targetModel, webEnabled: targetWebEnabled });
            discardFirstSend(created.session_id);
            onResetDraftAttachmentsRef.current?.(created.session_id);
            // 上传失败留在输入区的附件汇总里；再弹全局 banner 会重复同一件事。
            if (!(err instanceof ChatAttachmentUploadError)) {
              setActionError(gatewayErrorFact(err, "会话"));
            }
          } catch {
            // 会话仍在服务端（例如 turn 已开始 / 网络无法确认）：保持会话页签，
            // 由 openTurnStream 的 streamError 如实呈现；不假装它已被删除。
          }
        }
        throw err;
      } finally {
        creatingSessionRef.current = false;
      }
    },
    [
      actions,
      activeTab,
      armDraftBinding,
      clearDraftConfig,
      demoteDraft,
      discardFirstSend,
      draftConfigs,
      draftModel,
      draftWebEnabled,
      promoteDraft,
      sendMessage,
      sendToSession,
      t,
    ],
  );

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
