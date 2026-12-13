import { createContext, useCallback, useContext, useSyncExternalStore } from "react";

import type { MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";
import type { MarketQuoteUpdate } from "@/ui/streams/use-market-stream-transport";

export interface LiveQuoteSnapshot {
  price: string;
  change_24h: string;
}

type Listener = () => void;

export interface LiveQuoteSeedOptions {
  preserveLive?: boolean;
}

export interface LiveQuoteStore {
  seed(items: readonly MarketSymbolsResponseItem[], options?: LiveQuoteSeedOptions): void;
  applyQuotes(events: readonly MarketQuoteUpdate[]): void;
  setStreamConnected(connected: boolean): void;
  getQuote(symbol: string): LiveQuoteSnapshot | null;
  subscribe(symbol: string, listener: Listener): () => void;
}

/**
 * 按标的细粒度订阅的实时报价存储：行情流每 ~120ms 推送一次报价，只通知价格或涨跌幅
 * 实际变化的对应 SymbolCard，避免通过顶层 React state 重排整棵应用树。
 */
export function createLiveQuoteStore(): LiveQuoteStore {
  const quotes = new Map<string, LiveQuoteSnapshot>();
  const liveSymbols = new Set<string>();
  const listenersBySymbol = new Map<string, Set<Listener>>();
  let streamConnected = false;

  function emit(symbol: string): void {
    const listeners = listenersBySymbol.get(symbol);
    if (!listeners || listeners.size === 0) return;
    for (const listener of listeners) {
      listener();
    }
  }

  return {
    seed(items, options) {
      const preserveLive = options?.preserveLive ?? streamConnected;
      const nextSymbols = new Set<string>();
      const changedSymbols = new Set<string>();
      for (const item of items) {
        nextSymbols.add(item.symbol);
        const prev = quotes.get(item.symbol);
        if (preserveLive && prev && liveSymbols.has(item.symbol)) {
          continue;
        }
        if (!prev || prev.price !== item.price || prev.change_24h !== item.change_24h) {
          quotes.set(item.symbol, { price: item.price, change_24h: item.change_24h });
          changedSymbols.add(item.symbol);
        }
        if (!preserveLive) {
          liveSymbols.delete(item.symbol);
        }
      }
      for (const symbol of [...quotes.keys()]) {
        if (!nextSymbols.has(symbol)) {
          quotes.delete(symbol);
          liveSymbols.delete(symbol);
          changedSymbols.add(symbol);
        }
      }
      for (const symbol of changedSymbols) {
        emit(symbol);
      }
    },

    applyQuotes(events) {
      if (events.length === 0 || quotes.size === 0) return;
      const changedSymbols = new Set<string>();
      for (const event of events) {
        const prev = quotes.get(event.symbol);
        if (!prev) continue;
        liveSymbols.add(event.symbol);
        // `change_24h` 只有 `@ticker` 带得动（K 线帧里没有 24h 统计），缺席时保留上一个值。
        const nextChange = event.change_24h ?? prev.change_24h;
        if (prev.price === event.price && prev.change_24h === nextChange) continue;
        quotes.set(event.symbol, { price: event.price, change_24h: nextChange });
        changedSymbols.add(event.symbol);
      }
      for (const symbol of changedSymbols) {
        emit(symbol);
      }
    },

    setStreamConnected(connected) {
      streamConnected = connected;
      if (!connected) {
        liveSymbols.clear();
      }
    },

    getQuote(symbol) {
      return quotes.get(symbol) ?? null;
    },

    subscribe(symbol, listener) {
      let listeners = listenersBySymbol.get(symbol);
      if (!listeners) {
        listeners = new Set();
        listenersBySymbol.set(symbol, listeners);
      }
      listeners.add(listener);
      return () => {
        const current = listenersBySymbol.get(symbol);
        if (!current) return;
        current.delete(listener);
        if (current.size === 0) {
          listenersBySymbol.delete(symbol);
        }
      };
    },
  };
}

export const LiveQuoteStoreContext = createContext<LiveQuoteStore | null>(null);

const NOOP_UNSUBSCRIBE = () => undefined;

export function useSymbolLiveQuote(symbol: string): LiveQuoteSnapshot | null {
  const store = useContext(LiveQuoteStoreContext);
  const subscribe = useCallback(
    (onStoreChange: Listener) => {
      if (!store) return NOOP_UNSUBSCRIBE;
      return store.subscribe(symbol, onStoreChange);
    },
    [store, symbol],
  );
  const getSnapshot = useCallback(() => {
    if (!store) return null;
    return store.getQuote(symbol);
  }, [store, symbol]);
  return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
}
