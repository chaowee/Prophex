/**
 * Chat 引用报告候选列表的读取与分页。
 *
 * 从 `ChatPanel` 拆出以保持面板壳层行数充裕，并如实维护已载入条数、服务端总数与「加载更早的」分页状态。
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { listChatReferenceCandidates } from "./chat-client";
import type { ChatReferenceCandidate } from "./chat-types";

export function useChatReferenceCandidates({ isVisible, pickerOpen }: { isVisible: boolean; pickerOpen: boolean }) {
  const [candidates, setCandidates] = useState<ChatReferenceCandidate[]>([]);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState<ErrorFact | null>(null);
  const [loadMoreError, setLoadMoreError] = useState<ErrorFact | null>(null);
  const nextOffsetRef = useRef(0);
  const loadingMoreRef = useRef(false);

  const reload = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    setLoadMoreError(null);
    try {
      const page = await listChatReferenceCandidates(0);
      nextOffsetRef.current = page.nextOffset;
      setCandidates(page.items);
      setTotal(page.total);
      setHasMore(page.hasMore);
    } catch (err) {
      setLoadError(gatewayErrorFact(err, "报告"));
    } finally {
      setIsLoading(false);
    }
  }, []);

  const loadMore = useCallback(async () => {
    if (loadingMoreRef.current || !hasMore) return;
    loadingMoreRef.current = true;
    setIsLoadingMore(true);
    setLoadMoreError(null);
    try {
      const page = await listChatReferenceCandidates(nextOffsetRef.current);
      nextOffsetRef.current = page.nextOffset;
      setCandidates((current) => {
        const seen = new Set(current.map((item) => item.report_id));
        const appended = page.items.filter((item) => !seen.has(item.report_id));
        const merged = [...current, ...appended];
        setTotal(page.hasMore ? Math.max(page.total, merged.length) : merged.length);
        return merged;
      });
      setHasMore(page.hasMore);
    } catch (err) {
      setLoadMoreError(gatewayErrorFact(err, "报告"));
    } finally {
      loadingMoreRef.current = false;
      setIsLoadingMore(false);
    }
  }, [hasMore]);

  useEffect(() => {
    if (!isVisible) return;
    void reload();
  }, [isVisible, reload]);

  useEffect(() => {
    if (!isVisible || !pickerOpen) return;
    void reload();
  }, [isVisible, pickerOpen, reload]);

  return {
    candidates,
    total,
    hasMore,
    isLoading,
    isLoadingMore,
    loadError,
    loadMoreError,
    reload,
    loadMore,
  };
}
