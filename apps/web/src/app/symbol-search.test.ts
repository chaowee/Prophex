import { describe, expect, it } from "vitest";

import { resolveSymbolQuery } from "./symbol-search";

const catalogue = [{ symbol: "BTCUSDT" }, { symbol: "DOGEUSDT" }, { symbol: "1000PEPEUSDT" }];

describe("resolveSymbolQuery", () => {
  it("accepts a full code regardless of case", () => {
    expect(resolveSymbolQuery("dogeusdt", catalogue)).toEqual({ kind: "exact", symbol: "DOGEUSDT" });
    expect(resolveSymbolQuery("  DOGEUSDT  ", catalogue)).toEqual({ kind: "exact", symbol: "DOGEUSDT" });
  });

  it("completes a fragment with the quote suffix and reports what was typed", () => {
    // 实机：输入 doge 得到「未找到交易对 DOGE」——补全成 DOGEUSDT，并把"改过输入"这件事说清楚。
    expect(resolveSymbolQuery("doge", catalogue)).toEqual({
      kind: "completed",
      symbol: "DOGEUSDT",
      typed: "DOGE",
    });
  });

  it("does not invent a code that is not in the catalogue", () => {
    expect(resolveSymbolQuery("shib", catalogue)).toEqual({ kind: "none" });
    // 1000PEPE 这类命名补不出来：只能靠候选列表，不能猜。
    expect(resolveSymbolQuery("pepe", catalogue)).toEqual({ kind: "none" });
  });

  it("treats an empty query as nothing to resolve", () => {
    expect(resolveSymbolQuery("   ", catalogue)).toEqual({ kind: "none" });
  });
});
