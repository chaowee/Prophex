/**
 * Chat 面板壳：工作台右栏内的常驻、非模态会话面板。
 *
 * 消息区在 `ChatMessageList`；这里保留头部页签、会话库、引用选择器、输入区与
 * Escape/焦点分层。面板首次打开后保持挂载，切到分析/报告只隐藏。
 * 可见且页签为 0 时补一张本地草稿；关闭最后一个页签同批换新草稿。
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { formatErrorFact, GatewayRequestError } from "@/ui/lib/gateway-client";
import { Button } from "@/ui/primitives/button";

import { clearChatAttachmentUrls } from "./chat-attachment-client";
import { stopChatTurn } from "./chat-client";
import { ChatComposer } from "./ChatComposer";
import { ChatMessageList } from "./ChatMessageList";
import { ChatReferencePicker } from "./ChatReferencePicker";
import { ChatSessionLibrary } from "./ChatSessionLibrary";
import { ChatSessionTabs } from "./ChatSessionTabs";
import { useChatAttachments } from "./use-chat-attachments";
import { NO_SESSION_DRAFT_KEY, useChatDrafts } from "./use-chat-drafts";
import { useChatReferenceCandidates } from "./use-chat-reference-candidates";
import { useChatSession } from "./use-chat-session";
import { useChatWorkspaceHandoff } from "./use-chat-workspace-handoff";

export function ChatPanel({
  availableModels,
  visionModels = [],
  defaultModel = "",
  settingsLoadFailed = false,
  onRetrySettings,
  isVisible,
  pendingReferenceFromReport,
  pendingPromptFromWorkspace = null,
  workspaceSymbol,
  workspaceTimeframe,
  onClose,
  onPendingReferenceConsumed,
  onPendingPromptConsumed,
}: {
  availableModels: string[];
  /** 能读图的模型 id；缺省空清单 = 这台网关没报告，附件入口关闭。 */
  visionModels?: string[];
  /** Chat 全局模型；新会话/草稿默认使用它，附件门也按它判断。 */
  defaultModel?: string;
  settingsLoadFailed?: boolean;
  onRetrySettings?: () => void;
  isVisible: boolean;
  pendingReferenceFromReport: string | null;
  pendingPromptFromWorkspace?: string | null;
  workspaceSymbol?: string | null;
  workspaceTimeframe?: string | null;
  onClose: () => void;
  onPendingReferenceConsumed: () => void;
  onPendingPromptConsumed?: () => void;
}) {
  const t = useT();
  const resetUploadedRef = useRef<(tabId: string) => void>(() => {});
  const pruneTabRef = useRef<(tabId: string) => void>(() => {});
  const chat = useChatSession({
    onResetDraftAttachments: (tabId) => resetUploadedRef.current(tabId),
    onPruneTab: (tabId) => pruneTabRef.current(tabId),
  });
  const { closeSession, listError, openDraftTab, sessionsLoaded, tabs, tabsInitialized } = chat;
  const drafts = useChatDrafts(chat.activeTabId);
  resetUploadedRef.current = drafts.resetUploadedAttachments;
  pruneTabRef.current = drafts.clearEntry;
  const addPendingReference = drafts.addPendingReference;
  const moveEntry = drafts.moveEntry;
  const clearEntry = drafts.clearEntry;
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [focusSessionId, setFocusSessionId] = useState<string | null>(null);
  const [scrollToBottomToken, setScrollToBottomToken] = useState(0);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const referenceButtonRef = useRef<HTMLButtonElement | null>(null);
  const references = useChatReferenceCandidates({ isVisible, pickerOpen });

  const closePicker = useCallback(() => {
    setPickerOpen(false);
    window.requestAnimationFrame(() => referenceButtonRef.current?.focus());
  }, []);

  const closeLibrary = useCallback(() => {
    setLibraryOpen(false);
    window.requestAnimationFrame(() => {
      const tabId = chat.activeTabId;
      if (tabId !== null) document.getElementById(`workspace-chat-session-tab-${tabId}`)?.focus();
    });
  }, [chat.activeTabId]);

  useEffect(() => {
    if (isVisible) return;
    setPickerOpen(false);
    setLibraryOpen(false);
  }, [isVisible]);

  useEffect(() => {
    setPickerOpen(false);
  }, [chat.activeTabId]);

  // 引用选择器/会话库是面板内的层：焦点在面板内才消费 Escape；focus 在图表时交还图表。
  useEffect(() => {
    if (!pickerOpen && !libraryOpen) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const panel = panelRef.current;
      if (panel === null || !panel.contains(document.activeElement)) return;
      // 会话库的 rename/confirm 是更深一层；由 library 自己处理，这里不关闭整库。
      if (panel.querySelector('[data-chat-inner-layer="true"]') !== null) {
        event.preventDefault();
        return;
      }
      event.preventDefault();
      if (pickerOpen) closePicker();
      else closeLibrary();
    };
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [closeLibrary, closePicker, pickerOpen, libraryOpen]);

  // 非模态面板不劫持全局 Escape：只有焦点在面板内且没有内层消费时才收起。
  useEffect(() => {
    if (!isVisible) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      const panel = panelRef.current;
      if (panel === null || !panel.contains(document.activeElement)) return;
      // 页签溢出菜单/会话库的内层先消费 Escape，不连带收起整个面板。
      if (panel.querySelector('[data-chat-inner-layer="true"]') !== null) return;
      if (document.querySelector('[role="listbox"]') !== null) return;
      event.preventDefault();
      onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [isVisible, onClose]);

  useChatWorkspaceHandoff({
    isVisible,
    isStreaming: chat.streaming !== null,
    activeTabId: chat.activeTabId,
    currentDraft: drafts.draft,
    pendingReferenceFromReport,
    pendingPromptFromWorkspace,
    openDraftTab,
    addPendingReference,
    setDraft: drafts.setDraft,
    onPendingReferenceConsumed,
    onPendingPromptConsumed,
    panelRef,
  });

  useEffect(() => {
    if (chat.activeTabId === null) return;
    moveEntry(NO_SESSION_DRAFT_KEY, chat.activeTabId);
  }, [chat.activeTabId, moveEntry]);

  // 面板可见且工作集为 0：补一张纯本地草稿页签。
  // 列表没读到（sessionsLoaded=false / listError）时不假装有会话；
  // 首次初始化（含恢复本地工作集）完成前更不能抢跑，否则恢复会被一张新草稿顶掉。
  useEffect(() => {
    if (!isVisible || !sessionsLoaded || !tabsInitialized || tabs.length > 0 || listError !== null) return;
    openDraftTab();
  }, [isVisible, listError, openDraftTab, sessionsLoaded, tabs.length, tabsInitialized]);

  const closeTab = useCallback(
    (tabId: string) => {
      const closing = tabs.find((tab) => tab.id === tabId);
      if (closing === undefined) return;
      clearEntry(tabId);
      if (isVisible && tabs.length === 1) openDraftTab();
      closeSession(tabId);
    },
    [clearEntry, closeSession, isVisible, openDraftTab, tabs],
  );

  const activeTab = chat.activeTab;
  const isDraft = activeTab?.kind === "draft";
  const activeSession = chat.activeSession;
  const composerModel = isDraft ? (chat.draftModel ?? defaultModel) : (activeSession?.model ?? defaultModel);
  const composerWebEnabled = isDraft ? chat.draftWebEnabled : (activeSession?.web_enabled ?? false);
  const composerDisabled = chat.activeTabId === null || chat.isLoadingMessages || composerModel.length === 0;
  const clearFocusSession = useCallback(() => setFocusSessionId(null), []);
  const {
    pickerError: attachmentPickerError,
    canAttach,
    attachmentHint,
    canRetryFailed,
    handleAddFiles,
    prepareAttachments,
    retryFailed,
    removeAttachment,
  } = useChatAttachments({
    activeTabId: chat.activeTabId,
    isDraft: isDraft === true,
    activeSessionId: chat.activeSessionId,
    sessionModel: composerModel,
    defaultModel,
    availableModels,
    visionModels,
    attachments: drafts.attachments,
    addAttachments: drafts.addAttachments,
    updateAttachment: drafts.updateAttachment,
    removeAttachment: drafts.removeAttachment,
  });

  useEffect(() => () => clearChatAttachmentUrls(), []);

  return (
    <div className="chat-panel" ref={panelRef}>
      <ChatSessionTabs
        tabs={chat.tabs}
        activeTabId={chat.activeTabId}
        focusSessionId={focusSessionId}
        libraryOpen={libraryOpen}
        onActivate={(tabId) => {
          setLibraryOpen(false);
          chat.selectSession(tabId);
        }}
        onCloseTab={closeTab}
        onFocusHandled={clearFocusSession}
        onNew={() => {
          setLibraryOpen(false);
          chat.openDraftTab();
        }}
        onToggleLibrary={() => {
          setPickerOpen(false);
          const next = !libraryOpen;
          setLibraryOpen(next);
          if (next) void chat.retrySessions();
        }}
        onCollapse={onClose}
      />
      {settingsLoadFailed && composerModel.length === 0 ? (
        <div className="chat-panel__error" role="alert">
          <span>{t("默认会话模型配置没读到，暂时无法发送。")}</span>
          {onRetrySettings ? (
            <Button variant="quiet" size="dense" onClick={onRetrySettings}>
              {t("重试")}
            </Button>
          ) : null}
        </div>
      ) : null}
      {chat.streamError !== null ? (
        <div className="chat-panel__error" role="alert">
          <span>{formatErrorFact(chat.streamError)}</span>
          <Button variant="quiet" size="dense" onClick={chat.clearStreamError}>
            {t("知道了")}
          </Button>
        </div>
      ) : null}
      {chat.streamNotice !== null ? (
        <div className="chat-panel__notice" role="status">
          <span>{chat.streamNotice}</span>
          <Button variant="quiet" size="dense" onClick={chat.clearStreamNotice}>
            {t("知道了")}
          </Button>
        </div>
      ) : null}
      {chat.actionError !== null ? (
        <div className="chat-panel__error" role="alert">
          <span>{formatErrorFact(chat.actionError)}</span>
          <Button variant="quiet" size="dense" onClick={chat.clearActionError}>
            {t("知道了")}
          </Button>
        </div>
      ) : null}
      {chat.projectionError !== null && chat.items.length > 0 ? (
        <div className="chat-panel__error" role="alert">
          <span>{formatErrorFact(chat.projectionError)}</span>
          <Button variant="quiet" size="dense" onClick={chat.retryProjection}>
            {t("重试")}
          </Button>
        </div>
      ) : null}
      {chat.listError !== null && chat.activeTabId !== null && !libraryOpen ? (
        <div className="chat-panel__error" role="alert">
          <span>{formatErrorFact(chat.listError)}</span>
          <Button
            variant="quiet"
            size="dense"
            onClick={() => {
              void chat.retrySessions();
            }}
          >
            {t("重试")}
          </Button>
        </div>
      ) : null}
      {chat.streamStatus === "stalled" ? (
        <div className="chat-panel__stalled" role="status">
          <span>{t("连接已断开，本轮可能仍在生成。")}</span>
          <Button variant="quiet" size="dense" onClick={chat.retryConnection}>
            {t("重新连接")}
          </Button>
        </div>
      ) : null}
      <div
        aria-labelledby={chat.activeTabId === null ? undefined : `workspace-chat-session-tab-${chat.activeTabId}`}
        className="chat-panel__body"
        hidden={libraryOpen}
        id="workspace-chat-session-panel"
        role="tabpanel"
      >
        <ChatMessageList
          activeSessionId={chat.activeSessionId}
          activeTabId={chat.activeTabId}
          isLoadingMessages={chat.isLoadingMessages}
          isLoadingSessions={chat.isLoadingSessions}
          isVisible={isVisible && !libraryOpen}
          items={chat.items}
          listError={chat.listError}
          projectionError={chat.projectionError}
          referencedReports={chat.referencedReports}
          retryableTurnId={chat.retryableTurnId}
          scrollToBottomToken={scrollToBottomToken}
          sessionsCount={chat.sessions.length}
          sessionsLoaded={chat.sessionsLoaded}
          streamStatus={chat.streamStatus}
          streaming={chat.streaming}
          onEditTurn={(content) => chat.editLastTurn(content, { workspaceSymbol, workspaceTimeframe })}
          onRetryList={() => {
            void chat.retrySessions();
          }}
          onRetryProjection={chat.retryProjection}
          onRetryTurn={chat.retryLastTurn}
        />
        <div className="chat-panel__composer-dock">
          <ChatReferencePicker
            isOpen={pickerOpen}
            isLoading={references.isLoading}
            loadError={references.loadError}
            pendingReferences={drafts.pendingReferences}
            reports={references.candidates}
            total={references.total}
            hasMore={references.hasMore}
            isLoadingMore={references.isLoadingMore}
            loadMoreError={references.loadMoreError}
            onClose={closePicker}
            onLoadMore={() => {
              void references.loadMore();
            }}
            onRetry={() => {
              void references.reload();
            }}
            onToggleReference={(reportId) => {
              if (drafts.pendingReferences.includes(reportId)) drafts.removePendingReference(reportId);
              else drafts.addPendingReference(reportId);
            }}
          />
          <ChatComposer
            key={chat.activeTabId ?? "none"}
            availableModels={availableModels}
            visionModels={visionModels}
            disabled={composerDisabled}
            isStreaming={chat.streaming !== null}
            isStopping={chat.isStopping}
            attachments={drafts.attachments}
            attachmentError={attachmentPickerError}
            attachmentHint={attachmentHint}
            attachmentsEnabled={canAttach}
            canRetryFailed={canRetryFailed}
            context={chat.context}
            pendingReferences={drafts.pendingReferences}
            referenceButtonRef={referenceButtonRef}
            referencePickerOpen={pickerOpen}
            referencedReports={chat.referencedReports}
            reports={references.candidates}
            workspaceSymbol={workspaceSymbol}
            workspaceTimeframe={workspaceTimeframe}
            sessionModel={composerModel}
            sessionWebEnabled={composerWebEnabled}
            value={drafts.draft}
            onValueChange={drafts.setDraft}
            onAddAttachments={handleAddFiles}
            onRemoveAttachment={removeAttachment}
            onRetryFailedAttachments={retryFailed}
            onRemoveReference={drafts.removePendingReference}
            onSessionModelChange={(model) => {
              if (isDraft) {
                chat.setDraftModel(model);
                return;
              }
              if (chat.activeSessionId !== null) {
                void chat.setSessionModel(chat.activeSessionId, model);
              }
            }}
            onSessionWebEnabledChange={(webEnabled) => {
              if (isDraft) {
                chat.setDraftWebEnabled(webEnabled);
                return;
              }
              if (chat.activeSessionId !== null) {
                void chat.setSessionWebEnabled(chat.activeSessionId, webEnabled);
              }
            }}
            onSend={async (content, referencedReportIds) => {
              // 发送期间用户可能继续输入或切走：锁定发送页签、正文版本号及附件快照，避免误清等待期间新打的字。
              const sendTabId = chat.activeTabId;
              const sendDraftVersion = sendTabId !== null ? drafts.getDraftVersion(sendTabId) : 0;
              const sendEntries = [...drafts.attachments];
              const prepare =
                sendEntries.length > 0
                  ? (sessionId: string) =>
                      prepareAttachments(sessionId, {
                        tabKey: sendTabId ?? undefined,
                        entries: sendEntries,
                      })
                  : undefined;
              await chat.send(content, referencedReportIds, prepare, { workspaceSymbol, workspaceTimeframe });
              if (sendTabId !== null) {
                drafts.clearSentEntry(
                  sendTabId,
                  sendDraftVersion,
                  referencedReportIds,
                  sendEntries.map((entry) => entry.localId),
                );
              }
              setScrollToBottomToken((token) => token + 1);
            }}
            onStop={() => {
              void chat.stop();
            }}
            onToggleReferencePicker={() => setPickerOpen((current) => !current)}
          />
        </div>
      </div>
      {libraryOpen ? (
        <div className="chat-panel__body">
          <ChatSessionLibrary
            activeSessionId={chat.activeSessionId}
            hasMoreSessions={chat.hasMoreSessions}
            isLoadingMoreSessions={chat.isLoadingMoreSessions}
            isLoadingSessions={chat.isLoadingSessions}
            isStreaming={chat.streaming !== null}
            isStopping={chat.isStopping}
            listError={chat.listError}
            loadMoreError={chat.loadMoreError}
            openSessionIds={chat.openSessionIds}
            sessions={chat.sessions}
            sessionsLoaded={chat.sessionsLoaded}
            sessionsTotal={chat.sessionsTotal}
            onLoadMore={chat.loadMoreSessions}
            onRetryList={() => {
              void chat.retrySessions();
            }}
            onStop={() => {
              void chat.stop();
            }}
            onStopSession={async (sessionId) => {
              try {
                await stopChatTurn(sessionId);
              } catch (err) {
                if (!(err instanceof GatewayRequestError && err.status === 409)) {
                  throw err;
                }
              } finally {
                await chat.retrySessions();
              }
            }}
            onOpen={(sessionId) => {
              setLibraryOpen(false);
              setFocusSessionId(sessionId);
              chat.selectSession(sessionId);
            }}
            onRemove={async (sessionId) => {
              await chat.removeSession(sessionId);
              clearEntry(sessionId);
            }}
            onRename={chat.renameSession}
          />
        </div>
      ) : null}
    </div>
  );
}
