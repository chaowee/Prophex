import type { Chart } from "klinecharts";
import { describe, expect, it, vi } from "vitest";

import { applyYAxisMode, formatCandleCountdown, resetCandleYAxisAutoScale } from "./chart-axis-scale";
import { getVolumePrecision, priceDecimalsOf } from "./chart-utils";

describe("chart-axis-scale & precision helpers", () => {
  it("formats live candle countdown and hides expired historical bars", () => {
    const openMs = Date.UTC(2026, 8, 1, 12, 0, 0);
    expect(formatCandleCountdown(openMs, "15m", openMs + 14 * 60_000 + 25_000)).toBe("00:35");
    expect(formatCandleCountdown(openMs, "4h", openMs + 60_000)).toBe("03:59:00");
    expect(formatCandleCountdown(openMs, "1w", openMs + 86_400_000)).toBe("6d 00:00:00");
    // 已收盘的历史快照不伪造倒计时
    expect(formatCandleCountdown(openMs, "15m", openMs + 20 * 60_000)).toBe("");
  });

  it("switches candle_pane Y-axis between linear and logarithm and resets auto-scale", () => {
    const setAutoCalcTickFlag = vi.fn();
    const overrideYAxis = vi.fn();
    const resize = vi.fn();
    const chart = {
      overrideYAxis,
      getYAxes: () => [{ setAutoCalcTickFlag }],
      resize,
    } as unknown as Chart;

    applyYAxisMode(chart, "log");
    expect(overrideYAxis).toHaveBeenCalledWith({ paneId: "candle_pane", name: "logarithm" });
    applyYAxisMode(chart, "normal");
    expect(overrideYAxis).toHaveBeenCalledWith({ paneId: "candle_pane", name: "normal" });

    resetCandleYAxisAutoScale(chart);
    expect(setAutoCalcTickFlag).toHaveBeenCalledWith(true);
    expect(resize).toHaveBeenCalledTimes(1);
  });

  it("handles uppercase/lowercase scientific exponents and positive exponents in priceDecimalsOf", () => {
    expect(priceDecimalsOf("1.5e-7")).toBe(8);
    expect(priceDecimalsOf("1.5E-7")).toBe(8);
    expect(priceDecimalsOf("1.25e+4")).toBe(2);
    expect(priceDecimalsOf("1.25E4")).toBe(2);
  });

  it("adapts volume precision to typical bar volume magnitude", () => {
    const makePoints = (vol: string) => [
      {
        ts: "2026-08-01T00:00:00Z",
        open: "1",
        high: "2",
        low: "1",
        close: "1.5",
        volume: vol,
        quote_volume: null,
        trade_count: null,
        taker_buy_base_volume: null,
        taker_buy_quote_volume: null,
      },
    ];
    expect(getVolumePrecision(makePoints("2500000"))).toBe(0);
    expect(getVolumePrecision(makePoints("45.2"))).toBe(2);
    expect(getVolumePrecision(makePoints("2.5"))).toBe(3);
    expect(getVolumePrecision(makePoints("0.0042"))).toBe(4);
  });
});
