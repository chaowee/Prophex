import type { KLineData } from "klinecharts";
import { describe, expect, it } from "vitest";

import { resolveIndicatorPrecision, validateIndicatorParams } from "./indicator-param-schema";
import { calcCci, calcCr, calcEmv, calcObv, calcPvt, calcSar } from "./prophex-extra-indicators";

function bar(index: number, open: number, high: number, low: number, close: number, volume = 100): KLineData {
  return {
    timestamp: Date.UTC(2026, 7, 1) + index * 60_000,
    open,
    high,
    low,
    close,
    volume,
  };
}

describe("prophex-extra-indicators & indicator-param-schema", () => {
  it("computes standard cumulative PVT using percentage close change", () => {
    const bars = [bar(0, 100, 102, 99, 100, 50), bar(1, 100, 112, 100, 110, 200), bar(2, 110, 110, 95, 99, 100)];
    const pvt = calcPvt(bars);
    expect(pvt[0]?.pvt).toBe(0);
    // +10% * 200 = +20
    expect(pvt[1]?.pvt).toBeCloseTo(20, 8);
    // -10% * 100 = -10 => 20 - 10 = 10
    expect(pvt[2]?.pvt).toBeCloseTo(10, 8);
  });

  it("computes OBV and optional MAOBV", () => {
    const bars = [
      bar(0, 10, 11, 9, 10, 100),
      bar(1, 10, 12, 10, 11, 150),
      bar(2, 11, 12, 9, 9.5, 50),
      bar(3, 9.5, 11, 9, 10.5, 200),
    ];
    const obv = calcObv(bars, [2]);
    expect(obv.map((item) => item.obv)).toEqual([0, 150, 100, 300]);
    expect(obv[2]?.maObv).toBeCloseTo(125, 8);
    expect(obv[3]?.maObv).toBeCloseTo(200, 8);
  });

  it("computes CR over a true rolling window so old spikes expire after period bars", () => {
    const bars: KLineData[] = [
      bar(0, 100, 101, 99, 100),
      // 第 1 根暴涨冲击
      bar(1, 100, 180, 100, 150),
      // 随后连续窄幅对称震荡
      ...Array.from({ length: 12 }, (_, idx) => bar(idx + 2, 100, 105, 95, 100)),
    ];
    const cr = calcCr(bars, [5, 2, 3, 4, 5]);
    // 窗口 5 内（index=5）仍包含第 1 根暴涨，CR 显著高于 150
    expect(cr[5]?.cr).toBeGreaterThan(150);
    // 窗口滑过第 1 根后（index=10，纯对称窄幅区间），CR 回落到 100（修复上游永不减旧根的累积 Bug）
    expect(cr[10]?.cr).toBeCloseTo(100, 6);
  });

  it("activates both period and signalPeriod parameters in EMV", () => {
    const bars = Array.from({ length: 30 }, (_, idx) =>
      bar(idx, 100 + idx, 103 + idx + (idx % 3), 98 + idx, 101 + idx, 100 + (idx % 5) * 20),
    );
    const shortSignal = calcEmv(bars, [5, 3]);
    const longSignal = calcEmv(bars, [5, 9]);
    expect(shortSignal[25]?.emv).toBeCloseTo(longSignal[25]?.emv ?? Number.NaN, 8);
    expect(shortSignal[25]?.maEmv).not.toBeCloseTo(longSignal[25]?.maEmv ?? Number.NaN, 4);
  });

  it("seeds SAR from initial trend and symmetrically resets af=startAf on flips", () => {
    // 起手连跌段 -> 随后反转上破
    const downtrendThenFlip = [
      bar(0, 100, 101, 98, 99),
      bar(1, 99, 99.5, 95, 96),
      bar(2, 96, 97, 92, 93),
      bar(3, 93, 94, 89, 90),
      bar(4, 91, 105, 91, 104),
      bar(5, 104, 108, 102, 107),
      bar(6, 107, 110, 105, 109),
    ];
    const sar = calcSar(downtrendThenFlip, [2, 5, 20]);
    // 起手下跌：第 1 根 SAR 位于价格上方（bull = -1）
    expect(sar[1]?.bull).toBe(-1);
    expect(sar[1]?.sar).toBeGreaterThan(downtrendThenFlip[1]!.close);
    // 第 4 根突破上翻多头（bull = 1），第 5 根受 Wilder 前两根最低价（bar3.low=89）钳制保持 89，
    // 第 6 根以步进后的 af = startAf(0.02) + stepAf(0.05) = 0.07（而非翻倍错算）递推
    expect(sar[4]?.bull).toBe(1);
    expect(sar[4]?.sar).toBe(89);
    expect(sar[5]?.sar).toBe(89);
    expect(sar[6]?.sar).toBeCloseTo(89 + 0.07 * (108 - 89), 8);
  });

  it("validates parameter count, integer periods, float multiplier slots, and dynamic precision", () => {
    expect(validateIndicatorParams("macd", [12, 26]).ok).toBe(false);
    expect(validateIndicatorParams("rsi", [14.5]).ok).toBe(false);
    expect(validateIndicatorParams("rsi", [0]).ok).toBe(false);
    expect(validateIndicatorParams("boll", [20, 2.5]).ok).toBe(true);
    expect(validateIndicatorParams("boll", [20.5, 2]).ok).toBe(false);
    expect(validateIndicatorParams("sar", [2, 2, 20]).ok).toBe(true);

    // PEPE 级 8 位小数现价：MACD 升至 10 位精度，ATR 由 series="price" 跟随品种，RSI 保持 2 位
    expect(resolveIndicatorPrecision("macd", 8)).toBe(10);
    expect(resolveIndicatorPrecision("atr", 8)).toBeUndefined();
    expect(resolveIndicatorPrecision("rsi", 8)).toBe(2);
  });

  it("computes exact zero CCI on flat bars after a huge price spike leaves the window", () => {
    const bars: KLineData[] = [bar(0, 1e14, 1e14, 1e14, 1e14)];
    for (let i = 1; i < 30; i += 1) {
      bars.push(bar(i, 100, 100, 100, 100));
    }
    const cci = calcCci(bars, [14]);
    expect(cci[29]?.cci).toBe(0);
  });
});
