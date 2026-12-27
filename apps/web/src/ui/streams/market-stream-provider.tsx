import { useEffect, useMemo, type ReactNode } from "react";

import { MarketStreamContext, type StreamStatus } from "./market-stream-context";
import type { MarketQuoteUpdate } from "./market-stream-transport-runtime";
import { useMarketStreamTransport } from "./use-market-stream-transport";

interface MarketStreamProviderProps {
  children: ReactNode;
  onQuotes: (events: MarketQuoteUpdate[]) => void;
  watchlistSymbols: string[];
  onStatusChange?: (status: StreamStatus) => void;
}

/** Owns the one browser-to-Gateway stream for sidebar and active chart data. */
export function MarketStreamProvider({
  children,
  onQuotes,
  watchlistSymbols,
  onStatusChange,
}: MarketStreamProviderProps) {
  const { status, subscribeChart, resubscribe } = useMarketStreamTransport(onQuotes, watchlistSymbols);
  useEffect(() => {
    onStatusChange?.(status);
  }, [onStatusChange, status]);
  const value = useMemo(() => ({ status, subscribeChart, resubscribe }), [status, subscribeChart, resubscribe]);
  return <MarketStreamContext.Provider value={value}>{children}</MarketStreamContext.Provider>;
}
