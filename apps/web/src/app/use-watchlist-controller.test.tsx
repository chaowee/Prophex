import { act, renderHook } from "@testing-library/react";
import { factText } from "@/ui/testing/error-fact-assertions";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { applyUiPreferencesSnapshot } from "@/ui/lib/ui-preferences-store";
import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";

import type { AppMode } from "./app-mode";

const mocks = vi.hoisted(() => ({
  loadWatchlist: vi.fn(),
  addWatchlistSymbol: vi.fn(),
  removeWatchlistSymbol: vi.fn(),
  reorderWatchlistSymbols: vi.fn(),
}));

const marketMocks = vi.hoisted(() => ({
  loadMarketSymbols: vi.fn(),
}));

vi.mock("@/ui/domains/workspace/watchlist-client", () => ({
  loadWatchlist: mocks.loadWatchlist,
  addWatchlistSymbol: mocks.addWatchlistSymbol,
  removeWatchlistSymbol: mocks.removeWatchlistSymbol,
  reorderWatchlistSymbols: mocks.reorderWatchlistSymbols,
}));

vi.mock("@/ui/domains/workspace/market-client", () => ({
  loadMarketSymbols: marketMocks.loadMarketSymbols,
}));

import { useWatchlistController } from "./use-watchlist-controller";

function symbolItem(symbol: string): MarketSymbolsResponseItem {
  return {
    symbol,
    price: "--",
    change_24h: "--",
    analysis_status: "idle",
    direction: null,
    last_conclusion_at: null,
    data_source: "unavailable",
    market_available: false,
    status_message: null,
    status_code: null,
  };
}

const symbolsOf = (items: MarketSymbolsResponseItem[]) => items.map((item) => item.symbol);

// 自选列表的持久化在网关，前端只采用网关返回的列表。这个 harness 提供 hook 需要的
// 受控输入（searchQuery/mode/selectedSymbolId）。
function useHarness({ query = "", selected = "BTCUSDT" }: { query?: string; selected?: string } = {}) {
  const [selectedSymbolId, setSelectedSymbolId] = useState(selected);
  const [searchQuery, setSearchQuery] = useState(query);
  const [mode, setMode] = useState<AppMode>("workspace");
  const controller = useWatchlistController({ setSelectedSymbolId, searchQuery, setSearchQuery, setMode });
  return { controller, selectedSymbolId, searchQuery, mode };
}

describe("useWatchlistController", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.loadWatchlist.mockResolvedValue([]);
    // 目录候选：新增前先问它能不能把片段补成完整代码。
    marketMocks.loadMarketSymbols.mockResolvedValue(
      ["BTCUSDT", "ETHUSDT", "SOLUSDT", "ADAUSDT", "DOGEUSDT"].map(symbolItem),
    );
  });

  it("completes a typed fragment and says which code it added", async () => {
    const gatewayList = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "DOGEUSDT"].map(symbolItem);
    mocks.addWatchlistSymbol.mockResolvedValue(gatewayList);

    const { result } = renderHook(() => useHarness({ query: "doge" }));
    await act(async () => {
      await result.current.controller.handleAddSymbol();
    });

    // 实机输入的是 doge，加进去的必须是 DOGEUSDT；并且要如实说明"按哪个代码加的"。
    expect(marketMocks.loadMarketSymbols).toHaveBeenCalledWith(expect.objectContaining({ q: "DOGE" }));
    expect(mocks.addWatchlistSymbol).toHaveBeenCalledWith("DOGEUSDT");
    expect(factText(result.current.controller.watchlistFeedback)).toBe("已按 DOGEUSDT 添加。");
    expect(result.current.selectedSymbolId).toBe("DOGEUSDT");
  });

  it("says it found nothing instead of posting a code it cannot verify", async () => {
    marketMocks.loadMarketSymbols.mockResolvedValue(["BTCUSDT", "ETHUSDT"].map(symbolItem));

    const { result } = renderHook(() => useHarness({ query: "shib" }));
    await act(async () => {
      await result.current.controller.handleAddSymbol();
    });

    expect(mocks.addWatchlistSymbol).not.toHaveBeenCalled();
    expect(factText(result.current.controller.watchlistFeedback)).toContain("未找到交易对 SHIB");
  });

  it("adds a clicked candidate directly without a second catalogue lookup", async () => {
    const gatewayList = ["BTCUSDT", "DOGEUSDT"].map(symbolItem);
    mocks.addWatchlistSymbol.mockResolvedValue(gatewayList);

    const { result } = renderHook(() => useHarness({ query: "doge" }));
    await act(async () => {
      await result.current.controller.handleAddSymbol("DOGEUSDT");
    });

    expect(marketMocks.loadMarketSymbols).not.toHaveBeenCalled();
    expect(mocks.addWatchlistSymbol).toHaveBeenCalledWith("DOGEUSDT");
    expect(result.current.controller.watchlistFeedback).toBeNull();
  });

  it("adopts the list the gateway returns after adding a symbol", async () => {
    const gatewayList = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "ADAUSDT"].map(symbolItem);
    mocks.addWatchlistSymbol.mockResolvedValue(gatewayList);

    const { result } = renderHook(() => useHarness({ query: "adausdt" }));
    await act(async () => {
      await result.current.controller.handleAddSymbol();
    });

    expect(mocks.addWatchlistSymbol).toHaveBeenCalledWith("ADAUSDT");
    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["BTCUSDT", "ETHUSDT", "SOLUSDT", "ADAUSDT"]);
    expect(result.current.selectedSymbolId).toBe("ADAUSDT");
  });

  it("adopts the list the gateway returns after removing a symbol and selects a neighbour", async () => {
    const { result } = renderHook(() => useHarness({ selected: "ETHUSDT" }));
    await act(async () => {
      mocks.loadWatchlist.mockResolvedValueOnce(["BTCUSDT", "ETHUSDT", "SOLUSDT"].map(symbolItem));
      await result.current.controller.refreshWatchlistState("ETHUSDT");
    });
    mocks.removeWatchlistSymbol.mockResolvedValue(["BTCUSDT", "SOLUSDT"].map(symbolItem));

    await act(async () => {
      await result.current.controller.handleRemoveSymbol("ETHUSDT");
    });

    expect(mocks.removeWatchlistSymbol).toHaveBeenCalledWith("ETHUSDT");
    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["BTCUSDT", "SOLUSDT"]);
    // 邻位取网关返回的那一份里被删位置的下一只，不是本地视图里的、也不是硬编码的。
    expect(result.current.selectedSymbolId).toBe("SOLUSDT");
  });

  it("drops the selection to nothing when the last symbol is removed", async () => {
    const { result } = renderHook(() => useHarness({ selected: "BTCUSDT" }));
    await act(async () => {
      mocks.loadWatchlist.mockResolvedValueOnce([symbolItem("BTCUSDT")]);
      await result.current.controller.refreshWatchlistState("BTCUSDT");
    });
    mocks.removeWatchlistSymbol.mockResolvedValue([]);

    await act(async () => {
      await result.current.controller.handleRemoveSymbol("BTCUSDT");
    });

    // 网关这回真的给了空列表：界面就显示空，不许留下一只已经不存在的标的。
    expect(result.current.controller.symbols).toEqual([]);
    expect(result.current.selectedSymbolId).toBe("");
  });

  it("restores the last workspace symbol on the first watchlist landing", () => {
    applyUiPreferencesSnapshot({
      workspace_view: { version: 1, symbol: "ETHUSDT", chartTimeframe: "4h" },
    });

    const { result } = renderHook(() => useHarness({ selected: "" }));
    act(() => {
      result.current.controller.applyWatchlistItems(["BTCUSDT", "ETHUSDT", "SOLUSDT"].map(symbolItem));
    });

    expect(result.current.selectedSymbolId).toBe("ETHUSDT");
  });

  it("falls back to the first symbol when the saved one is no longer in the watchlist", () => {
    applyUiPreferencesSnapshot({
      workspace_view: { version: 1, symbol: "DOGEUSDT", chartTimeframe: "4h" },
    });

    const { result } = renderHook(() => useHarness({ selected: "" }));
    act(() => {
      result.current.controller.applyWatchlistItems(["BTCUSDT", "ETHUSDT"].map(symbolItem));
    });

    expect(result.current.selectedSymbolId).toBe("BTCUSDT");
  });

  it("has nothing to show before the gateway answers, and takes an empty answer as empty", async () => {
    const { result } = renderHook(() => useHarness());
    // 首帧不替用户虚构三只标的：读到之前是 `null`，界面只能说"正在读"（主区那句）。
    // （此前这里是硬编码的 BTCUSDT/ETHUSDT/SOLUSDT，与网关 `watchlist_service._ensure_defaults`
    // 各写一份同一件事，两份会漂。）
    expect(result.current.controller.symbols).toBeNull();
    expect(result.current.controller.watchlistSymbolsKey).toBe("");

    await act(async () => {
      result.current.controller.applyWatchlistItems([]);
    });

    // 网关说"空"就是空——前端不补一份种子列表，否则界面显示的是后端没有的标的。
    expect(result.current.controller.symbols).toEqual([]);
    expect(result.current.selectedSymbolId).toBe("");
  });

  it("does not let a stale gateway answer overwrite the newer one", async () => {
    const { result } = renderHook(() => useHarness());
    let resolveFirst: (items: MarketSymbolsResponseItem[]) => void = () => undefined;
    mocks.loadWatchlist.mockReturnValueOnce(
      new Promise<MarketSymbolsResponseItem[]>((resolve) => {
        resolveFirst = resolve;
      }),
    );
    await act(async () => {
      const first = result.current.controller.refreshWatchlistState();
      mocks.loadWatchlist.mockResolvedValueOnce([symbolItem("DOGEUSDT")]);
      await result.current.controller.refreshWatchlistState();
      resolveFirst([symbolItem("BTCUSDT")]);
      await first;
    });

    // 后到的其实是**上一轮**的请求，它不得覆盖新一轮的结果。
    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["DOGEUSDT"]);
  });

  it("takes the price from either stream and keeps the last 24h change", async () => {
    const { result } = renderHook(() => useHarness());
    await act(async () => {
      mocks.loadWatchlist.mockResolvedValueOnce([{ ...symbolItem("BTCUSDT"), price: "100", change_24h: "1.50%" }]);
      await result.current.controller.refreshWatchlistState("BTCUSDT");
    });

    const symbolsBeforeTick = result.current.controller.symbols;
    await act(async () => {
      // K 线帧那条来路：带价、**不带** 24h 统计——缺席时保留上一个值，不许清空或填 0。
      result.current.controller.applyStreamQuotes([
        { symbol: "BTCUSDT", price: "101.5", event_at: "2026-09-25T00:00:03Z" },
      ]);
    });
    expect(result.current.controller.symbols).toBe(symbolsBeforeTick);
    expect(result.current.controller.quoteStore.getQuote("BTCUSDT")).toEqual({
      price: "101.5",
      change_24h: "1.50%",
    });

    await act(async () => {
      result.current.controller.applyStreamQuotes([
        { symbol: "BTCUSDT", price: "101.4", change_24h: "1.62%", event_at: "2026-09-25T00:00:04Z" },
      ]);
    });
    expect(result.current.controller.symbols).toBe(symbolsBeforeTick);
    expect(result.current.controller.quoteStore.getQuote("BTCUSDT")).toEqual({
      price: "101.4",
      change_24h: "1.62%",
    });
  });

  it("adopts the order the gateway returns and keeps the selection", async () => {
    const { result } = renderHook(() => useHarness({ selected: "ETHUSDT" }));
    await act(async () => {
      mocks.loadWatchlist.mockResolvedValueOnce(["BTCUSDT", "ETHUSDT", "SOLUSDT"].map(symbolItem));
      await result.current.controller.refreshWatchlistState("ETHUSDT");
    });
    mocks.reorderWatchlistSymbols.mockResolvedValue(["SOLUSDT", "ETHUSDT", "BTCUSDT"].map(symbolItem));

    await act(async () => {
      await result.current.controller.handleReorderSymbols(["SOLUSDT", "ETHUSDT", "BTCUSDT"]);
    });

    expect(mocks.reorderWatchlistSymbols).toHaveBeenCalledWith(["SOLUSDT", "ETHUSDT", "BTCUSDT"]);
    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["SOLUSDT", "ETHUSDT", "BTCUSDT"]);
    // 排序不是换标的：当前选中的 ETHUSDT 仍在列表里，就该继续是它。
    expect(result.current.selectedSymbolId).toBe("ETHUSDT");
    expect(result.current.controller.isReordering).toBe(false);
  });

  it("restores the previous order and says why when the gateway rejects it", async () => {
    const { result } = renderHook(() => useHarness({ selected: "BTCUSDT" }));
    await act(async () => {
      mocks.loadWatchlist.mockResolvedValueOnce(["BTCUSDT", "ETHUSDT", "SOLUSDT"].map(symbolItem));
      await result.current.controller.refreshWatchlistState("BTCUSDT");
    });
    mocks.reorderWatchlistSymbols.mockRejectedValue(new Error("gateway down"));

    await act(async () => {
      await result.current.controller.handleReorderSymbols(["SOLUSDT", "ETHUSDT", "BTCUSDT"]);
    });

    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["BTCUSDT", "ETHUSDT", "SOLUSDT"]);
    expect(factText(result.current.controller.watchlistFeedback)).toBe("自选列表当前不可用。");
  });

  it("does not post an order that is already the current one", async () => {
    const { result } = renderHook(() => useHarness());
    await act(async () => {
      mocks.loadWatchlist.mockResolvedValueOnce(["BTCUSDT", "ETHUSDT"].map(symbolItem));
      await result.current.controller.refreshWatchlistState("BTCUSDT");
    });

    await act(async () => {
      await result.current.controller.handleReorderSymbols(["BTCUSDT", "ETHUSDT"]);
    });

    expect(mocks.reorderWatchlistSymbols).not.toHaveBeenCalled();
  });

  it("refuses an order that repeats a symbol instead of posting a duplicated list", async () => {
    const { result } = renderHook(() => useHarness());
    await act(async () => {
      mocks.loadWatchlist.mockResolvedValueOnce(["BTCUSDT", "ETHUSDT", "SOLUSDT"].map(symbolItem));
      await result.current.controller.refreshWatchlistState("BTCUSDT");
    });

    await act(async () => {
      await result.current.controller.handleReorderSymbols(["BTCUSDT", "BTCUSDT", "ETHUSDT"]);
    });

    expect(mocks.reorderWatchlistSymbols).not.toHaveBeenCalled();
    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["BTCUSDT", "ETHUSDT", "SOLUSDT"]);
  });

  it("ignores a second order while the first is still being saved", async () => {
    const { result } = renderHook(() => useHarness());
    await act(async () => {
      mocks.loadWatchlist.mockResolvedValueOnce(["BTCUSDT", "ETHUSDT", "SOLUSDT"].map(symbolItem));
      await result.current.controller.refreshWatchlistState("BTCUSDT");
    });
    let finish: (items: MarketSymbolsResponseItem[]) => void = () => undefined;
    mocks.reorderWatchlistSymbols.mockReturnValue(
      new Promise<MarketSymbolsResponseItem[]>((resolve) => {
        finish = resolve;
      }),
    );

    let first: Promise<void> = Promise.resolve();
    await act(async () => {
      first = result.current.controller.handleReorderSymbols(["SOLUSDT", "BTCUSDT", "ETHUSDT"]);
    });
    await act(async () => {
      await result.current.controller.handleReorderSymbols(["ETHUSDT", "BTCUSDT", "SOLUSDT"]);
    });

    // 两次整表替换并发时，最后一次提交的可能是旧意图；第二次在这里就该被挡住。
    expect(mocks.reorderWatchlistSymbols).toHaveBeenCalledTimes(1);

    await act(async () => {
      finish(["SOLUSDT", "BTCUSDT", "ETHUSDT"].map(symbolItem));
      await first;
    });
  });

  it("does not let a gateway sync overwrite an order that is still being saved", async () => {
    const { result } = renderHook(() => useHarness());
    await act(async () => {
      mocks.loadWatchlist.mockResolvedValueOnce(["BTCUSDT", "ETHUSDT", "SOLUSDT"].map(symbolItem));
      await result.current.controller.refreshWatchlistState("BTCUSDT");
    });
    let finish: (items: MarketSymbolsResponseItem[]) => void = () => undefined;
    mocks.reorderWatchlistSymbols.mockReturnValue(
      new Promise<MarketSymbolsResponseItem[]>((resolve) => {
        finish = resolve;
      }),
    );

    let reorder: Promise<void> = Promise.resolve();
    await act(async () => {
      reorder = result.current.controller.handleReorderSymbols(["SOLUSDT", "BTCUSDT", "ETHUSDT"]);
    });
    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["SOLUSDT", "BTCUSDT", "ETHUSDT"]);

    act(() => {
      // 心跳在写操作之前发出、在写操作之后到达：这份旧顺序不得把界面拉回去。
      result.current.controller.applyWatchlistItems(["ETHUSDT", "BTCUSDT", "SOLUSDT"].map(symbolItem));
    });
    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["SOLUSDT", "BTCUSDT", "ETHUSDT"]);

    await act(async () => {
      finish(["SOLUSDT", "BTCUSDT", "ETHUSDT"].map(symbolItem));
      await reorder;
    });
  });

  it("does not let a list read that started before an add overwrite the added symbol", async () => {
    const { result } = renderHook(() => useHarness());
    let resolveStale: (items: MarketSymbolsResponseItem[]) => void = () => undefined;
    mocks.loadWatchlist.mockReturnValueOnce(
      new Promise<MarketSymbolsResponseItem[]>((resolve) => {
        resolveStale = resolve;
      }),
    );

    let refresh: Promise<void> = Promise.resolve();
    await act(async () => {
      refresh = result.current.controller.refreshWatchlistState();
      await Promise.resolve();
    });
    mocks.addWatchlistSymbol.mockResolvedValue(["BTCUSDT", "DOGEUSDT"].map(symbolItem));
    await act(async () => {
      await result.current.controller.handleAddSymbol("DOGEUSDT");
    });

    // 这次读取在加自选之前发出；回来的是加之前的列表，不得把 DOGEUSDT 抹掉。
    await act(async () => {
      resolveStale(["BTCUSDT"].map(symbolItem));
      await refresh;
    });

    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["BTCUSDT", "DOGEUSDT"]);
  });

  it("uses dedicated guidance when a single-character query has no catalog match", async () => {
    marketMocks.loadMarketSymbols.mockResolvedValue([]);

    const { result } = renderHook(() => useHarness({ query: "z" }));
    await act(async () => {
      await result.current.controller.handleAddSymbol();
    });

    expect(mocks.addWatchlistSymbol).not.toHaveBeenCalled();
    expect(factText(result.current.controller.watchlistFeedback)).toBe(
      "未找到交易对 Z。请输入完整代码或更换关键字试试。",
    );
  });

  it("ignores an out-of-order add response after a newer remove has already settled", async () => {
    const { result } = renderHook(() => useHarness({ selected: "BTCUSDT" }));
    await act(async () => {
      mocks.loadWatchlist.mockResolvedValueOnce(["BTCUSDT", "DOGEUSDT"].map(symbolItem));
      await result.current.controller.refreshWatchlistState("BTCUSDT");
    });

    let resolveSlowAdd: (items: MarketSymbolsResponseItem[]) => void = () => undefined;
    mocks.addWatchlistSymbol.mockReturnValueOnce(
      new Promise<MarketSymbolsResponseItem[]>((resolve) => {
        resolveSlowAdd = resolve;
      }),
    );
    mocks.removeWatchlistSymbol.mockResolvedValueOnce(["BTCUSDT", "SOLUSDT"].map(symbolItem));

    let pendingAdd: Promise<boolean> = Promise.resolve(false);
    await act(async () => {
      pendingAdd = result.current.controller.handleAddSymbol("SOLUSDT");
      await Promise.resolve();
    });
    await act(async () => {
      await result.current.controller.handleRemoveSymbol("DOGEUSDT");
    });
    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["BTCUSDT", "SOLUSDT"]);

    await act(async () => {
      resolveSlowAdd(["BTCUSDT", "DOGEUSDT", "SOLUSDT"].map(symbolItem));
      await pendingAdd;
    });
    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["BTCUSDT", "SOLUSDT"]);
  });

  it("preserves fresher live quotes during optimistic reorder, server confirm, and failure rollback", async () => {
    const { result } = renderHook(() => useHarness({ selected: "BTCUSDT" }));
    await act(async () => {
      mocks.loadWatchlist.mockResolvedValueOnce([
        { ...symbolItem("BTCUSDT"), price: "100", change_24h: "1.00%" },
        { ...symbolItem("ETHUSDT"), price: "200", change_24h: "2.00%" },
      ]);
      await result.current.controller.refreshWatchlistState("BTCUSDT");
    });

    await act(async () => {
      result.current.controller.applyStreamQuotes([
        { symbol: "BTCUSDT", price: "108.5", change_24h: "4.20%", event_at: "2026-09-25T00:00:05Z" },
      ]);
    });
    expect(result.current.controller.quoteStore.getQuote("BTCUSDT")).toEqual({
      price: "108.5",
      change_24h: "4.20%",
    });

    // 1. 失败回滚时不得把 BTCUSDT 倒退回排序前的 REST 旧价 100
    mocks.reorderWatchlistSymbols.mockRejectedValueOnce(new Error("network"));
    await act(async () => {
      await result.current.controller.handleReorderSymbols(["ETHUSDT", "BTCUSDT"]);
    });
    expect(result.current.controller.quoteStore.getQuote("BTCUSDT")).toEqual({
      price: "108.5",
      change_24h: "4.20%",
    });

    // 2. 服务端返回带旧价快照的新顺序时仍保留实时价 108.5
    mocks.reorderWatchlistSymbols.mockResolvedValueOnce([
      { ...symbolItem("ETHUSDT"), price: "200", change_24h: "2.00%" },
      { ...symbolItem("BTCUSDT"), price: "100", change_24h: "1.00%" },
    ]);
    await act(async () => {
      await result.current.controller.handleReorderSymbols(["ETHUSDT", "BTCUSDT"]);
    });
    expect(symbolsOf(result.current.controller.symbols ?? [])).toEqual(["ETHUSDT", "BTCUSDT"]);
    expect(result.current.controller.quoteStore.getQuote("BTCUSDT")).toEqual({
      price: "108.5",
      change_24h: "4.20%",
    });
  });
});
