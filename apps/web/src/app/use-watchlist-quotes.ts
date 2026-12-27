import {
  useCallback,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type MutableRefObject,
  type SetStateAction,
} from "react";

import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";
import type { StreamStatus } from "@/ui/streams/market-stream-context";
import type { MarketQuoteUpdate } from "@/ui/streams/market-stream-transport-runtime";
import { createLiveQuoteStore } from "./live-quote-store";

export interface WatchlistQuotesState {
  symbols: MarketSymbolsResponseItem[] | null;
  setSymbols: Dispatch<SetStateAction<MarketSymbolsResponseItem[] | null>>;
  symbolsRef: MutableRefObject<MarketSymbolsResponseItem[] | null>;
  quoteStore: ReturnType<typeof createLiveQuoteStore>;
  commitSymbols: (nextItems: MarketSymbolsResponseItem[], options?: { preserveLive?: boolean }) => void;
  handleStreamStatusChange: (status: StreamStatus) => void;
  watchlistSymbolsKey: string;
  watchlistSymbols: string[];
  applyStreamQuotes: (events: MarketQuoteUpdate[]) => void;
}

export function useWatchlistQuotes(): WatchlistQuotesState {
  // `null` = 这一轮还没读到自选列表。初始就放三个符号是**替用户虚构事实**：侧栏会在任何响应
  // 到达之前显示 BTCUSDT/ETHUSDT/SOLUSDT，用户读到的是"我的自选是这三个"。
  const [symbols, setSymbols] = useState<MarketSymbolsResponseItem[] | null>(null);
  const quoteStore = useMemo(() => createLiveQuoteStore(), []);
  const symbolsRef = useRef(symbols);
  symbolsRef.current = symbols;

  const commitSymbols = useCallback(
    (nextItems: MarketSymbolsResponseItem[], options?: { preserveLive?: boolean }) => {
      quoteStore.seed(nextItems, options);
      symbolsRef.current = nextItems;
      setSymbols(nextItems);
    },
    [quoteStore],
  );

  const handleStreamStatusChange = useCallback(
    (status: StreamStatus) => {
      quoteStore.setStreamConnected(status === "connected");
    },
    [quoteStore],
  );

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

  const applyStreamQuotes = useCallback(
    (events: MarketQuoteUpdate[]) => {
      if (symbolsRef.current === null) return;
      quoteStore.applyQuotes(events);
    },
    [quoteStore],
  );

  return {
    symbols,
    setSymbols,
    symbolsRef,
    quoteStore,
    commitSymbols,
    handleStreamStatusChange,
    watchlistSymbolsKey,
    watchlistSymbols,
    applyStreamQuotes,
  };
}
