import { describe, expect, it } from "vitest";

import { HARMONIC_BANDS } from "@/generated/gateway-contracts";

import {
  harmonicBand,
  harmonicProjection,
  matchingHarmonicFamilies,
  measureXabcdLegs,
  nearestHarmonicFamily,
} from "./chart-harmonic-templates";

/** 一个教科书 Gartley 多头：AB=0.618×XA、BC=0.5×AB、D 落 0.786 XA（从 A 起量）。 */
const GARTLEY_BULLISH = [
  { value: 100 },
  { value: 160 },
  { value: 160 - 60 * 0.618 },
  { value: 160 - 60 * 0.618 + 60 * 0.618 * 0.5 },
  { value: 160 - 60 * 0.786 },
];

describe("harmonic template measurement", () => {
  it("measures the four legs the same way the gateway does", () => {
    const measurement = measureXabcdLegs(GARTLEY_BULLISH);
    expect(measurement).not.toBeNull();
    // ab_xa = 0.618（构造值）；ad_xa 从 A 起量 = 0.786，不是 |X−D|/XA 的 0.214。
    expect(measurement!.ratios.ab_xa).toBeCloseTo(0.618, 6);
    expect(measurement!.ratios.ad_xa).toBeCloseTo(0.786, 6);
    expect(measurement!.bullish).toBe(true);
  });

  it("gives the cd_xc ruler only when X and C differ", () => {
    // X 与 C 同价的窗口：Cypher 那把尺没量出来，但其余四把照常。
    const values = [{ value: 100 }, { value: 160 }, { value: 100 + 60 * 0.618 }, { value: 100 }, { value: 100 }];
    const measurement = measureXabcdLegs(values);
    expect(measurement).not.toBeNull();
    expect(measurement!.ratios.cd_xc).toBeUndefined();
  });

  it("refuses to invent ratios on a zero-length leg", () => {
    expect(
      measureXabcdLegs([{ value: 100 }, { value: 100 }, { value: 100 }, { value: 100 }, { value: 100 }]),
    ).toBeNull();
  });

  it("matches the family the pattern was built from and only that one", () => {
    const measurement = measureXabcdLegs(GARTLEY_BULLISH)!;
    const matched = matchingHarmonicFamilies(measurement, { complete: true });
    expect(matched).toContain("gartley");
    // 结构是多头：所有以"看涨"为前提的族才有资格参评；这条构造值只落 Gartley 的带里。
    expect(matched).toEqual(["gartley"]);
  });

  it("matches nothing when the structure does not alternate", () => {
    // B 高过 A：不是 X↕A↕B↕C↕D 的交替，族语义不适用——比例照给，族判定为空。
    const measurement = measureXabcdLegs([
      { value: 100 },
      { value: 160 },
      { value: 180 },
      { value: 120 },
      { value: 90 },
    ])!;
    expect(measurement.bullish).toBeNull();
    expect(matchingHarmonicFamilies(measurement, { complete: true })).toEqual([]);
  });

  it("reports the nearest family with its overshoot when nothing fits", () => {
    const measurement = measureXabcdLegs([
      { value: 100 },
      { value: 160 },
      { value: 110 },
      { value: 135 },
      { value: 106 },
    ])!;
    const matched = matchingHarmonicFamilies(measurement, { complete: true });
    expect(matched).toEqual([]);
    const nearest = nearestHarmonicFamily(measurement);
    expect(nearest).not.toBeNull();
    expect(nearest!.overshoot).toBeGreaterThan(0);
  });

  it("matches partial patterns on the pre-D keys only", () => {
    const full = measureXabcdLegs(GARTLEY_BULLISH)!;
    // 只喂前四点（D 未落定）：ab_xa / bc_ab 仍可量，Gartley 的这两条带都收。
    const partial = measureXabcdLegs(GARTLEY_BULLISH.slice(0, 4))!;
    expect(partial.ratios.ad_xa).toBeUndefined();
    expect(matchingHarmonicFamilies(partial, { complete: false })).toContain("gartley");
    // 完整判定在不完整的测量上没意义（键不齐就不匹配），这里只钉 partial 的语义。
    expect(full.ratios.cd_bc).toBeDefined();
  });

  it("pins the hand-drawn family bands", () => {
    // 前端表是手画谐波的唯一来源；网关检测器退役后，这张表由这条断言自己站住。
    expect(HARMONIC_BANDS).toEqual({
      gartley: { ab_xa: [0.618, 0.618], bc_ab: [0.382, 0.886], cd_bc: [1.13, 2.618], ad_xa: [0.786, 0.786] },
      bat: { ab_xa: [0.382, 0.886], bc_ab: [0.382, 0.886], cd_bc: [1.618, 3.618], ad_xa: [0.886, 0.886] },
      butterfly: { ab_xa: [0.786, 0.786], bc_ab: [0.382, 0.886], cd_bc: [1.618, 2.618], ad_xa: [1.27, 1.27] },
      crab: { ab_xa: [0.382, 0.618], bc_ab: [0.382, 0.886], cd_bc: [2.618, 3.618], ad_xa: [1.618, 1.618] },
      deep_crab: { ab_xa: [0.886, 0.886], bc_ab: [0.382, 0.886], cd_bc: [2.618, 3.618], ad_xa: [1.618, 1.618] },
      shark: { bc_ab: [1.13, 1.618], cd_bc: [1.618, 2.24], ad_xa: [0.886, 1.13] },
      five_o: { ab_xa: [1.13, 1.618], bc_ab: [1.618, 2.24], ad_xa: [0.5, 0.5] },
      cypher: { ab_xa: [0.382, 0.786], bc_ab: [1.272, 1.414], cd_xc: [0.786, 0.786] },
    });
  });

  it("widens every band by the tolerance on both sides", () => {
    for (const [family, keys] of Object.entries(HARMONIC_BANDS)) {
      for (const [key, band] of Object.entries(keys)) {
        const widened = harmonicBand(family as keyof typeof HARMONIC_BANDS, key as "ab_xa");
        expect(widened).not.toBeNull();
        expect(widened![0]).toBeCloseTo(band![0] - 0.02, 10);
        expect(widened![1]).toBeCloseTo(band![1] + 0.02, 10);
      }
    }
  });

  it("projects cypher's PRZ from XC and the rest from XA", () => {
    expect(harmonicProjection("cypher")).toEqual({ key: "cd_xc", from: "C" });
    expect(harmonicProjection("gartley")).toEqual({ key: "ad_xa", from: "A" });
    expect(harmonicProjection("shark")).toEqual({ key: "ad_xa", from: "A" });
  });
});
