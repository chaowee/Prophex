import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Chart } from "klinecharts";

import { applyUiPreferencesSnapshot } from "@/ui/lib/ui-preferences-store";
import {
  DEFAULT_RIGHT_MARGIN_PERCENT,
  MAX_RIGHT_MARGIN_PERCENT,
  applyRightMargin,
  applyRightOffset,
  createRightMarginSync,
  currentRightMarginPercent,
  readRightMarginPercent,
  rightMarginPixels,
  syncRightMarginToWidth,
  writeRightMarginPercent,
} from "./chart-right-margin";

function chartMock({
  width = 800,
  offset = 40,
  bars = 100,
  to = bars,
}: {
  width?: number;
  offset?: number;
  bars?: number;
  to?: number;
} = {}) {
  const calls: string[] = [];
  const chart = {
    getSize: vi.fn(() => ({ width, height: 600, left: 0, right: 0, top: 0, bottom: 0 })),
    getOffsetRightDistance: vi.fn(() => offset),
    setMaxOffsetRightDistance: vi.fn((value: number) => calls.push(`max:${value}`)),
    setOffsetRightDistance: vi.fn((value: number) => calls.push(`offset:${value}`)),
    getDataList: vi.fn(() => Array.from({ length: bars }, () => ({}))),
    getVisibleRange: vi.fn(() => ({ from: 0, to, realFrom: 0, realTo: to })),
  };
  return { calls, chart: chart as unknown as Chart, mocks: chart };
}

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("chart right margin", () => {
  it("defaults to a compact margin when nothing valid is stored", () => {
    expect(readRightMarginPercent()).toBe(DEFAULT_RIGHT_MARGIN_PERCENT);
    applyUiPreferencesSnapshot({ chart_right_margin: "{" });
    expect(readRightMarginPercent()).toBe(DEFAULT_RIGHT_MARGIN_PERCENT);
    applyUiPreferencesSnapshot({ chart_right_margin: { percent: "80" } });
    expect(readRightMarginPercent()).toBe(DEFAULT_RIGHT_MARGIN_PERCENT);
  });

  it("round-trips a percentage and clamps it into the supported range", () => {
    writeRightMarginPercent(37);
    expect(readRightMarginPercent()).toBe(37);

    writeRightMarginPercent(120);
    expect(readRightMarginPercent()).toBe(MAX_RIGHT_MARGIN_PERCENT);

    writeRightMarginPercent(-4);
    expect(readRightMarginPercent()).toBe(0);
  });

  it("does not break the chart when storage rejects the write", () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("quota exceeded");
    });
    expect(() => writeRightMarginPercent(20)).not.toThrow();
    setItem.mockRestore();
  });

  it("turns a percentage into plot pixels and clamps at 80%", () => {
    expect(rightMarginPixels(5, 800)).toBe(40);
    expect(rightMarginPixels(80, 800)).toBe(640);
    expect(rightMarginPixels(120, 800)).toBe(640);
  });

  it("sets the max before the offset so the large margin is not clamped away", () => {
    const { calls, chart } = chartMock();
    expect(applyRightMargin(chart, 5)).toBe(true);
    expect(calls).toEqual(["max:640", "offset:40"]);
  });

  it("restores an exact offset and keeps it inside the current width", () => {
    const { calls, chart } = chartMock({ offset: 320 });
    expect(currentRightMarginPercent(chart)).toBe(40);
    expect(applyRightOffset(chart, 720)).toBe(true);
    expect(calls).toEqual(["max:640", "offset:640"]);
  });

  it("only updates the limit when the viewport is browsing history", () => {
    const { calls, chart } = chartMock({ to: 80 });
    expect(syncRightMarginToWidth(chart, 20)).toBe(true);
    expect(calls).toEqual(["max:640"]);
  });

  it("reapplies the persisted margin when the viewport is at the latest region", () => {
    const { calls, chart } = chartMock();
    expect(syncRightMarginToWidth(chart, 20)).toBe(true);
    expect(calls).toEqual(["max:640", "offset:160"]);
  });

  it("reports the current margin after a scroll settles, but never while browsing history", () => {
    vi.useFakeTimers();
    const atLatest = chartMock({ offset: 320 });
    const history = chartMock({ offset: 320, to: 80 });
    const onChange = vi.fn();
    const sync = createRightMarginSync({
      getChart: () => atLatest.chart,
      isDisposed: () => false,
      onRightMarginChange: onChange,
    });

    sync.handle();
    vi.advanceTimersByTime(179);
    expect(onChange).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(onChange).toHaveBeenCalledWith(40);
    expect(atLatest.calls).toEqual(["max:640", "offset:320"]);
    sync.dispose();

    const browsing = createRightMarginSync({
      getChart: () => history.chart,
      isDisposed: () => false,
      onRightMarginChange: onChange,
    });
    browsing.handle();
    vi.advanceTimersByTime(200);
    expect(onChange).toHaveBeenCalledTimes(1);
    browsing.dispose();
  });

  it("clears a pending report when disposed", () => {
    vi.useFakeTimers();
    const { chart } = chartMock();
    const onChange = vi.fn();
    const sync = createRightMarginSync({
      getChart: () => chart,
      isDisposed: () => false,
      onRightMarginChange: onChange,
    });
    sync.handle();
    sync.dispose();
    vi.advanceTimersByTime(200);
    expect(onChange).not.toHaveBeenCalled();
  });
});
