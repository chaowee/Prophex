import { useEffect, useMemo, type ReactNode } from "react";

import type { PriceAlertItem } from "@/generated/gateway-response-contracts";
import { MarketStreamContext, type StreamStatus } from "./market-stream-context";
import { useMarketStreamTransport, type MarketQuoteUpdate } from "./use-market-stream-transport";

interface MarketStreamProviderProps {
  children: ReactNode;
  onQuotes: (events: MarketQuoteUpdate[]) => void;
  watchlistSymbols: string[];
  onAlertTriggered?: (alert: PriceAlertItem) => void;
  onStatusChange?: (status: StreamStatus) => void;
}

/** Owns the one browser-to-Gateway stream for sidebar and active chart data. */
export function MarketStreamProvider({
  children,
  onQuotes,
  watchlistSymbols,
  onAlertTriggered,
  onStatusChange,
}: MarketStreamProviderProps) {
  const { status, subscribeChart, resubscribe } = useMarketStreamTransport(
    onQuotes,
    watchlistSymbols,
    onAlertTriggered,
  );
  useEffect(() => {
    onStatusChange?.(status);
  }, [onStatusChange, status]);
  const value = useMemo(() => ({ status, subscribeChart, resubscribe }), [status, subscribeChart, resubscribe]);
  return <MarketStreamContext.Provider value={value}>{children}</MarketStreamContext.Provider>;
}
