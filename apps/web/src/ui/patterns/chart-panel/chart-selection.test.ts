import { describe, expect, it } from "vitest";
import type { Chart } from "klinecharts";

import { assetIntersectsSelection, selectedAssetIdsForBox } from "./chart-selection";
import type { ChartAsset } from "./chart-types";

const chart: Pick<Chart, "convertToPixel"> = {
  convertToPixel: ((points: { timestamp?: number; value?: number } | Array<{ timestamp?: number; value?: number }>) => {
    const values = Array.isArray(points) ? points : [points];
    return values.map((point) => ({ x: point.timestamp, y: point.value }));
  }) as Chart["convertToPixel"],
};

function object(kind: ChartAsset["kind"], anchors: Array<[number, number]>): ChartAsset {
  return {
    asset_id: `${kind}-${anchors.length}`,
    symbol: "BTCUSDT",
    kind,
    anchors: anchors.map(([time, price]) => ({ time: new Date(time).toISOString(), price: String(price) })),
    style: {},
    visibility_mode: "all",
    visibility_timeframes: [],
    created_at: "2026-07-28T00:00:00Z",
    updated_at: "2026-07-28T00:00:00Z",
  };
}

const box = { left: 40, right: 60, top: 40, bottom: 60 };

describe("chart box selection", () => {
  it("selects a segment that crosses the box even when neither anchor is inside", () => {
    expect(
      assetIntersectsSelection(
        object("trend_line", [
          [0, 0],
          [100, 100],
        ]),
        box,
        chart,
      ),
    ).toBe(true);
  });

  it("selects an infinite horizontal line by its visible intersection", () => {
    expect(assetIntersectsSelection(object("horizontal_line", [[0, 50]]), box, chart)).toBe(true);
  });

  it("does not select a point-like tool outside the box", () => {
    expect(assetIntersectsSelection(object("marker", [[10, 10]]), box, chart)).toBe(false);
  });

  it("hits a fibonacci retracement only inside its two anchors", () => {
    // 锚点 x 跨 0→100，档位线画在这两点之间（回撤改自研有界 overlay 之后）。
    const retracement = object("fibonacci_retracement", [
      [0, 100],
      [100, 0],
    ]);

    // 50% 档（y=50）在锚点区间内 → 命中。
    expect(assetIntersectsSelection(retracement, { left: 40, right: 60, top: 45, bottom: 55 }, chart)).toBe(true);
    // 同一个 y 带，但 x 在锚点区间之外（旧的无界 y 带判定会在这里误命中）→ 不命中。
    expect(assetIntersectsSelection(retracement, { left: 200, right: 260, top: 45, bottom: 55 }, chart)).toBe(false);
  });

  it("hits a gann fan ray far beyond its anchors, but not off its slopes", () => {
    // 原点 (0,0)、尺度点 (100,20)：1×1 斜率 0.2，上束 ±k×0.2、下束同。x=50 处 1×1 的 y=10。
    const fan = object("gann_fan", [
      [0, 0],
      [100, 20],
    ]);
    // 框贴着 1×1 射线（y≈10）且远在两锚点之外（x 40–60 在锚点区间内，挪到 200 之外才见真章）：
    // 用 2×1（斜率 0.4）在 x=250 处 y=100 来验证"射线出锚区间仍命中"。
    expect(assetIntersectsSelection(fan, { left: 240, right: 260, top: 90, bottom: 110 }, chart)).toBe(true);
    // 完全在射线束之外（斜率 1.0 的位置，任何倍数都到不了）→ 不命中。
    expect(assetIntersectsSelection(fan, { left: 240, right: 260, top: 300, bottom: 320 }, chart)).toBe(false);
  });

  it("hits a fibonacci fan only on its level rays", () => {
    // 原点 (0,0)、趋势点 (100,100)：100% 射线斜率 1，50% 斜率 0.5。
    const fan = object("fibonacci_fan", [
      [0, 0],
      [100, 100],
    ]);
    // 50% 射线上 x=250 → y=125 → 框贴 y 125 命中。
    expect(assetIntersectsSelection(fan, { left: 240, right: 260, top: 115, bottom: 135 }, chart)).toBe(true);
    // 同 x 处 y 210–230：夹在 78.6% 档（188.6–204.4）与 100% 档（240–260）之间，没有任何射线穿过。
    expect(assetIntersectsSelection(fan, { left: 240, right: 260, top: 210, bottom: 230 }, chart)).toBe(false);
  });

  it("hits a gann fan ray from a non-zero origin and selects segments with off-screen anchors", () => {
    // 非零原点 (100, 100)、尺度点 (200, 120)：1×1 斜率 0.2，x=300 处 1×1 的 y = 100 + 200*0.2 = 140。
    const fan = object("gann_fan", [
      [100, 100],
      [200, 120],
    ]);
    expect(assetIntersectsSelection(fan, { left: 295, right: 305, top: 135, bottom: 145 }, chart)).toBe(true);
    expect(assetIntersectsSelection(fan, { left: 295, right: 305, top: 500, bottom: 520 }, chart)).toBe(false);

    // 锚点之一落在视口左外侧 (-50, -50)，线段仍穿过视口内选区 (40..60, 40..60)。
    const offscreenSegment = object("trend_line", [
      [-50, -50],
      [100, 100],
    ]);
    expect(assetIntersectsSelection(offscreenSegment, box, chart)).toBe(true);
  });

  it("returns all intersecting object ids", () => {
    const crossing = object("trend_line", [
      [0, 0],
      [100, 100],
    ]);
    const outside = object("marker", [[10, 10]]);
    outside.asset_id = "outside";
    expect(selectedAssetIdsForBox([crossing, outside], box, chart)).toEqual([crossing.asset_id]);
  });
});
