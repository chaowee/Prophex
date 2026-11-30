import { describe, expect, it } from "vitest";

import { moveSymbol } from "./use-watchlist-reorder";

const SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "ADAUSDT"];

describe("moveSymbol", () => {
  it("moves a symbol downwards to after the target", () => {
    expect(moveSymbol(SYMBOLS, "BTCUSDT", "SOLUSDT", "after")).toEqual(["ETHUSDT", "SOLUSDT", "BTCUSDT", "ADAUSDT"]);
  });

  it("moves a symbol upwards to before the target", () => {
    expect(moveSymbol(SYMBOLS, "ADAUSDT", "ETHUSDT", "before")).toEqual(["BTCUSDT", "ADAUSDT", "ETHUSDT", "SOLUSDT"]);
  });

  it("accounts for the removed slot when the target sits later in the list", () => {
    // 目标在被拖者之后：先移除会让目标下标前移一位，落点必须按移除后的数组算。
    expect(moveSymbol(SYMBOLS, "ETHUSDT", "ADAUSDT", "before")).toEqual(["BTCUSDT", "SOLUSDT", "ETHUSDT", "ADAUSDT"]);
    expect(moveSymbol(SYMBOLS, "ETHUSDT", "ADAUSDT", "after")).toEqual(["BTCUSDT", "SOLUSDT", "ADAUSDT", "ETHUSDT"]);
  });

  it("returns null when the drop would not change the order", () => {
    expect(moveSymbol(SYMBOLS, "BTCUSDT", "BTCUSDT", "before")).toBeNull();
    expect(moveSymbol(SYMBOLS, "BTCUSDT", "ETHUSDT", "before")).toBeNull();
    expect(moveSymbol(SYMBOLS, "ETHUSDT", "BTCUSDT", "after")).toBeNull();
  });

  it("returns null for a symbol that is not in the list", () => {
    expect(moveSymbol(SYMBOLS, "DOGEUSDT", "BTCUSDT", "after")).toBeNull();
    expect(moveSymbol(SYMBOLS, "BTCUSDT", "DOGEUSDT", "after")).toBeNull();
  });

  it("leaves the input array untouched", () => {
    const input = [...SYMBOLS];
    moveSymbol(input, "ADAUSDT", "BTCUSDT", "before");
    expect(input).toEqual(SYMBOLS);
  });
});
