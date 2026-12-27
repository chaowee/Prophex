import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { KLineData } from "klinecharts";
import type { MutableRefObject } from "react";

import { MAX_INDICATOR_PARAM } from "./chart-types";
import type { ChartAssetKind } from "@/generated/gateway-contracts";
import { applyUiPreferencesSnapshot, resetUiPreferencesStore } from "@/ui/lib/ui-preferences-store";
import type { ChartAsset, ChartAssetAnchor } from "./chart-types";
import { TOOL_META, TOOL_STEP_INSTRUCTIONS } from "./chart-tool-meta";
import {
  DEFAULT_INDICATOR_PARAMS,
  countIndicatorPanes,
  dedupeIndicatorInstances,
  enqueueRealtimeBar,
  hasRequiredAnchors,
  indicatorPane,
  instanceShortName,
  isRealtimeContinuation,
  makeIndicatorInstance,
  overlayNameForAsset,
  overlayNameForSuggestion,
  readIndicatorPreference,
  sameTimestamps,
  toAnchors,
  toggleIndicatorType,
} from "./chart-panel-runtime";
import { calcAtr, calcBoll, calcIchimoku, calcMacd, calcSuperTrend } from "./indicator-registry";

const BASE = Date.UTC(2026, 6, 18, 0, 0, 0);
const MINUTE = 60_000;

function makeBar(timestamp: number): KLineData {
  return {
    timestamp,
    open: 1,
    high: 1,
    low: 1,
    close: 1,
    volume: 1,
    quote_volume: null,
    trade_count: null,
    taker_buy_base_volume: null,
    taker_buy_quote_volume: null,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("toAnchors", () => {
  it("keeps raw timestamp and price from the canvas point", () => {
    const anchors = toAnchors([{ timestamp: BASE + 12345, value: 123.45 }]);
    expect(anchors).toEqual([{ time: new Date(BASE + 12345).toISOString(), price: "123.45" }]);
  });

  it("skips anchors with invalid timestamp or value", () => {
    const anchors = toAnchors([
      { timestamp: Number.NaN, value: 100 },
      { timestamp: BASE, value: Number.NaN },
      { timestamp: BASE + MINUTE, value: 101 },
    ]);
    expect(anchors).toHaveLength(1);
    expect(anchors[0]!.price).toBe("101");
  });
});

describe("dedupeIndicatorInstances", () => {
  it("keeps the first instance per type and drops duplicates", () => {
    const first = { id: "ma-1", type: "ma" as const, params: [5, 20] };
    const duplicate = { id: "ma-2", type: "ma" as const, params: [10, 30] };
    const rsi = { id: "rsi-1", type: "rsi" as const, params: [6] };
    expect(dedupeIndicatorInstances([first, duplicate, rsi])).toEqual([first, rsi]);
  });

  it("preserves order and handles empty input", () => {
    expect(dedupeIndicatorInstances([])).toEqual([]);
    expect(
      dedupeIndicatorInstances([
        { id: "ema-1", type: "ema" as const, params: [6, 12, 20] },
        { id: "ema-2", type: "ema" as const, params: [10, 24, 50] },
        { id: "vol-1", type: "volume" as const, params: [5, 10] },
      ]).map((item) => item.id),
    ).toEqual(["ema-1", "vol-1"]);
  });
});

describe("toggleIndicatorType", () => {
  it("adds a default instance with the given id when the type is off", () => {
    expect(toggleIndicatorType([], "rsi", "rsi-new")).toEqual([
      { id: "rsi-new", type: "rsi", params: DEFAULT_INDICATOR_PARAMS.rsi },
    ]);
  });

  it("removes the whole type when it is already on", () => {
    const ma = { id: "ma-1", type: "ma" as const, params: [5, 20] };
    const vol = { id: "vol-1", type: "volume" as const, params: [5, 10] };
    // 类型即开关：其余实例保持原样，不产生第二组参数。
    expect(toggleIndicatorType([ma, vol], "ma", "ma-2")).toEqual([vol]);
  });
});

describe("indicator pane placement", () => {
  it("tells main-plot indicators from sub-pane ones", () => {
    // 主图叠在 K 线上，副图各占一块高度——这是"点下去图会怎么变"。
    expect(indicatorPane({ id: "ma-1", type: "ma", params: [5, 20] })).toBe("main");
    expect(indicatorPane({ id: "macd-1", type: "macd", params: [12, 26, 9] })).toBe("sub");
  });

  it("counts how many panes the enabled indicators occupy", () => {
    expect(countIndicatorPanes([])).toEqual({ main: 0, sub: 0 });
    expect(
      countIndicatorPanes([
        { id: "ma-1", type: "ma", params: [5, 20] },
        { id: "boll-1", type: "boll", params: [20, 2] },
        { id: "macd-1", type: "macd", params: [12, 26, 9] },
      ]),
    ).toEqual({ main: 2, sub: 1 });
  });
});

describe("hasRequiredAnchors", () => {
  const valid = (time: string, price: string): ChartAssetAnchor => ({ time, price });

  it("accepts when valid anchor count reaches the tool requirement", () => {
    expect(hasRequiredAnchors("horizontal_line", [valid("2026-07-18T00:00:00Z", "100")])).toBe(true);
    expect(
      hasRequiredAnchors("trend_line", [valid("2026-07-18T00:00:00Z", "100"), valid("2026-07-18T01:00:00Z", "101")]),
    ).toBe(true);
  });

  it("rejects malformed or missing anchors", () => {
    expect(
      hasRequiredAnchors("horizontal_line", [
        { time: "not-a-date", price: "100" },
        { time: "2026-07-18T00:00:00Z", price: null },
      ]),
    ).toBe(false);
    expect(hasRequiredAnchors("trend_line", [valid("2026-07-18T00:00:00Z", "100")])).toBe(false);
  });

  it("rejects valid anchors that skip a required position (R-q1)", () => {
    // 第 1 个锚点无效，即使后续有两个有效锚点也不接受——避免脏序列形状被静默改写。
    expect(
      hasRequiredAnchors("trend_line", [
        { time: "not-a-date", price: "100" },
        valid("2026-07-18T00:00:00Z", "100"),
        valid("2026-07-18T01:00:00Z", "101"),
      ]),
    ).toBe(false);
  });
});

describe("overlayNameForAsset / overlayNameForSuggestion", () => {
  const baseAsset: ChartAsset = {
    asset_id: "report-suggestion-x",
    symbol: "BTCUSDT",
    kind: "rectangle",
    anchors: [],
    style: {},
    note: null,
    visibility_mode: "all",
    visibility_timeframes: [],
    created_at: "2026-07-18T00:00:00Z",
    updated_at: "2026-07-18T00:00:00Z",
  };

  it("routes every asset by its tool kind alone", () => {
    // 报告建议不再落图：资产（手画与识别后保留）共用同一套图元，画法只由 kind 决定。
    expect(overlayNameForAsset(baseAsset)).toBe("prophexRectangle");
    expect(overlayNameForAsset({ ...baseAsset, kind: "horizontal_line" })).toBe("prophexHorizontalLine");
  });

  it("gives the not-yet-accepted preview the same routing", () => {
    expect(overlayNameForSuggestion({ kind: "observation_zone", object_kind: "rectangle" })).toBe("prophexPriceBand");
    expect(overlayNameForSuggestion({ kind: "observation_zone", object_kind: "horizontal_line" })).toBe(
      "prophexHorizontalLine",
    );
    expect(overlayNameForSuggestion({ kind: "target", object_kind: "horizontal_line" })).toBe("prophexHorizontalLine");
  });
});

describe("TOOL_STEP_INSTRUCTIONS", () => {
  it("covers every step of the tools it lists, and only real tools", () => {
    // 逐步指引的不变式：数组长度必须等于该工具的锚点数——多一句会指到不存在的
    // 一步，少一句会回落到静态句（第 N 步念错话）。列了不存在的工具同理红。
    for (const [tool, steps] of Object.entries(TOOL_STEP_INSTRUCTIONS)) {
      expect(tool in TOOL_META, `${tool} 不在 TOOL_META 里`).toBe(true);
      expect(steps!.length, `${tool} 的逐步指引句数`).toBe(TOOL_META[tool as ChartAssetKind].requiredAnchors);
    }
    // 多锚工具都该有逐步表：锚点越多，"每步点哪个"越是锚点语义而不是一句话能概括的。
    for (const [tool, meta] of Object.entries(TOOL_META) as Array<[ChartAssetKind, { requiredAnchors: number }]>) {
      if (meta.requiredAnchors >= 3) {
        expect(TOOL_STEP_INSTRUCTIONS[tool], `${tool}（${meta.requiredAnchors} 锚）应有逐步指引`).toBeTruthy();
      }
    }
  });
});

describe("sameTimestamps", () => {
  it("compares length and every timestamp", () => {
    expect(sameTimestamps([makeBar(1), makeBar(2)], [makeBar(1), makeBar(2)])).toBe(true);
    expect(sameTimestamps([makeBar(1)], [makeBar(1), makeBar(2)])).toBe(false);
    expect(sameTimestamps([makeBar(1), makeBar(2)], [makeBar(1), makeBar(3)])).toBe(false);
  });
});

describe("isRealtimeContinuation", () => {
  it("accepts identical or prefix-extended series", () => {
    expect(isRealtimeContinuation([makeBar(1)], [makeBar(1)])).toBe(true);
    expect(isRealtimeContinuation([makeBar(1), makeBar(2)], [makeBar(1), makeBar(2), makeBar(3)])).toBe(true);
  });

  it("rejects length regressions and prefix mismatches", () => {
    expect(isRealtimeContinuation([makeBar(1), makeBar(2)], [makeBar(1)])).toBe(false);
    expect(isRealtimeContinuation([makeBar(1), makeBar(2)], [makeBar(1), makeBar(9)])).toBe(false);
    expect(isRealtimeContinuation([], [makeBar(1)])).toBe(false);
  });
});

describe("enqueueRealtimeBar", () => {
  it("applies every bar collected within a frame in order", () => {
    const scheduled = { current: null as FrameRequestCallback | null };
    const raf = vi.fn((callback: FrameRequestCallback) => {
      scheduled.current = callback;
      return 1;
    });
    vi.stubGlobal("requestAnimationFrame", raf);

    const pending = { current: [] as KLineData[] };
    const frame = { current: null as number | null };
    const listeners = { current: new Set<(bar: KLineData) => void>() };
    const applied: KLineData[] = [];
    listeners.current.add((bar) => applied.push(bar));
    const onApplied = vi.fn();

    enqueueRealtimeBar(
      makeBar(1),
      pending as MutableRefObject<KLineData[]>,
      frame as MutableRefObject<number | null>,
      listeners as MutableRefObject<Set<(bar: KLineData) => void>>,
      onApplied,
    );
    enqueueRealtimeBar(
      makeBar(2),
      pending as MutableRefObject<KLineData[]>,
      frame as MutableRefObject<number | null>,
      listeners as MutableRefObject<Set<(bar: KLineData) => void>>,
      onApplied,
    );

    expect(raf).toHaveBeenCalledTimes(1);
    scheduled.current?.(0);
    expect(applied).toEqual([makeBar(1), makeBar(2)]);
    expect(frame.current).toBeNull();
    expect(pending.current).toEqual([]);
    expect(onApplied).toHaveBeenCalledTimes(1);
  });
});

describe("calcSuperTrend", () => {
  function makeSeries(count: number, closeAt: (index: number) => number): KLineData[] {
    return Array.from({ length: count }, (_, index) => {
      const close = closeAt(index);
      const open = index === 0 ? close : closeAt(index - 1);
      return {
        timestamp: BASE + index * MINUTE,
        open,
        high: close + 1,
        low: close - 1,
        close,
        volume: 10,
      };
    });
  }

  it("seeds finite values from the first computable bar and never emits NaN", () => {
    const data = makeSeries(60, (index) => 100 + index);
    const result = calcSuperTrend(data, [10, 3]);
    expect(result).toHaveLength(60);
    expect(result.slice(0, 10).every((row) => row.supertrend === undefined)).toBe(true);
    expect(Number.isFinite(result[10]?.supertrend)).toBe(true);
    expect(result.every((row) => row.supertrend === undefined || Number.isFinite(row.supertrend))).toBe(true);
  });

  it("flips from the lower band to the upper band after a crash", () => {
    const data = makeSeries(120, (index) => (index < 60 ? 100 + index : 60));
    const result = calcSuperTrend(data, [10, 3]);
    // 上升段：trend=1，输出 finalLower，位于 close 下方。
    for (let index = 11; index < 60; index += 1) {
      const value = result[index]?.supertrend;
      if (value !== undefined) expect(value).toBeLessThan(data[index]!.close);
    }
    // 急跌后：close 下破 finalLower → trend=-1，输出 finalUpper，位于 close 上方。
    for (let index = 60; index < 90; index += 1) {
      const value = result[index]?.supertrend;
      if (value !== undefined) expect(value).toBeGreaterThan(data[index]!.close);
    }
  });
});

describe("indicator catalog defaults and labels", () => {
  it("aligns core analysis indicator defaults with the gateway calculation layer", () => {
    expect(DEFAULT_INDICATOR_PARAMS.ma).toEqual([20, 60, 120]);
    expect(DEFAULT_INDICATOR_PARAMS.ema).toEqual([20, 50, 144, 169, 200]);
    expect(DEFAULT_INDICATOR_PARAMS.vwap).toEqual([20, 2]);
    expect(DEFAULT_INDICATOR_PARAMS.kc).toEqual([20, 1.5]);
    expect(DEFAULT_INDICATOR_PARAMS.dc).toEqual([20]);
    expect(DEFAULT_INDICATOR_PARAMS.stochRsi).toEqual([14, 14, 3, 3]);
    expect(DEFAULT_INDICATOR_PARAMS.mfi).toEqual([14]);
    expect(DEFAULT_INDICATOR_PARAMS.cvd).toEqual([20]);
    expect(DEFAULT_INDICATOR_PARAMS.rsi).toEqual([14]);
    expect(DEFAULT_INDICATOR_PARAMS.atr).toEqual([14]);
    expect(DEFAULT_INDICATOR_PARAMS.ichimoku).toEqual([9, 26, 52]);
    expect(DEFAULT_INDICATOR_PARAMS.superTrend).toEqual([10, 3]);
    expect(DEFAULT_INDICATOR_PARAMS.pvt).toEqual([]);
  });

  it("computes 1x MACD histogram, ddof=0 Bollinger, Wilder ATR, and 26-bar displaced Ichimoku", () => {
    const bars = Array.from({ length: 85 }, (_, index) => ({
      timestamp: 1_700_000_000_000 + index * 60_000,
      open: 100 + index,
      high: 102 + index,
      low: 99 + index,
      close: 100 + index * 1.5 + (index % 3),
      volume: 10,
      quote_volume: null,
      trade_count: null,
      taker_buy_base_volume: null,
      taker_buy_quote_volume: null,
    }));
    const macd = calcMacd(bars, [12, 26, 9]);
    const lastMacd = macd.at(-1)!;
    expect(lastMacd.macd).toBeCloseTo(lastMacd.dif! - lastMacd.dea!, 10);

    const boll = calcBoll(bars.slice(0, 20), [20, 2]);
    const closes = bars.slice(0, 20).map((b) => b.close);
    const mean = closes.reduce((a, b) => a + b, 0) / 20;
    const popStd = Math.sqrt(closes.reduce((a, b) => a + (b - mean) ** 2, 0) / 20);
    expect(boll[19]?.mid).toBeCloseTo(mean, 10);
    expect(boll[19]?.up).toBeCloseTo(mean + 2 * popStd, 10);

    const atr = calcAtr(bars.slice(0, 20), [14]);
    expect(atr[12]?.atr).toBeUndefined();
    expect(Number.isFinite(atr[13]?.atr)).toBe(true);

    const ichi = calcIchimoku(bars, [9, 26, 52]);
    expect(ichi[51]?.senkouB).toBeUndefined();
    expect(ichi[77]?.senkouB).toBeCloseTo((bars[51]!.high + bars[0]!.low) / 2, 10);
  });

  it("shows the display label for the custom SuperTrend", () => {
    expect(instanceShortName({ id: "s", type: "superTrend", params: [10, 3] })).toBe("SuperTrend(10,3)");
    expect(makeIndicatorInstance("superTrend", "s")).toEqual({ id: "s", type: "superTrend", params: [10, 3] });
  });
});

describe("readIndicatorPreference", () => {
  beforeEach(() => resetUiPreferencesStore());
  afterEach(() => resetUiPreferencesStore());

  it("ignores the legacy string array and falls back to the default instance", () => {
    applyUiPreferencesSnapshot({ chart_indicators: ["volume", "ma", "ma", "rsi"] });
    const result = readIndicatorPreference();
    expect(result).toHaveLength(1);
    expect(result[0]?.type).toBe("volume");
  });

  it("falls back to a default volume instance for non-array values", () => {
    applyUiPreferencesSnapshot({ chart_indicators: "not-an-array" });
    const result = readIndicatorPreference();
    expect(result).toHaveLength(1);
    expect(result[0]?.type).toBe("volume");
  });

  it("preserves an explicit empty array when all indicators are cleared", () => {
    applyUiPreferencesSnapshot({ chart_indicators: [] });
    expect(readIndicatorPreference()).toEqual([]);
  });

  it("passes through the new instance format unchanged", () => {
    const stored = [{ id: "ma-1", type: "ma", params: [5, 20] }];
    applyUiPreferencesSnapshot({ chart_indicators: stored });
    expect(readIndicatorPreference()).toEqual(stored);
  });

  it("dedupes duplicate instance types from stored data", () => {
    const stored = [
      { id: "ma-1", type: "ma", params: [5, 20] },
      { id: "ma-2", type: "ma", params: [10, 30] },
      { id: "rsi-1", type: "rsi", params: [6] },
    ];
    applyUiPreferencesSnapshot({ chart_indicators: stored });
    expect(readIndicatorPreference()).toEqual([
      { id: "ma-1", type: "ma", params: [5, 20] },
      { id: "rsi-1", type: "rsi", params: [6] },
    ]);
  });

  it("keeps params at the supported bound and drops those above it", () => {
    // 上界不是审美：预热根数 = 3 × 参数最大值，而窗口预算 = 显示 400 + 预热 + 余量 400——
    // 一个 20000 的笔误会把预算撑到 6 万根以上。快照校验必须把越界参数挡在入口之外。
    applyUiPreferencesSnapshot({
      chart_indicators: [
        { id: "ma-1", type: "ma", params: [MAX_INDICATOR_PARAM] },
        { id: "rsi-1", type: "rsi", params: [MAX_INDICATOR_PARAM + 1] },
      ],
    });
    expect(readIndicatorPreference()).toEqual([{ id: "ma-1", type: "ma", params: [MAX_INDICATOR_PARAM] }]);
  });
});
