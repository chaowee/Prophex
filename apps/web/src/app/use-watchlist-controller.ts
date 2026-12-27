import type { Dispatch, SetStateAction } from "react";

import type { AppMode } from "./app-mode";
import { useWatchlistMutations } from "./use-watchlist-mutations";
import { useWatchlistQuotes } from "./use-watchlist-quotes";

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
  const quotes = useWatchlistQuotes();
  const mutations = useWatchlistMutations({
    searchQuery,
    setSelectedSymbolId,
    setSearchQuery,
    setMode,
    quotes,
  });

  return {
    symbols: quotes.symbols,
    quoteStore: quotes.quoteStore,
    watchlistFeedback: mutations.watchlistFeedback,
    isAdding: mutations.isAdding,
    isReordering: mutations.isReordering,
    removingSymbols: mutations.removingSymbols,
    watchlistSymbolsKey: quotes.watchlistSymbolsKey,
    watchlistSymbols: quotes.watchlistSymbols,
    applyWatchlistItems: mutations.applyWatchlistItems,
    refreshWatchlistState: mutations.refreshWatchlistState,
    applyStreamQuotes: quotes.applyStreamQuotes,
    handleStreamStatusChange: quotes.handleStreamStatusChange,
    clearFeedback: mutations.clearFeedback,
    handleAddSymbol: mutations.handleAddSymbol,
    handleRemoveSymbol: mutations.handleRemoveSymbol,
    handleReorderSymbols: mutations.handleReorderSymbols,
  };
}
