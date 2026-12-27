import { describe, expect, it } from "vitest";

import { INDICATOR_CATALOG, INDICATOR_PRESETS, PRESET_INDICATORS } from "@/generated/gateway-indicator-contracts";
import { applyUiPreferencesSnapshot, resetUiPreferencesStore } from "@/ui/lib/ui-preferences-store";
import type { ChartIndicatorInstance, ProphexKLineData } from "./chart-types";
import {
  readAnalysisCustomIndicators,
  readAnalysisIndicatorMode,
  readAnalysisIndicatorPreset,
  resolveEffectiveAnalysisIndicators,
} from "./analysis-indicator-preferences";
import { INDICATOR_CONFIG, formatIndicatorSpecLabel, visibleIndicatorSpecs } from "./chart-panel-runtime";
import { calcAo, calcBrar, calcCci, calcSmaCn } from "./prophex-extra-indicators";
import { calcCvd, calcDc, calcKc, calcMfi, calcStochRsi, calcVwap } from "./prophex-modern-indicators";
import { calcDmi, calcKdj, calcRsi } from "./prophex-parity-indicators";

function sampleCandles(count = 45, withTaker = true): ProphexKLineData[] {
  return Array.from({ length: count }, (_, idx) => {
    const base = 100 + Math.sin(idx * 0.35) * 6 + idx * 0.4;
    const open = base - 0.6;
    const close = base + (idx % 3 === 0 ? -0.5 : 0.8);
    const high = Math.max(open, close) + 1.4;
    const low = Math.min(open, close) - 1.2;
    const volume = 200 + (idx % 7) * 35;
    return {
      timestamp: 1_700_000_000_000 + idx * 3_600_000,
      open,
      high,
      low,
      close,
      volume,
      ...(withTaker ? { takerBuyVolume: volume * (idx % 2 === 0 ? 0.62 : 0.41) } : {}),
    };
  });
}

describe("prophex unified 35-indicator parity and modern operators", () => {
  it("exposes all 35 standard indicators and 8 orthogonal preset specs", () => {
    expect(INDICATOR_CATALOG).toHaveLength(35);
    expect(PRESET_INDICATORS).toHaveLength(8);
    expect(PRESET_INDICATORS.map(formatIndicatorSpecLabel)).toEqual([
      "EMA(20,50,144,169,200)",
      "VWAP(20,2)",
      "BOLL(20,2)",
      "KC(20,1.5)",
      "MACD(12,26,9)",
      "RSI(14)",
      "DMI(14,6)",
      "CVD(20)",
    ]);
  });

  it("computes exact Chinese weighted SMA(N, M) using denominator N instead of N+1", () => {
    const bars: ProphexKLineData[] = [10, 20, 30, 40, 50].map((close, idx) => ({
      timestamp: idx,
      open: close,
      high: close,
      low: close,
      close,
      volume: 100,
    }));
    const rows = calcSmaCn(bars, [3, 1]);
    expect(rows[0]).toEqual({});
    expect(rows[1]).toEqual({});
    // Seed = (10+20+30)/3 = 20; next = (1*40 + 2*20)/3 = 80/3
    expect(rows[2]?.sma).toBeCloseTo(20, 12);
    expect(rows[3]?.sma).toBeCloseTo(80 / 3, 12);
    expect(rows[4]?.sma).toBeCloseTo((1 * 50 + 2 * (80 / 3)) / 3, 12);
  });

  it("clamps negative overnight gaps to zero in BRAR", () => {
    const bars: ProphexKLineData[] = [
      {
        timestamp: 1,
        open: 100,
        high: 102,
        low: 99,
        close: 101,
        volume: 50,
        quote_volume: null,
        trade_count: null,
        taker_buy_base_volume: null,
        taker_buy_quote_volume: null,
      },
      // Gap down below prevClose (101): high=98 -> max(0, 98-101) MUST be 0, never negative
      {
        timestamp: 2,
        open: 97,
        high: 98,
        low: 95,
        close: 96,
        volume: 50,
        quote_volume: null,
        trade_count: null,
        taker_buy_base_volume: null,
        taker_buy_quote_volume: null,
      },
      {
        timestamp: 3,
        open: 96,
        high: 97,
        low: 94,
        close: 95,
        volume: 50,
        quote_volume: null,
        trade_count: null,
        taker_buy_base_volume: null,
        taker_buy_quote_volume: null,
      },
    ];
    const rows = calcBrar(bars, [2]);
    // Bar 0..1: (1 + 0) / (2 + 6) * 100 = 12.5; Bar 1..2: (0 + 1) / (6 + 2) * 100 = 12.5
    // (unclamped upstream bug would yield -25 on both!)
    expect(rows[1]?.br).toBeCloseTo(12.5, 12);
    expect(rows[2]?.br).toBeCloseTo(12.5, 12);
  });

  it("computes multi-period RSI, normalized KDJ, and Wilder DMI without NaN drift", () => {
    const bars = sampleCandles(45);
    const rsiRows = calcRsi(bars, [6, 12, 24]);
    const lastRsi = rsiRows.at(-1)!;
    expect(lastRsi.rsi1).toBeGreaterThan(0);
    expect(lastRsi.rsi2).toBeGreaterThan(0);
    expect(lastRsi.rsi3).toBeGreaterThan(0);

    const kdjLast = calcKdj(bars, [9, 3, 3]).at(-1)!;
    expect(kdjLast.k).toBeDefined();
    expect(kdjLast.d).toBeDefined();
    expect(kdjLast.j).toBeCloseTo(3 * kdjLast.k! - 2 * kdjLast.d!, 12);

    const dmiLast = calcDmi(bars, [14, 6]).at(-1)!;
    expect(dmiLast.pdi).toBeGreaterThanOrEqual(0);
    expect(dmiLast.mdi).toBeGreaterThanOrEqual(0);
    expect(dmiLast.adx).toBeGreaterThanOrEqual(0);
    expect(dmiLast.adxr).toBeGreaterThanOrEqual(0);
  });

  it("computes VWAP, KC, DC, StochRSI, MFI, and honest CVD with/without takerBuyVolume", () => {
    const bars = sampleCandles(50, true);
    const vwap = calcVwap(bars, [20, 2]).at(-1)!;
    expect(vwap.up).toBeGreaterThan(vwap.mid!);
    expect(vwap.mid).toBeGreaterThan(vwap.dn!);

    const kc = calcKc(bars, [20, 1.5]).at(-1)!;
    expect(kc.up).toBeGreaterThan(kc.mid!);
    expect(kc.mid).toBeGreaterThan(kc.dn!);

    const dc = calcDc(bars, [20]).at(-1)!;
    expect(dc.mid).toBeCloseTo((dc.up! + dc.dn!) / 2, 12);

    const stochRsi = calcStochRsi(bars, [14, 14, 3, 3]).at(-1)!;
    expect(stochRsi.k).toBeGreaterThanOrEqual(0);
    expect(stochRsi.k).toBeLessThanOrEqual(100);
    expect(stochRsi.d).toBeDefined();

    const mfi = calcMfi(bars, [14]).at(-1)!;
    expect(mfi.mfi).toBeGreaterThanOrEqual(0);
    expect(mfi.mfi).toBeLessThanOrEqual(100);

    const cvd = calcCvd(bars, [20]).at(-1)!;
    expect(cvd.delta).toBeDefined();
    expect(cvd.cvd).toBeDefined();
    expect(cvd.maCvd).toBeDefined();

    // State honesty: missing takerBuyVolume never fabricates 0-line CVD
    const noTakerCvd = calcCvd(sampleCandles(30, false), [20]);
    expect(noTakerCvd.every((row) => row.cvd === undefined && row.delta === undefined)).toBe(true);
  });

  it("filters hidden chart instances for import and resolves school presets vs custom indicator preferences", () => {
    const instances: ChartIndicatorInstance[] = [
      { id: "1", type: "ema", params: [21, 55], visible: true },
      { id: "2", type: "macd", params: [12, 26, 9], visible: false },
      { id: "3", type: "ema", params: [21, 55] },
      { id: "4", type: "vwap", params: [20, 2], visible: true },
    ];
    expect(visibleIndicatorSpecs(instances)).toEqual([
      { type: "ema", params: [21, 55] },
      { type: "vwap", params: [20, 2] },
    ]);
    expect(visibleIndicatorSpecs([{ id: "hidden", type: "rsi", params: [14], visible: false }])).toEqual([]);

    expect(INDICATOR_CONFIG.ema.name).toBe("prophexEma");
    expect(INDICATOR_CONFIG.cci.name).toBe("prophexCci");
    expect(INDICATOR_CONFIG.ao.name).toBe("prophexAo");
    expect(Object.keys(INDICATOR_PRESETS)).toEqual(["balanced", "trend_breakout", "range_reversion", "orderflow_pa"]);

    const bars = sampleCandles(45, true);
    expect(calcCci(bars, [14]).at(-1)?.cci).toBeDefined();
    expect(calcAo(bars, [5, 34]).at(-1)?.ao).toBeDefined();

    resetUiPreferencesStore();
    applyUiPreferencesSnapshot({
      analysis_indicator_mode: "custom",
      analysis_indicator_preset: "trend_breakout",
      analysis_custom_indicators: [],
    });
    expect(readAnalysisIndicatorMode()).toBe("custom");
    expect(readAnalysisIndicatorPreset()).toBe("trend_breakout");
    expect(readAnalysisCustomIndicators()).toEqual([]);
    expect(resolveEffectiveAnalysisIndicators("preset", "orderflow_pa", [])).toHaveLength(4);
    resetUiPreferencesStore();
  });
});
