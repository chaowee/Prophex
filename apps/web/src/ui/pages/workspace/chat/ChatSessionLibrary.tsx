/**
 * 会话库：浏览已载入的全部会话，打开为页签、重命名、删除、加载更早。
 *
 * 搜索只覆盖已载入页，界面如实标注；列表/更早页/行内动作各有自己的错误位与重试。
 * 删除是不可撤销操作：danger-ghost、二次确认、in-flight 不关闭；Escape 先处理行内
 * rename/confirm，再由 ChatPanel 决定是否关库。
 */

import { useEffect, useRef, useState } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { formatErrorFact, gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { formatTimestampOrDash } from "@/ui/lib/presentation";
import { Button } from "@/ui/primitives/button";
import { InlineConfirm } from "@/ui/primitives/confirm";
import { TextInput } from "@/ui/primitives/text-input/TextInput";

import type { ChatSessionModel } from "@/generated/gateway-response-contracts";
import {
  CHAT_SESSION_EMPTY_TITLE,
  CHAT_SESSION_LOADING_TITLE,
  CHAT_SESSION_READ_FAILED_TITLE,
  ChatStateBlock,
} from "./ChatStateBlock";

export function ChatSessionLibrary({
  sessions,
  sessionsTotal,
  sessionsLoaded,
  activeSessionId,
  openSessionIds,
  hasMoreSessions,
  isLoadingSessions,
  isLoadingMoreSessions,
  listError = null,
  loadMoreError = null,
  isStreaming = false,
  isStopping = false,
  onOpen,
  onRename,
  onRemove,
  onLoadMore,
  onRetryList,
  onStop,
  onStopSession,
}: {
  sessions: ChatSessionModel[];
  sessionsTotal: number;
  sessionsLoaded: boolean;
  activeSessionId: string | null;
  openSessionIds: string[];
  hasMoreSessions: boolean;
  isLoadingSessions: boolean;
  isLoadingMoreSessions: boolean;
  listError?: ErrorFact | null;
  loadMoreError?: ErrorFact | null;
  isStreaming?: boolean;
  isStopping?: boolean;
  onOpen: (sessionId: string) => void;
  onRename: (sessionId: string, title: string) => Promise<void>;
  onRemove: (sessionId: string) => Promise<void>;
  onLoadMore: () => Promise<void>;
  onRetryList?: () => void;
  onStop?: () => void;
  onStopSession?: (sessionId: string) => Promise<void>;
}) {
  const t = useT();
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [confirmingDeleteId, setConfirmingDeleteId] = useState<string | null>(null);
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [rowError, setRowError] = useState<{ sessionId: string; fact: ErrorFact } | null>(null);
  const renameRef = useRef<HTMLInputElement | null>(null);
  const libraryRef = useRef<HTMLElement | null>(null);
  const rowRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const deleteButtonRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  useEffect(() => {
    if (renamingId !== null) renameRef.current?.focus();
  }, [renamingId]);

  // 当前会话可能在上百行之外：打开库时把它滚进视野。
  useEffect(() => {
    if (activeSessionId === null) return;
    const row = rowRefs.current[activeSessionId];
    if (row && typeof row.scrollIntoView === "function") {
      row.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  }, [activeSessionId]);

  const startRename = (session: ChatSessionModel) => {
    setConfirmingDeleteId(null);
    setRowError(null);
    setRenameDraft(session.title);
    setRenamingId(session.session_id);
  };

  const submitRename = async (sessionId: string) => {
    const trimmed = renameDraft.trim();
    if (!trimmed || pendingId !== null) return;
    setPendingId(sessionId);
    setRowError(null);
    try {
      await onRename(sessionId, trimmed);
      setRenamingId(null);
      setRenameDraft("");
      rowRefs.current[sessionId]?.focus();
    } catch (err) {
      setRowError({ sessionId, fact: gatewayErrorFact(err, "会话") });
    } finally {
      setPendingId(null);
    }
  };

  const submitDelete = async (sessionId: string) => {
    if (pendingId !== null) return;
    const rowsBefore = Array.from(
      libraryRef.current?.querySelectorAll<HTMLButtonElement>(".chat-session-library__main") ?? [],
    );
    const deletedIndex = rowsBefore.indexOf(rowRefs.current[sessionId] as HTMLButtonElement);
    setPendingId(sessionId);
    setRowError(null);
    try {
      await onRemove(sessionId);
      setConfirmingDeleteId(null);
      const rowsAfter = Array.from(
        libraryRef.current?.querySelectorAll<HTMLButtonElement>(".chat-session-library__main") ?? [],
      );
      const nextRow = rowsAfter[deletedIndex] ?? rowsAfter[deletedIndex - 1] ?? null;
      (nextRow ?? libraryRef.current)?.focus();
    } catch (err) {
      setRowError({ sessionId, fact: gatewayErrorFact(err, "会话") });
    } finally {
      setPendingId(null);
    }
  };

  const submitStopSession = async (sessionId: string) => {
    if (!onStopSession || pendingId !== null) return;
    setPendingId(sessionId);
    setRowError(null);
    try {
      await onStopSession(sessionId);
    } catch (err) {
      setRowError({ sessionId, fact: gatewayErrorFact(err, "会话") });
    } finally {
      setPendingId(null);
    }
  };

  const cancelDelete = (sessionId: string) => {
    setConfirmingDeleteId(null);
    requestAnimationFrame(() => deleteButtonRefs.current[sessionId]?.focus());
  };

  const innerLayerOpen = renamingId !== null || confirmingDeleteId !== null;

  // rename/confirm 是库内的更深一层：焦点在库里时先消费 Escape；ChatPanel 看到 marker 会让行。
  useEffect(() => {
    if (!innerLayerOpen) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape") return;
      const root = libraryRef.current;
      if (root === null || !root.contains(document.activeElement)) return;
      event.preventDefault();
      event.stopPropagation();
      if (pendingId !== null) return;
      if (renamingId !== null) {
        const prevId = renamingId;
        setRenamingId(null);
        setRenameDraft("");
        requestAnimationFrame(() => {
          libraryRef.current?.querySelector<HTMLButtonElement>(`[data-session-id="${prevId}"] button`)?.focus();
        });
        return;
      }
      if (confirmingDeleteId !== null) cancelDelete(confirmingDeleteId);
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [confirmingDeleteId, innerLayerOpen, pendingId, renamingId]);

  const meta =
    hasMoreSessions && sessionsLoaded
      ? t("已载入 {loaded} / {total}；可加载更早会话。", { loaded: sessions.length, total: sessionsTotal })
      : null;

  const showHead = meta !== null || isStreaming || (listError !== null && sessionsLoaded);

  return (
    <section
      ref={libraryRef}
      aria-label={t("全部会话")}
      className="chat-session-library"
      data-chat-inner-layer={innerLayerOpen ? "true" : undefined}
      id="workspace-chat-session-library"
      tabIndex={-1}
    >
      {showHead ? (
        <div className="chat-session-library__head">
          {meta !== null ? <p className="chat-session-library__meta">{meta}</p> : null}
          {isStreaming ? (
            <div className="chat-session-library__generating" role="status">
              <span>{t("当前会话正在生成")}</span>
              {onStop ? (
                <Button variant="quiet" size="dense" disabled={isStopping} onClick={onStop}>
                  {isStopping ? t("正在停止……") : t("停止")}
                </Button>
              ) : null}
            </div>
          ) : null}
          {listError !== null && sessionsLoaded ? (
            <div className="chat-session-library__error" role="alert">
              <span>{formatErrorFact(listError)}</span>
              {onRetryList ? (
                <Button variant="quiet" size="dense" onClick={onRetryList}>
                  {t("重试")}
                </Button>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : null}
      <div className="chat-session-library__scroll">
        {!sessionsLoaded ? (
          listError !== null ? (
            <ChatStateBlock
              title={t(CHAT_SESSION_READ_FAILED_TITLE)}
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
          ) : (
            <ChatStateBlock title={t(CHAT_SESSION_LOADING_TITLE)} busy={isLoadingSessions} />
          )
        ) : sessions.length === 0 ? (
          <ChatStateBlock title={t(CHAT_SESSION_EMPTY_TITLE)} detail={t("点上方「+」新建一个。")} />
        ) : (
          <ul className="chat-session-library__list">
            {sessions.map((session) => {
              const active = session.session_id === activeSessionId;
              const open = openSessionIds.includes(session.session_id);
              const busy = pendingId === session.session_id;
              const confirming = confirmingDeleteId === session.session_id;
              const confirmId = `chat-session-delete-${session.session_id}`;
              const titleId = `chat-session-title-${session.session_id}`;
              const subId = `chat-session-sub-${session.session_id}`;
              const error = rowError?.sessionId === session.session_id ? formatErrorFact(rowError.fact) : null;
              return (
                <li
                  className="chat-session-library__row"
                  data-confirming={confirming ? "true" : undefined}
                  data-session-id={session.session_id}
                  key={session.session_id}
                >
                  <button
                    ref={(element) => {
                      rowRefs.current[session.session_id] = element;
                    }}
                    type="button"
                    aria-current={active ? "true" : undefined}
                    aria-labelledby={titleId}
                    aria-describedby={subId}
                    className={`chat-session-library__main${active ? " is-active" : ""}`}
                    title={session.title || t("新会话")}
                    onClick={() => onOpen(session.session_id)}
                  >
                    <span className="chat-session-library__title" id={titleId}>
                      {session.title || t("新会话")}
                    </span>
                    <span className="chat-session-library__sub" id={subId}>
                      {formatTimestampOrDash(session.updated_at)}
                      {active ? t(" · 当前页签") : open ? t(" · 已打开") : ""}
                      {!active && session.has_active_turn ? t(" · 正在生成") : ""}
                    </span>
                  </button>
                  <div className="chat-session-library__actions">
                    {!active && session.has_active_turn && onStopSession ? (
                      <Button
                        variant="quiet"
                        size="dense"
                        disabled={busy}
                        aria-busy={busy || undefined}
                        onClick={() => {
                          void submitStopSession(session.session_id);
                        }}
                      >
                        {busy ? t("正在停止……") : t("停止")}
                      </Button>
                    ) : null}
                    <Button
                      variant="quiet"
                      size="dense"
                      disabled={busy}
                      aria-busy={busy || undefined}
                      onClick={() => startRename(session)}
                    >
                      {t("重命名")}
                    </Button>
                    <Button
                      ref={(element) => {
                        deleteButtonRefs.current[session.session_id] = element;
                      }}
                      aria-controls={confirming ? confirmId : undefined}
                      aria-expanded={confirming || undefined}
                      variant="danger-ghost"
                      size="dense"
                      disabled={busy}
                      onClick={() => {
                        setRenamingId(null);
                        setRowError(null);
                        setConfirmingDeleteId(session.session_id);
                      }}
                    >
                      {t("删除")}
                    </Button>
                  </div>
                  {confirming ? (
                    <InlineConfirm
                      busy={busy}
                      busyLabel={t("正在删除……")}
                      cancelLabel={t("取消")}
                      className="chat-session-library__confirm"
                      confirmLabel={t("确认删除")}
                      id={confirmId}
                      message={t("删除该会话与全部记录？此操作不可撤销。")}
                      onCancel={() => cancelDelete(session.session_id)}
                      onConfirm={() => {
                        void submitDelete(session.session_id);
                      }}
                    />
                  ) : null}
                  {renamingId === session.session_id ? (
                    <form
                      className="chat-session-library__rename"
                      onSubmit={(event) => {
                        event.preventDefault();
                        void submitRename(session.session_id);
                      }}
                    >
                      <TextInput
                        ref={renameRef}
                        aria-label={t("新的会话标题")}
                        size="dense"
                        value={renameDraft}
                        onChange={(event) => setRenameDraft(event.target.value)}
                      />
                      <div className="chat-session-library__rename-actions">
                        <Button
                          variant="solid"
                          size="dense"
                          type="submit"
                          disabled={busy}
                          aria-busy={busy || undefined}
                        >
                          {t("保存")}
                        </Button>
                        <Button
                          variant="quiet"
                          size="dense"
                          disabled={busy}
                          onClick={() => {
                            setRenamingId(null);
                            setRenameDraft("");
                          }}
                        >
                          {t("取消")}
                        </Button>
                      </div>
                    </form>
                  ) : null}
                  {error !== null ? (
                    <p className="chat-session-library__row-error" role="alert">
                      {error}
                    </p>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
        {hasMoreSessions ? (
          <div className="chat-session-library__more">
            <Button
              variant="quiet"
              size="dense"
              disabled={isLoadingMoreSessions}
              aria-busy={isLoadingMoreSessions || undefined}
              onClick={() => {
                void onLoadMore();
              }}
            >
              {isLoadingMoreSessions ? t("正在加载……") : t("加载更早会话")}
            </Button>
            {loadMoreError !== null ? (
              <p className="chat-session-library__row-error" role="alert">
                {formatErrorFact(loadMoreError)}
              </p>
            ) : null}
          </div>
        ) : null}
      </div>
    </section>
  );
}
