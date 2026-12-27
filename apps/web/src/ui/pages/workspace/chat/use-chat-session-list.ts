/**
 * Chat 会话列表与分页。
 *
 * 列表读取失败与「读到了，确实没有」分开：`refreshSessions` 失败返回 `null` 且只写
 * `listError`，不再和消息/动作共用一个会互相覆盖的 error。更早页失败写 `loadMoreError`，
 * 由会话库在加载按钮旁就地显示。
 */

import { useCallback, useRef, useState, type RefObject } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { listChatSessions } from "@/ui/domains/chat/chat-client";
import type { ChatSessionModel } from "@/generated/gateway-response-contracts";

const SESSION_PAGE_SIZE = 50;

function mergeSessions(current: ChatSessionModel[], page: ChatSessionModel[]): ChatSessionModel[] {
  const byId = new Map(current.map((session) => [session.session_id, session]));
  for (const session of page) byId.set(session.session_id, session);
  return [...byId.values()].sort(
    (left, right) => right.updated_at.localeCompare(left.updated_at) || right.session_id.localeCompare(left.session_id),
  );
}

function mergeFirstPage(
  current: ChatSessionModel[],
  page: { items: ChatSessionModel[]; total: number },
  serverKnownIds: ReadonlySet<string>,
): ChatSessionModel[] {
  // 尚未在服务端分页响应里出现过的本地新建会话（并发 refresh 尚在途中）保留，不误判为已被外部删除。
  const unconfirmedLocal = current.filter((item) => !serverKnownIds.has(item.session_id));
  if (page.items.length === 0 || page.items.length >= page.total) {
    return mergeSessions(unconfirmedLocal, page.items);
  }
  const sortedFirstPage = mergeSessions([], page.items);
  const tail = sortedFirstPage[sortedFirstPage.length - 1];
  if (tail === undefined) return mergeSessions(unconfirmedLocal, sortedFirstPage);
  const olderLoaded = current.filter(
    (item) =>
      !serverKnownIds.has(item.session_id) ||
      tail.updated_at.localeCompare(item.updated_at) > 0 ||
      (tail.updated_at === item.updated_at && tail.session_id.localeCompare(item.session_id) > 0),
  );
  return mergeSessions(olderLoaded, sortedFirstPage);
}

interface ChatSessionList {
  sessions: ChatSessionModel[];
  sessionsRef: RefObject<ChatSessionModel[]>;
  sessionsTotal: number;
  /** 与 `sessionsTotal` 同步更新的 ref：初始化 effect 在同一拍里要拿总数判完整性。 */
  sessionsTotalRef: RefObject<number>;
  sessionsLoaded: boolean;
  setSessions: (next: ChatSessionModel[]) => void;
  hasMoreSessions: boolean;
  isLoadingSessions: boolean;
  isLoadingMoreSessions: boolean;
  listError: ErrorFact | null;
  loadMoreError: ErrorFact | null;
  refreshSessions: () => Promise<ChatSessionModel[] | null>;
  loadMoreSessions: () => Promise<void>;
  clearListError: () => void;
  clearLoadMoreError: () => void;
  adjustSessionTotal: (delta: number) => void;
}

export function useChatSessionList(): ChatSessionList {
  const [sessions, setSessionsState] = useState<ChatSessionModel[]>([]);
  const [sessionsTotal, setSessionsTotal] = useState(0);
  const sessionsTotalRef = useRef(0);
  const [sessionsLoaded, setSessionsLoaded] = useState(false);
  const [isLoadingSessions, setIsLoadingSessions] = useState(false);
  const [isLoadingMoreSessions, setIsLoadingMoreSessions] = useState(false);
  const [listError, setListError] = useState<ErrorFact | null>(null);
  const [loadMoreError, setLoadMoreError] = useState<ErrorFact | null>(null);
  const sessionsRef = useRef<ChatSessionModel[]>([]);
  const serverKnownIdsRef = useRef<Set<string>>(new Set());

  const setSessions = useCallback((next: ChatSessionModel[]) => {
    sessionsRef.current = next;
    setSessionsState(next);
  }, []);

  const clearListError = useCallback(() => setListError(null), []);
  const clearLoadMoreError = useCallback(() => setLoadMoreError(null), []);

  const refreshSessions = useCallback(async (): Promise<ChatSessionModel[] | null> => {
    setIsLoadingSessions(true);
    setListError(null);
    try {
      const page = await listChatSessions(SESSION_PAGE_SIZE, 0);
      const merged = mergeFirstPage(sessionsRef.current, page, serverKnownIdsRef.current);
      for (const item of page.items) serverKnownIdsRef.current.add(item.session_id);
      const effectiveTotal = Math.max(page.total, merged.length);
      setSessions(merged);
      sessionsTotalRef.current = effectiveTotal;
      setSessionsTotal(effectiveTotal);
      setSessionsLoaded(true);
      return merged;
    } catch (err) {
      setListError(gatewayErrorFact(err, "会话"));
      return null;
    } finally {
      setIsLoadingSessions(false);
    }
  }, [setSessions]);

  const loadMoreSessions = useCallback(async () => {
    if (isLoadingMoreSessions || sessionsRef.current.length >= sessionsTotal) return;
    setIsLoadingMoreSessions(true);
    setLoadMoreError(null);
    try {
      const page = await listChatSessions(SESSION_PAGE_SIZE, sessionsRef.current.length);
      for (const item of page.items) serverKnownIdsRef.current.add(item.session_id);
      setSessions(mergeSessions(sessionsRef.current, page.items));
      sessionsTotalRef.current = page.total;
      setSessionsTotal(page.total);
      setSessionsLoaded(true);
    } catch (err) {
      setLoadMoreError(gatewayErrorFact(err, "会话"));
    } finally {
      setIsLoadingMoreSessions(false);
    }
  }, [isLoadingMoreSessions, sessionsTotal, setSessions]);

  const adjustSessionTotal = useCallback((delta: number) => {
    setSessionsTotal((current) => Math.max(0, current + delta));
  }, []);

  return {
    sessions,
    sessionsRef,
    sessionsTotal,
    sessionsTotalRef,
    sessionsLoaded,
    setSessions,
    hasMoreSessions: sessions.length < sessionsTotal,
    isLoadingSessions,
    isLoadingMoreSessions,
    listError,
    loadMoreError,
    refreshSessions,
    loadMoreSessions,
    clearListError,
    clearLoadMoreError,
    adjustSessionTotal,
  };
}
