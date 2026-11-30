import { describe, expect, it } from "vitest";

import type { MarketLevelKind } from "@/generated/gateway-contracts";
import type { MarketLevel } from "./chart-types";
import { VALUE_AREA_KINDS, levelDrawables, levelNote } from "./chart-level-marks";

/**
 * 量分布位只读叠加的画法：POC 一条横线、价值区合成一条带。
 *
 * `levelDrawables` 是纯函数（输入读数 + 锚点时间），所以这里钉的是"形状与不变量"：
 * 带只在两条边都在时出现、线/带各走哪个 overlay、没有锚点时间就什么都不画。
 */

const ANCHOR = "2026-10-16T00:00:00Z";

function level(kind: MarketLevelKind, price: string, over: Partial<MarketLevel> = {}): MarketLevel {
  return {
    kind,
    price,
    time: ANCHOR,
    window_start: null,
    window_end: null,
    window_bars: null,
    value_area_pct: null,
    state: null,
    ...over,
  };
}

describe("levelDrawables", () => {
  it("draws one horizontal line per non-band readout and one band for the value area", () => {
    const drawables = levelDrawables(
      [
        level("poc", "100.5", { window_start: ANCHOR, window_end: ANCHOR, window_bars: 600, value_area_pct: 0.71 }),
        level("vah", "103.0", { window_start: ANCHOR, window_end: ANCHOR, window_bars: 600, value_area_pct: 0.71 }),
        level("val", "98.0", { window_start: ANCHOR, window_end: ANCHOR, window_bars: 600, value_area_pct: 0.71 }),
      ],
      ANCHOR,
    );

    expect(drawables.map((item) => item.key)).toEqual(["value-area", "poc"]);
    expect(drawables[0]?.overlayName).toBe("prophexPriceBand");
    // 带的两锚是"同一时间、两个价位"——时间不承载跨度语义（与报告观察区同一条）。
    expect(drawables[0]?.anchors.map((anchor) => anchor.price)).toEqual(["103.0", "98.0"]);
    expect(drawables[1]?.overlayName).toBe("prophexHorizontalLine");
    expect(drawables[1]?.anchors).toHaveLength(1);
  });

  it("leaves the band out when only one edge is present", () => {
    const drawables = levelDrawables([level("vah", "103.0")], ANCHOR);

    expect(drawables).toEqual([]);
    expect(VALUE_AREA_KINDS.has("vah")).toBe(true);
  });

  it("draws nothing without an anchor time", () => {
    // 没有数据就没有时间锚：拿一个编出来的时间画上去，等于替行情编了一根 K 线。
    expect(levelDrawables([level("poc", "105.0")], null)).toEqual([]);
  });

  it("writes the window facts and the measured share into the note", () => {
    const text = levelNote(level("vah", "103.0", { window_bars: 600, value_area_pct: 0.71, state: "migrated" }));

    expect(text).toBe("价值区上沿 · 103.0 · 窗口 600 根 · 价值区 71% · 价值区已迁移");
  });
});
