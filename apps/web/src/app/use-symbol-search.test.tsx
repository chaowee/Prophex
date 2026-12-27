import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ loadMarketSymbols: vi.fn() }));

vi.mock("@/ui/domains/workspace/market-client", () => ({ loadMarketSymbols: mocks.loadMarketSymbols }));

import { useSymbolSearch } from "./use-symbol-search";

afterEach(() => {
  vi.useRealTimers();
});

beforeEach(() => {
  vi.useFakeTimers();
  mocks.loadMarketSymbols.mockReset();
});

/** 把防抖与那次请求都推完（`runOnlyPendingTimers` 不会等 promise，所以再 flush 一轮微任务）。 */
async function settle() {
  await act(async () => {
    vi.runAllTimers();
    await Promise.resolve();
    await Promise.resolve();
  });
}

describe("useSymbolSearch", () => {
  it("空白输入不起问，单字符立即触发候选检索", async () => {
    const blank = renderHook(() => useSymbolSearch("   "));
    await settle();
    expect(mocks.loadMarketSymbols).not.toHaveBeenCalled();
    expect(blank.result.current.candidatesUnavailable).toBe(false);

    mocks.loadMarketSymbols.mockResolvedValue([{ symbol: "SUSDT" }]);
    const single = renderHook(() => useSymbolSearch("s"));
    await settle();
    expect(mocks.loadMarketSymbols).toHaveBeenCalledWith(expect.objectContaining({ q: "s", limit: 8 }));
    expect(single.result.current.candidates).toEqual([{ symbol: "SUSDT" }]);
  });

  it("修改查询词时在防抖期间立即清空上一轮候选并进入检索态", async () => {
    mocks.loadMarketSymbols.mockResolvedValueOnce([{ symbol: "DOGEUSDT" }]);
    const { result, rerender } = renderHook(({ query }: { query: string }) => useSymbolSearch(query), {
      initialProps: { query: "dog" },
    });
    await settle();
    expect(result.current.candidates).toEqual([{ symbol: "DOGEUSDT" }]);

    mocks.loadMarketSymbols.mockResolvedValueOnce([{ symbol: "PEPEUSDT" }]);
    rerender({ query: "pepe" });
    expect(result.current.candidates).toEqual([]);
    expect(result.current.isSearching).toBe(true);

    await settle();
    expect(result.current.candidates).toEqual([{ symbol: "PEPEUSDT" }]);
    expect(result.current.isSearching).toBe(false);
  });

  it("读到空列表是一次结论：候选空着，但『没读到』那一格不许亮", async () => {
    mocks.loadMarketSymbols.mockResolvedValue([]);
    const { result } = renderHook(() => useSymbolSearch("shib"));
    await settle();
    expect(result.current.candidates).toEqual([]);
    expect(result.current.candidatesUnavailable).toBe(false);
  });

  it("读失败时清掉上一个片段的答案，并把『这次没读到』立起来", async () => {
    mocks.loadMarketSymbols.mockResolvedValue([{ symbol: "DOGEUSDT" }]);
    const { result, rerender } = renderHook(({ query }: { query: string }) => useSymbolSearch(query), {
      initialProps: { query: "dog" },
    });
    await settle();
    expect(result.current.candidates).toHaveLength(1);

    mocks.loadMarketSymbols.mockRejectedValueOnce(new Error("offline"));
    rerender({ query: "pepe" });
    await settle();

    // 上一个片段的答案不许冒充这个片段的结果……
    expect(result.current.candidates).toEqual([]);
    // ……但也不能沉默到被读成"目录里没有这个代码"。
    expect(result.current.candidatesUnavailable).toBe(true);
  });

  it("一次读失败不会把那一格钉住：下一次读到答案就退掉", async () => {
    mocks.loadMarketSymbols.mockRejectedValueOnce(new Error("offline"));
    const failed = renderHook(() => useSymbolSearch("dog"));
    await settle();
    expect(failed.result.current.candidatesUnavailable).toBe(true);

    mocks.loadMarketSymbols.mockResolvedValue([{ symbol: "DOGEUSDT" }]);
    const next = renderHook(() => useSymbolSearch("doge"));
    await settle();
    expect(next.result.current.candidatesUnavailable).toBe(false);
    expect(next.result.current.candidates).toHaveLength(1);
  });
});
