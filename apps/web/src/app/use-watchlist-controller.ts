import { type Dispatch, type SetStateAction, useCallback, useMemo, useRef, useState } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { useOptionalNotify } from "@/ui/notifications/notification-contract";

import { gatewayErrorFact, type MessageFact } from "@/ui/lib/gateway-client";
import { loadMarketSymbols, type MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";
import {
  addWatchlistSymbol,
  loadWatchlist,
  removeWatchlistSymbol,
  reorderWatchlistSymbols,
} from "@/ui/pages/workspace/watchlist-client";
import type { MarketQuoteUpdate } from "@/ui/streams/use-market-stream-transport";

import { readWorkspaceView } from "@/ui/pages/workspace/workspace-view";

import { resolveSelectedSymbol } from "./app-utils";
import type { AppMode } from "./app-mode";
import { resolveSymbolQuery } from "./symbol-search";

interface UseWatchlistControllerOptions {
  setSelectedSymbolId: Dispatch<SetStateAction<string>>;
  searchQuery: string;
  setSearchQuery: Dispatch<SetStateAction<string>>;
  /** 这里只做过「回到工作台」一件事，不需要整个 setState 分派签名。 */
  setMode: (mode: AppMode) => void;
}

export function useWatchlistController({
  setSelectedSymbolId,
  searchQuery,
  setSearchQuery,
  setMode,
}: UseWatchlistControllerOptions) {
  const t = useT();
  const notify = useOptionalNotify();
  // `null` = 这一轮还没读到自选列表。初始就放三个符号是**替用户虚构事实**：侧栏会在任何响应
  // 到达之前显示 BTCUSDT/ETHUSDT/SOLUSDT，用户读到的是"我的自选是这三个"。
  const [symbols, setSymbols] = useState<MarketSymbolsResponseItem[] | null>(null);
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
  const symbolsRef = useRef(symbols);
  symbolsRef.current = symbols;

  const watchlistSymbolsKey = useMemo(
    () =>
      (symbols ?? [])
        .map((item) => item.symbol)
        .sort()
        .join(","),
    [symbols],
  );
  // 数组身份要跟着**字符串键**稳定，而不是跟着 `symbols` 每次新建：
  // 订阅帧由 `useMarketStreamTransport` 的一个 effect 发出，依赖里放的就是这份数组。
  // 调用方各自 `key.split(",")` 的话，每次渲染都是新数组——于是每约 120ms 一次行情 tick
  // 刷新整棵树，就多发一帧 subscribe（自选列表本身一个字节都没变）。
  const watchlistSymbols = useMemo(
    () => (watchlistSymbolsKey ? watchlistSymbolsKey.split(",") : []),
    [watchlistSymbolsKey],
  );

  // 自选的持久化只有一个来源：网关（POST/DELETE/PUT /api/v1/watchlist）。这里只采用网关
  // 返回的列表，前端不自己存一份、也不替空列表补一份。
  const applyWatchlistItems = useCallback(
    (watchlistItems: MarketSymbolsResponseItem[], preferredSymbol?: string) => {
      // 本地写操作在飞：这份列表可能是写之前的快照，不采用。写路径会采用自己的响应。
      if (mutationsInFlightRef.current > 0) return;
      setSymbols(watchlistItems);
      const restored = initialSelectionPendingRef.current ? readWorkspaceView().symbol : "";
      initialSelectionPendingRef.current = false;
      // 显式 preferred（加自选/刷新）优先；否则首次用上次工作台，之后保留当前选择。
      setSelectedSymbolId((current) => resolveSelectedSymbol(watchlistItems, preferredSymbol ?? (restored || current)));
    },
    [setSelectedSymbolId],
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

  const applyStreamQuotes = useCallback((events: MarketQuoteUpdate[]) => {
    const updates = new Map(events.map((event) => [event.symbol, event]));
    setSymbols((current) => {
      if (current === null) return current;
      let changed = false;
      const next = current.map((item) => {
        const update = updates.get(item.symbol);
        // `change_24h` 只有 `@ticker` 带得动（K 线帧里没有 24h 统计），缺席时**保留上一个值**——
        // 不清空、也不拿 0 顶上（"待配置"与"已探测为 0"是两件事）。
        const change_24h = update?.change_24h ?? item.change_24h;
        if (!update || (item.price === update.price && item.change_24h === change_24h)) return item;
        changed = true;
        return { ...item, price: update.price, change_24h };
      });
      if (!changed) return current;
      return next;
    });
  }, []);

  const clearFeedback = useCallback(() => {
    setWatchlistFeedback(null);
  }, []);

  const beginMutation = useCallback(() => {
    mutationsInFlightRef.current += 1;
    // 同时作废任何**在写操作之前发出**的列表读取：它回来的是写之前那份数据。
    watchlistSeqRef.current += 1;
  }, []);

  const endMutation = useCallback(() => {
    mutationsInFlightRef.current = Math.max(0, mutationsInFlightRef.current - 1);
  }, []);

  async function handleAddSymbol(explicitSymbol?: string): Promise<boolean> {
    const typed = (explicitSymbol ?? searchQuery).trim().toUpperCase();
    if (!typed) {
      setWatchlistFeedback(t("请输入交易对代码，例如 BTCUSDT。"));
      return false;
    }
    const existing = (symbols ?? []).find((item) => item.symbol === typed);
    if (existing) {
      setSelectedSymbolId(existing.symbol);
      setMode("workspace");
      setSearchQuery("");
      setWatchlistFeedback(null);
      return false;
    }

    setIsAdding(true);
    beginMutation();
    const seq = watchlistSeqRef.current;
    try {
      // 点候选来的就是完整代码，直接用；手输的片段（doge）先问目录能不能补成 DOGEUSDT。
      let code = typed;
      let completedFrom: string | null = null;
      if (!explicitSymbol) {
        let candidates: MarketSymbolsResponseItem[];
        try {
          candidates = await loadMarketSymbols({ q: typed, limit: 8 });
        } catch (catalogError) {
          const localMatches = (symbols ?? []).filter(
            (item) => item.symbol.startsWith(typed) || item.symbol.includes(typed),
          );
          const singleMatch = localMatches.length === 1 ? localMatches[0] : undefined;
          if (singleMatch) {
            setSelectedSymbolId(singleMatch.symbol);
            setMode("workspace");
            setSearchQuery("");
            setWatchlistFeedback(null);
            return false;
          }
          throw catalogError;
        }
        const resolution = resolveSymbolQuery(typed, candidates);
        if (resolution.kind === "none") {
          setWatchlistFeedback(
            typed.length <= 1
              ? t("未找到交易对 {typed}。请输入完整代码或更换关键字试试。", { typed })
              : t("未找到交易对 {typed}。换更短的片段试试，或从候选中选一个。", { typed }),
          );
          return false;
        }
        code = resolution.symbol;
        completedFrom = resolution.kind === "completed" ? typed : null;
        const localResolved = (symbols ?? []).find((item) => item.symbol === code);
        if (localResolved) {
          setSelectedSymbolId(localResolved.symbol);
          setMode("workspace");
          setSearchQuery("");
          setWatchlistFeedback(null);
          return false;
        }
      }
      const nextItems = await addWatchlistSymbol(code);
      if (seq === watchlistSeqRef.current) {
        setSymbols(nextItems);
        setSelectedSymbolId(code);
        setMode("workspace");
        setSearchQuery("");
        setWatchlistFeedback(completedFrom ? { kind: "key", zh: "已按 {code} 添加。", params: { code } } : null);
      }
      return true;
    } catch (error) {
      if (seq === watchlistSeqRef.current) {
        setWatchlistFeedback(gatewayErrorFact(error, "自选列表"));
      }
      return false;
    } finally {
      endMutation();
      setIsAdding(false);
    }
  }

  async function handleRemoveSymbol(symbol: string): Promise<boolean> {
    const position = (symbols ?? []).findIndex((item) => item.symbol === symbol);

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
        setSymbols(nextItems);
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
  }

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
      setSymbols(reordered);
      setWatchlistFeedback(null);
      try {
        const nextItems = await reorderWatchlistSymbols(nextOrder);
        if (seq === watchlistSeqRef.current) setSymbols(nextItems);
      } catch (error) {
        if (seq === watchlistSeqRef.current) {
          setSymbols(current);
          setWatchlistFeedback(gatewayErrorFact(error, "自选列表"));
        }
      } finally {
        endMutation();
        reorderInFlightRef.current = false;
        setIsReordering(false);
      }
    },
    [beginMutation, endMutation],
  );

  return {
    symbols,
    watchlistFeedback,
    isAdding,
    isReordering,
    removingSymbols,
    watchlistSymbolsKey,
    watchlistSymbols,
    applyWatchlistItems,
    refreshWatchlistState,
    applyStreamQuotes,
    clearFeedback,
    handleAddSymbol,
    handleRemoveSymbol,
    handleReorderSymbols,
  };
}
