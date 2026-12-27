import { useCallback, useRef, useState, type Dispatch, type SetStateAction } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";
import { gatewayErrorFact, type MessageFact } from "@/ui/lib/gateway-client";
import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";
import { loadWatchlist, removeWatchlistSymbol, reorderWatchlistSymbols } from "@/ui/domains/workspace/watchlist-client";
import { readWorkspaceView } from "@/ui/pages/workspace/workspace-view";
import { resolveSelectedSymbol } from "./app-utils";
import type { AppMode } from "./app-mode";
import { useWatchlistAdd } from "./use-watchlist-add";
import type { WatchlistQuotesState } from "./use-watchlist-quotes";

export function useWatchlistMutations({
  searchQuery,
  setSelectedSymbolId,
  setSearchQuery,
  setMode,
  quotes,
}: {
  searchQuery: string;
  setSelectedSymbolId: Dispatch<SetStateAction<string>>;
  setSearchQuery: Dispatch<SetStateAction<string>>;
  setMode: (mode: AppMode) => void;
  quotes: WatchlistQuotesState;
}) {
  const t = useT();
  const notify = useOptionalNotify();
  const { symbolsRef, setSymbols, commitSymbols } = quotes;

  const [watchlistFeedback, setWatchlistFeedback] = useState<MessageFact | null>(null);
  const [isAdding, setIsAdding] = useState(false);
  const [isReordering, setIsReordering] = useState(false);
  const [removingSymbols, setRemovingSymbols] = useState<Set<string>>(() => new Set());
  const watchlistSeqRef = useRef(0);
  const reorderInFlightRef = useRef(false);
  // 本地写操作在飞时，心跳同步带回来的列表可能是**写之前**读到的；让它落地就会把用户
  // 刚做的增删/排序覆盖回旧状态。计数而不是布尔：加自选与删自选可以同时发生。
  const mutationsInFlightRef = useRef(0);
  // 上次工作台的交易对只在首次列表落地时消费一次；后续心跳不能把用户当前选择抢回去。
  const initialSelectionPendingRef = useRef(true);
  const searchQueryRef = useRef(searchQuery);
  searchQueryRef.current = searchQuery;

  // 自选的持久化只有一个来源：网关（POST/DELETE/PUT /api/v1/watchlist）。这里只采用网关
  // 返回的列表，前端不自己存一份、也不替空列表补一份。
  const applyWatchlistItems = useCallback(
    (watchlistItems: MarketSymbolsResponseItem[], preferredSymbol?: string) => {
      // 本地写操作在飞：这份列表可能是写之前的快照，不采用。写路径会采用自己的响应。
      if (mutationsInFlightRef.current > 0) return;
      commitSymbols(watchlistItems);
      const restored = initialSelectionPendingRef.current ? readWorkspaceView().symbol : "";
      initialSelectionPendingRef.current = false;
      // 显式 preferred（加自选/刷新）优先；否则首次用上次工作台，之后保留当前选择。
      setSelectedSymbolId((current) => resolveSelectedSymbol(watchlistItems, preferredSymbol ?? (restored || current)));
    },
    [commitSymbols, initialSelectionPendingRef, mutationsInFlightRef, setSelectedSymbolId],
  );

  const refreshWatchlistState = useCallback(
    async (preferredSymbol?: string) => {
      const seq = ++watchlistSeqRef.current;
      const watchlistItems = await loadWatchlist();
      if (seq !== watchlistSeqRef.current) return;
      applyWatchlistItems(watchlistItems, preferredSymbol);
    },
    [applyWatchlistItems],
  );

  const clearFeedback = useCallback(() => {
    setWatchlistFeedback(null);
  }, []);

  const beginMutation = useCallback(() => {
    mutationsInFlightRef.current += 1;
    // 同时作废任何**在写操作之前发出**的列表读取：它回来的是写之前那份数据。
    watchlistSeqRef.current += 1;
  }, [mutationsInFlightRef, watchlistSeqRef]);

  const endMutation = useCallback(() => {
    mutationsInFlightRef.current = Math.max(0, mutationsInFlightRef.current - 1);
  }, [mutationsInFlightRef]);

  const handleAddSymbol = useWatchlistAdd({
    searchQueryRef,
    symbolsRef,
    watchlistSeqRef,
    commitSymbols,
    setSelectedSymbolId,
    setMode,
    setSearchQuery,
    setWatchlistFeedback,
    setIsAdding,
    beginMutation,
    endMutation,
  });

  const handleRemoveSymbol = useCallback(
    async (symbol: string): Promise<boolean> => {
      const position = (symbolsRef.current ?? []).findIndex((item) => item.symbol === symbol);

      setRemovingSymbols((prev) => {
        const next = new Set(prev);
        next.add(symbol);
        return next;
      });
      beginMutation();
      const seq = watchlistSeqRef.current;
      try {
        const nextItems = await removeWatchlistSymbol(symbol);
        if (seq === watchlistSeqRef.current) {
          commitSymbols(nextItems, { preserveLive: true });
          setSelectedSymbolId((current) =>
            current !== symbol
              ? current
              : (nextItems[position]?.symbol ?? nextItems[position - 1]?.symbol ?? nextItems[0]?.symbol ?? ""),
          );
          setWatchlistFeedback(null);
          notify?.success(t("已将 {symbol} 移出自选", { symbol }), { scope: "workspace" });
        }
        return true;
      } catch (error) {
        if (seq === watchlistSeqRef.current) {
          setWatchlistFeedback(gatewayErrorFact(error, "自选列表"));
        }
        return false;
      } finally {
        endMutation();
        setRemovingSymbols((prev) => {
          const next = new Set(prev);
          next.delete(symbol);
          return next;
        });
      }
    },
    [beginMutation, commitSymbols, endMutation, notify, setSelectedSymbolId, symbolsRef, t, watchlistSeqRef],
  );

  /**
   * 拖拽/键盘排序：先把新顺序落到界面，再交给网关；失败时退回原顺序并说明。
   *
   * 同一时刻只接受一次排序（`reorderInFlightRef`）：两次整表替换并发时，后发的那次
   * 可能先提交、最后一次提交的反而是旧意图。一次排完再接受下一次，代价只是几百毫秒。
   */
  const handleReorderSymbols = useCallback(
    async (nextOrder: string[]) => {
      const current = symbolsRef.current;
      if (!current || reorderInFlightRef.current) return;
      const bySymbol = new Map(current.map((item) => [item.symbol, item]));
      const reordered: MarketSymbolsResponseItem[] = [];
      for (const symbol of nextOrder) {
        const item = bySymbol.get(symbol);
        if (!item) return;
        reordered.push(item);
      }
      if (reordered.length !== current.length) return;
      if (new Set(nextOrder).size !== current.length) return;
      if (reordered.every((item, index) => item.symbol === current[index]?.symbol)) return;

      reorderInFlightRef.current = true;
      setIsReordering(true);
      beginMutation();
      // `beginMutation` 已经把读取序号推高一格：这里记住的只是本次写在序号里的位置。
      const seq = watchlistSeqRef.current;
      symbolsRef.current = reordered;
      setSymbols(reordered);
      setWatchlistFeedback(null);
      try {
        const nextItems = await reorderWatchlistSymbols(nextOrder);
        if (seq === watchlistSeqRef.current) commitSymbols(nextItems, { preserveLive: true });
      } catch (error) {
        if (seq === watchlistSeqRef.current) {
          symbolsRef.current = current;
          setSymbols(current);
          setWatchlistFeedback(gatewayErrorFact(error, "自选列表"));
        }
      } finally {
        endMutation();
        reorderInFlightRef.current = false;
        setIsReordering(false);
      }
    },
    [beginMutation, commitSymbols, endMutation, reorderInFlightRef, setSymbols, symbolsRef, watchlistSeqRef],
  );

  return {
    watchlistFeedback,
    isAdding,
    isReordering,
    removingSymbols,
    applyWatchlistItems,
    refreshWatchlistState,
    clearFeedback,
    handleAddSymbol,
    handleRemoveSymbol,
    handleReorderSymbols,
  };
}
