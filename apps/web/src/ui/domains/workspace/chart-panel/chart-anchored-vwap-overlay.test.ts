import type { KLineData } from "klinecharts";
import { describe, expect, it } from "vitest";

import { computeAnchoredVwapSeries, locateAnchoredVwapStartIndex } from "./chart-anchored-vwap-overlay";
import { assetIntersectsSelection } from "./chart-selection";
import type { ChartAsset } from "./chart-types";

const T0 = Date.parse("2026-08-01T00:00:00Z");
const HOUR = 3_600_000;

const SAMPLE_BARS: KLineData[] = [
  {
    timestamp: T0,
    open: 99,
    high: 102,
    low: 96,
    close: 102,
    volume: 10,
    quote_volume: null,
    trade_count: null,
    taker_buy_base_volume: null,
    taker_buy_quote_volume: null,
  }, // TP = 100
  {
    timestamp: T0 + HOUR,
    open: 102,
    high: 114,
    low: 102,
    close: 114,
    volume: 30,
    quote_volume: null,
    trade_count: null,
    taker_buy_base_volume: null,
    taker_buy_quote_volume: null,
  }, // TP = 110
  {
    timestamp: T0 + 2 * HOUR,
    open: 114,
    high: 126,
    low: 114,
    close: 120,
    volume: 60,
    quote_volume: null,
    trade_count: null,
    taker_buy_base_volume: null,
    taker_buy_quote_volume: null,
  }, // TP = 120
];

describe("anchored VWAP overlay math & hit testing", () => {
  it("从锚点所在 K 线起逐根计算典型价成交量加权均价与标准差包络", () => {
    expect(locateAnchoredVwapStartIndex(SAMPLE_BARS, T0 + HOUR, HOUR)).toBe(1);
    const series = computeAnchoredVwapSeries(SAMPLE_BARS, T0 + HOUR, HOUR);
    expect(series).toHaveLength(2);
    expect(series[0]!.vwap).toBeCloseTo(110, 6);
    expect(series[0]!.upper).toBeCloseTo(110, 6);
    // (110*30 + 120*60) / 90 = 116.6666667
    expect(series[1]!.vwap).toBeCloseTo(10500 / 90, 5);
    expect(series[1]!.upper).toBeGreaterThan(series[1]!.vwap);
    expect(series[1]!.lower).toBeLessThan(series[1]!.vwap);
  });

  it("锚点早于已加载首根或晚于末根收盘边界时返回空序列，不从窗口首根伪造曲线", () => {
    expect(computeAnchoredVwapSeries(SAMPLE_BARS, T0 - HOUR, HOUR)).toEqual([]);
    expect(computeAnchoredVwapSeries(SAMPLE_BARS, T0 + 3 * HOUR, HOUR)).toEqual([]);
  });

  it("框选命中按锚定 VWAP 曲线段判定", () => {
    const asset: ChartAsset = {
      asset_id: "avwap-box-1",
      symbol: "BTCUSDT",
      kind: "anchored_vwap",
      anchors: [{ time: new Date(T0).toISOString(), price: "100" }],
      style: {},
      note: null,
      visibility_mode: "all",
      visibility_timeframes: [],
      visibility_start_at: null,
      visibility_end_at: null,
      created_at: new Date(T0).toISOString(),
      updated_at: new Date(T0).toISOString(),
      version: 1,
    };
    const fakeChart = {
      getDataList: () => SAMPLE_BARS,
      convertToPixel: (pts: unknown) => {
        const arr = Array.isArray(pts) ? pts : [pts];
        return arr.map((pt: { timestamp?: number; value?: number }) => ({
          x: (((pt.timestamp ?? T0) - T0) / HOUR) * 100,
          y: 300 - (pt.value ?? 100),
        }));
      },
    };
    // 曲线 x 从 0 延伸至 200，框在 x=[140..170], y=[170..205] 穿过第二段曲线
    expect(assetIntersectsSelection(asset, { left: 140, right: 170, top: 170, bottom: 205 }, fakeChart as never)).toBe(
      true,
    );
    expect(assetIntersectsSelection(asset, { left: 140, right: 170, top: 10, bottom: 50 }, fakeChart as never)).toBe(
      false,
    );
  });
});
