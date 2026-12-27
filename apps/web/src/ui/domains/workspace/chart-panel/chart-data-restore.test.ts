import { describe, expect, it } from "vitest";
import type { KLineData } from "klinecharts";

import { TAIL_FEED_MAX_BARS, classifyTailUpdate, planViewportRestore, timestampIndex } from "./chart-data-restore";

const bar = (timestamp: number): KLineData => ({
  timestamp,
  open: 100,
  high: 102,
  low: 99,
  close: 101,
  volume: 10,
  quote_volume: null,
  trade_count: null,
  taker_buy_base_volume: null,
  taker_buy_quote_volume: null,
});

/** `[start, start + count)` 的等间隔 K 线(间隔 1)。 */
const range = (start: number, count: number) => Array.from({ length: count }, (_, index) => bar(start + index));

describe("timestampIndex", () => {
  it("finds exact matches and returns -1 for missing timestamps", () => {
    const bars = range(10, 5);
    expect(timestampIndex(bars, 12)).toBe(2);
    expect(timestampIndex(bars, 10)).toBe(0);
    expect(timestampIndex(bars, 14)).toBe(4);
    expect(timestampIndex(bars, 9)).toBe(-1);
    expect(timestampIndex(bars, 15)).toBe(-1);
    expect(timestampIndex(bars, 11.5)).toBe(-1);
  });

  it("handles empty and single-element lists", () => {
    expect(timestampIndex([], 1)).toBe(-1);
    expect(timestampIndex([bar(7)], 7)).toBe(0);
    expect(timestampIndex([bar(7)], 8)).toBe(-1);
  });
});

describe("classifyTailUpdate", () => {
  it("recognizes a pure right-tail append with an unchanged front", () => {
    const tail = classifyTailUpdate(range(0, 100), range(0, 105));
    expect(tail).toEqual({ droppedFront: 0, bars: range(100, 5) });
  });

  it("recognizes a front drift (budget trim) combined with a tail append", () => {
    // 稳态跟随刷新的落地形状:前端被裁掉 20 根、右端追加 5 根,窗口长度不变。
    const tail = classifyTailUpdate(range(0, 100), range(20, 85));
    expect(tail).toEqual({ droppedFront: 20, bars: range(100, 5) });
  });

  it("recognizes a front drift with nothing appended (refresh that only trims)", () => {
    const tail = classifyTailUpdate(range(0, 100), range(20, 80));
    expect(tail).toEqual({ droppedFront: 20, bars: [] });
  });

  it("rejects a front prepend (another family: engine forward or a rebuild)", () => {
    expect(classifyTailUpdate(range(10, 100), range(0, 105))).toBeNull();
  });

  it("rejects when the previous end was trimmed away (browsing keep-oldest trim)", () => {
    expect(classifyTailUpdate(range(0, 100), range(0, 90))).toBeNull();
  });

  it("rejects a middle rewrite or a healed hole (bars changed inside the overlap)", () => {
    const previous = range(0, 100);
    const next = [...range(0, 50), bar(500), ...range(51, 49)];
    expect(classifyTailUpdate(previous, next)).toBeNull();
  });

  it("rejects when the appended tail exceeds the feed cap", () => {
    expect(classifyTailUpdate(range(0, 100), range(0, 100 + TAIL_FEED_MAX_BARS + 1))).toBeNull();
    expect(classifyTailUpdate(range(0, 100), range(0, 100 + TAIL_FEED_MAX_BARS))).not.toBeNull();
  });

  it("rejects empty inputs", () => {
    expect(classifyTailUpdate([], range(0, 10))).toBeNull();
    expect(classifyTailUpdate(range(0, 10), [])).toBeNull();
  });
});

describe("planViewportRestore", () => {
  const bars = range(0, 100);

  it("lands on realtime for the first data of a context", () => {
    expect(planViewportRestore({ previousEmpty: true, wasAtLatest: true, anchorTimestamp: 5, bars })).toEqual({
      kind: "realtime",
    });
  });

  it("stays put when following the live edge (the engine already landed there)", () => {
    expect(planViewportRestore({ previousEmpty: false, wasAtLatest: true, anchorTimestamp: 5, bars })).toEqual({
      kind: "stay",
    });
  });

  it("restores by index when the visible right-edge anchor survives the rebuild", () => {
    expect(planViewportRestore({ previousEmpty: false, wasAtLatest: false, anchorTimestamp: 42, bars })).toEqual({
      kind: "index",
      index: 42,
    });
  });

  it("falls back to realtime when the anchor is missing or unknown", () => {
    // 锚点缺失 = 整窗被换到另一段(彼时 React 侧必已置跟随);绝不隐式落到窗口起点。
    expect(planViewportRestore({ previousEmpty: false, wasAtLatest: false, anchorTimestamp: 999, bars })).toEqual({
      kind: "realtime",
    });
    expect(planViewportRestore({ previousEmpty: false, wasAtLatest: false, anchorTimestamp: undefined, bars })).toEqual(
      {
        kind: "realtime",
      },
    );
    expect(planViewportRestore({ previousEmpty: false, wasAtLatest: false, anchorTimestamp: 42, bars: [] })).toEqual({
      kind: "realtime",
    });
  });
});
