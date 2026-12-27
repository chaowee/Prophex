/**
 * Chat 引用报告候选列表的读取与分页。
 *
 * 如实维护已载入条数、服务端总数与「加载更早的」分页状态，保持面板壳层只负责编排。
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useT } from "@/ui/lib/i18n/ui-language";
import { listChatReferenceCandidates } from "@/ui/domains/chat/chat-client";
import type { ChatReferenceCandidate } from "@/ui/domains/chat/chat-types";

export function useChatReferenceCandidates({ isVisible, pickerOpen }: { isVisible: boolean; pickerOpen: boolean }) {
  const t = useT();
  const [candidates, setCandidates] = useState<ChatReferenceCandidate[]>([]);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isLoadingMore, setIsLoadingMore] = useState(false);
  const [loadError, setLoadError] = useState<ErrorFact | null>(null);
  const [loadMoreError, setLoadMoreError] = useState<ErrorFact | null>(null);
  const [strategicLoadFailed, setStrategicLoadFailed] = useState(false);
  const nextOffsetRef = useRef(0);
  const strategicCountRef = useRef(0);
  const loadingMoreRef = useRef(false);

  const reload = useCallback(async () => {
    setIsLoading(true);
    setLoadError(null);
    setLoadMoreError(null);
    setStrategicLoadFailed(false);
    try {
      const page = await listChatReferenceCandidates(0);
      nextOffsetRef.current = page.nextOffset;
      strategicCountRef.current = page.strategicCount ?? 0;
      setStrategicLoadFailed(Boolean(page.strategicLoadFailed));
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
        setTotal(page.hasMore ? Math.max(page.total + strategicCountRef.current, merged.length) : merged.length);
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

  const candidateLabels = useMemo(() => {
    const map: Record<string, string> = {};
    for (const item of candidates) {
      if (item.kind === "strategic_research" || item.report_id.startsWith("res_")) {
        map[item.report_id] = t("战略研报 · {title}", {
          title: (item.title || item.symbol || item.report_id).slice(0, 26),
        });
      } else {
        map[item.report_id] = item.summary?.primary_timeframe
          ? `${item.symbol} ${item.summary.primary_timeframe}`
          : item.symbol;
      }
    }
    return map;
  }, [candidates, t]);

  return {
    candidates,
    candidateLabels,
    total,
    hasMore,
    isLoading,
    isLoadingMore,
    loadError,
    loadMoreError,
    strategicLoadFailed,
    reload,
    loadMore,
  };
}
