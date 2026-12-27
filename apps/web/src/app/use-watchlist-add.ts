import { useCallback, type Dispatch, type MutableRefObject, type RefObject, type SetStateAction } from "react";

import { useT } from "@/ui/lib/i18n/ui-language";
import { gatewayErrorFact, type MessageFact } from "@/ui/lib/gateway-client";
import { loadMarketSymbols, type MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";
import { addWatchlistSymbol } from "@/ui/domains/workspace/watchlist-client";
import type { AppMode } from "./app-mode";
import { resolveSymbolQuery } from "./symbol-search";

export function useWatchlistAdd({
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
}: {
  searchQueryRef: RefObject<string>;
  symbolsRef: MutableRefObject<MarketSymbolsResponseItem[] | null>;
  watchlistSeqRef: MutableRefObject<number>;
  commitSymbols: (nextItems: MarketSymbolsResponseItem[], options?: { preserveLive?: boolean }) => void;
  setSelectedSymbolId: Dispatch<SetStateAction<string>>;
  setMode: (mode: AppMode) => void;
  setSearchQuery: Dispatch<SetStateAction<string>>;
  setWatchlistFeedback: Dispatch<SetStateAction<MessageFact | null>>;
  setIsAdding: Dispatch<SetStateAction<boolean>>;
  beginMutation: () => void;
  endMutation: () => void;
}) {
  const t = useT();

  return useCallback(
    async (explicitSymbol?: string): Promise<boolean> => {
      const typed = (explicitSymbol ?? searchQueryRef.current).trim().toUpperCase();
      if (!typed) {
        setWatchlistFeedback(t("请输入交易对代码，例如 BTCUSDT。"));
        return false;
      }
      const currentSymbols = symbolsRef.current ?? [];
      const existing = currentSymbols.find((item) => item.symbol === typed);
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
            const localMatches = (symbolsRef.current ?? []).filter(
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
          const localResolved = (symbolsRef.current ?? []).find((item) => item.symbol === code);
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
          commitSymbols(nextItems, { preserveLive: true });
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
    },
    [
      beginMutation,
      commitSymbols,
      endMutation,
      searchQueryRef,
      setMode,
      setSearchQuery,
      setSelectedSymbolId,
      setIsAdding,
      setWatchlistFeedback,
      symbolsRef,
      t,
      watchlistSeqRef,
    ],
  );
}
