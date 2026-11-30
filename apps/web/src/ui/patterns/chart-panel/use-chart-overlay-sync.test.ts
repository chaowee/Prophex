import { describe, expect, it } from "vitest";

import { isSuggestionPreviewVisible } from "./use-chart-overlay-sync";
import {
  createChartStub,
  point,
  renderOverlaySync,
  selectedPlanTrio,
  suggestion,
} from "./use-chart-overlay-sync.test-helpers";
import type { ChartAsset, ReportChartSuggestion } from "./chart-types";

describe("report suggestion preview visibility", () => {
  it("keeps a pending suggestion visible and takes an ignored one off the canvas", () => {
    expect(isSuggestionPreviewVisible(suggestion("pending"))).toBe(true);
    expect(isSuggestionPreviewVisible(suggestion("ignored"))).toBe(false);
  });
});

describe("suggestion preview overlay idempotence", () => {
  it("does not re-override an unchanged preview and overrides only the one that changed", () => {
    const stub = createChartStub();
    const { rerender } = renderOverlaySync(stub, {
      layersHidden: false,
      points: [point],
      suggestions: [suggestion("pending")],
    });

    expect(stub.createOverlay).toHaveBeenCalledTimes(1);
    expect(stub.overrideOverlay).not.toHaveBeenCalled();

    // 实时推送：points 与 suggestions 都是新数组、内容相同——effect 会重跑。
    rerender({
      layersHidden: false,
      points: [{ ...point, close: 101, high: 102 }],
      suggestions: [{ ...suggestion("pending") }],
    });

    expect(stub.createOverlay).toHaveBeenCalledTimes(1);
    expect(stub.overrideOverlay).not.toHaveBeenCalled();

    // 内容真的变了（备注改写）：只覆写这一条，且带上新内容。
    rerender({
      layersHidden: false,
      points: [{ ...point, close: 102 }],
      suggestions: [{ ...suggestion("pending"), note: "价格回到观察区再看。" }],
    });

    expect(stub.createOverlay).toHaveBeenCalledTimes(1);
    expect(stub.overrideOverlay).toHaveBeenCalledTimes(1);
    expect(stub.overlays.get("suggestion:report-1:entry")?.extendData).toEqual({ note: "价格回到观察区再看。" });
  });

  it("merges a complete plan into one box instead of three lines", () => {
    const stub = createChartStub();
    const trio = [
      {
        ...suggestion("pending"),
        kind: "entry" as const,
        side: "long" as const,
        suggestion_key: "entry-1",
        raw_value: { price: "100" },
      },
      {
        ...suggestion("pending"),
        kind: "invalidation" as const,
        side: "long" as const,
        suggestion_key: "invalidation-1",
        raw_value: { price: "95" },
      },
      {
        ...suggestion("pending"),
        kind: "target" as const,
        side: "long" as const,
        suggestion_key: "target-1",
        raw_value: { price: "110" },
      },
    ];
    renderOverlaySync(stub, {
      layersHidden: false,
      points: [point],
      suggestions: trio,
    });

    const ids = [...stub.overlays.keys()];
    expect(ids).toEqual(["plan-box:report-1:long"]);
    const box = stub.overlays.get("plan-box:report-1:long") as { points?: unknown[]; name?: string; lock?: boolean };
    expect(box.name).toBe("prophexPlanBox");
    expect(box.lock).toBe(true);
    expect(box.points).toEqual([
      { timestamp: Date.parse("2026-08-06T00:00:00Z"), value: 100 },
      { timestamp: Date.parse("2026-08-06T00:00:00Z"), value: 110 },
      { timestamp: Date.parse("2026-08-06T00:00:00Z"), value: 95 },
    ]);
  });

  it("keeps the three lines when a conditional side suppresses box synthesis", () => {
    const stub = createChartStub();
    const trio = [
      {
        ...suggestion("pending"),
        kind: "entry" as const,
        side: "long" as const,
        suggestion_key: "entry-1",
        raw_value: { price: "100" },
      },
      {
        ...suggestion("pending"),
        kind: "invalidation" as const,
        side: "long" as const,
        suggestion_key: "invalidation-1",
        raw_value: { price: "95" },
      },
      {
        ...suggestion("pending"),
        kind: "target" as const,
        side: "long" as const,
        suggestion_key: "target-1",
        raw_value: { price: "110" },
      },
    ];
    renderOverlaySync(stub, {
      layersHidden: false,
      points: [point],
      suggestions: trio,
      planBoxSuppression: { reportId: "report-1", side: "long" },
    });

    expect([...stub.overlays.keys()].sort()).toEqual([
      "suggestion:report-1:entry-1",
      "suggestion:report-1:invalidation-1",
      "suggestion:report-1:target-1",
    ]);
  });

  it("draws one box per side when a report holds two complete plans ", () => {
    const stub = createChartStub();
    const plans = [
      {
        ...suggestion("pending"),
        kind: "entry" as const,
        side: "long" as const,
        suggestion_key: "long-entry",
        raw_value: { price: "100" },
      },
      {
        ...suggestion("pending"),
        kind: "invalidation" as const,
        side: "long" as const,
        suggestion_key: "long-invalidation",
        raw_value: { price: "95" },
      },
      {
        ...suggestion("pending"),
        kind: "target" as const,
        side: "long" as const,
        suggestion_key: "long-target",
        raw_value: { price: "110" },
      },
      {
        ...suggestion("pending"),
        kind: "entry" as const,
        side: "short" as const,
        suggestion_key: "short-entry",
        raw_value: { price: "104" },
      },
      {
        ...suggestion("pending"),
        kind: "invalidation" as const,
        side: "short" as const,
        suggestion_key: "short-invalidation",
        raw_value: { price: "108" },
      },
      {
        ...suggestion("pending"),
        kind: "target" as const,
        side: "short" as const,
        suggestion_key: "short-target",
        raw_value: { price: "90" },
      },
    ];
    renderOverlaySync(stub, {
      layersHidden: false,
      points: [point],
      suggestions: plans,
    });

    expect([...stub.overlays.keys()].sort()).toEqual(["plan-box:report-1:long", "plan-box:report-1:short"]);
    const long = stub.overlays.get("plan-box:report-1:long") as { points?: { value: number }[] };
    const short = stub.overlays.get("plan-box:report-1:short") as { points?: { value: number }[] };
    expect(long.points?.map((item) => item.value)).toEqual([100, 110, 95]);
    expect(short.points?.map((item) => item.value)).toEqual([104, 90, 108]);
    // 三条各自不再画线：框与线同时出现等于同一件事在图上说了两遍。
    expect([...stub.overlays.keys()].filter((id) => id.startsWith("suggestion:"))).toEqual([]);
  });

  it("falls back to the three lines when one of the three is missing", () => {
    // 缺一条就不画框、也不猜一个价位：那时退回既有行为（三条横线里现存的那两条）。
    const stub = createChartStub();
    const pair = [
      {
        ...suggestion("pending"),
        kind: "entry" as const,
        side: "long" as const,
        suggestion_key: "entry-1",
        raw_value: { price: "100" },
      },
      {
        ...suggestion("pending"),
        kind: "target" as const,
        side: "long" as const,
        suggestion_key: "target-1",
        raw_value: { price: "110" },
      },
    ];
    renderOverlaySync(stub, {
      layersHidden: false,
      points: [point],
      suggestions: pair,
    });

    expect([...stub.overlays.keys()].sort()).toEqual(["suggestion:report-1:entry-1", "suggestion:report-1:target-1"]);
  });

  it("keeps an unsided entry as a plain line: 没有方向的入场配不出一个方案", () => {
    // side=none（旧报告、或只有一组价位的报告）不合成框：分区与方案框都要按方向归边，
    // 没有方向就没有「那一组」可画。
    const stub = createChartStub();
    const trio = [
      { ...suggestion("pending"), kind: "entry" as const, suggestion_key: "entry-1", raw_value: { price: "100" } },
      {
        ...suggestion("pending"),
        kind: "invalidation" as const,
        suggestion_key: "invalidation-1",
        raw_value: { price: "95" },
      },
      { ...suggestion("pending"), kind: "target" as const, suggestion_key: "target-1", raw_value: { price: "110" } },
    ];
    renderOverlaySync(stub, {
      layersHidden: false,
      points: [point],
      suggestions: trio,
    });

    expect([...stub.overlays.keys()].sort()).toEqual([
      "suggestion:report-1:entry-1",
      "suggestion:report-1:invalidation-1",
      "suggestion:report-1:target-1",
    ]);
  });

  it("forgets a hidden preview signature so the overlay is recreated on the way back", () => {
    const stub = createChartStub();
    const { rerender } = renderOverlaySync(stub, {
      layersHidden: false,
      points: [point],
      suggestions: [suggestion("pending")],
    });
    expect(stub.createOverlay).toHaveBeenCalledTimes(1);

    rerender({
      layersHidden: true,
      points: [point],
      suggestions: [suggestion("pending")],
    });
    expect(stub.removeOverlay).toHaveBeenCalledWith({ id: "suggestion:report-1:entry" });
    expect(stub.overlays.size).toBe(0);

    rerender({
      layersHidden: false,
      points: [point],
      suggestions: [suggestion("pending")],
    });
    expect(stub.createOverlay).toHaveBeenCalledTimes(2);
    expect(stub.overlays.has("suggestion:report-1:entry")).toBe(true);
  });

  it("leaves a report suggestion preview unbound to clicks ", () => {
    const stub = createChartStub();
    renderOverlaySync(stub, {
      layersHidden: false,
      points: [point],
      suggestions: [suggestion("pending")],
    });

    const preview = stub.overlays.get("suggestion:report-1:entry");
    expect(preview).toBeDefined();
    expect(preview?.onClick).toBeUndefined();
  });

  it("clears the selected-plan box with 隐藏图层 too ", () => {
    const stub = createChartStub();
    const planBox = selectedPlanTrio();
    const { rerender } = renderOverlaySync(stub, {
      layersHidden: false,
      points: [point],
      suggestions: [],
      planBoxSuggestions: planBox,
    });
    expect(stub.overlays.has("plan-box:report-1:long")).toBe(true);

    rerender({ layersHidden: true, points: [point], suggestions: [], planBoxSuggestions: planBox });
    expect(stub.overlays.size).toBe(0);
  });

  it("suppresses only the trio lines on the selected-plan side; observation and condition stay", () => {
    const stub = createChartStub();
    const planBox = selectedPlanTrio();
    const modelRows: ReportChartSuggestion[] = [
      {
        ...suggestion("pending"),
        side: "long" as const,
        kind: "entry" as const,
        suggestion_key: "long-entry",
        raw_value: { price: "100" },
      },
      {
        ...suggestion("pending"),
        side: "long" as const,
        kind: "invalidation" as const,
        suggestion_key: "long-invalidation",
        raw_value: { price: "95" },
      },
      {
        ...suggestion("pending"),
        side: "long" as const,
        kind: "target" as const,
        suggestion_key: "long-target",
        raw_value: { price: "110" },
      },
      {
        ...suggestion("pending"),
        side: "long" as const,
        kind: "observation_zone" as const,
        suggestion_key: "long-zone",
        raw_value: { range_low: "99", range_high: "101" },
      },
      {
        ...suggestion("pending"),
        side: "long" as const,
        kind: "condition" as const,
        suggestion_key: "long-condition",
        raw_value: { price: "100", text: "收盘站上 100 再看" },
      },
    ];
    renderOverlaySync(stub, {
      layersHidden: false,
      points: [point],
      suggestions: modelRows,
      planBoxSuggestions: planBox,
    });

    expect([...stub.overlays.keys()].sort()).toEqual([
      "plan-box:report-1:long",
      "suggestion:report-1:long-condition",
      "suggestion:report-1:long-zone",
    ]);
  });

  it("renders canonical selected-plan horizontal lines and suppresses same-side raw suggestions when finer timeframe starts after report timestamp", () => {
    const stub = createChartStub();
    const planBox = selectedPlanTrio();
    const finerWindowPoint = {
      ...point,
      ts: "2026-08-10T00:00:00Z",
      time: Date.parse("2026-08-10T00:00:00Z"),
    };
    const rawLlmTrio: ReportChartSuggestion[] = [
      {
        ...suggestion("pending"),
        side: "long" as const,
        kind: "entry" as const,
        suggestion_key: "llm-long-entry",
        raw_value: { price: "99" },
      },
      {
        ...suggestion("pending"),
        side: "long" as const,
        kind: "invalidation" as const,
        suggestion_key: "llm-long-stop",
        raw_value: { price: "94" },
      },
      {
        ...suggestion("pending"),
        side: "long" as const,
        kind: "target" as const,
        suggestion_key: "llm-long-target",
        raw_value: { price: "108" },
      },
    ];

    renderOverlaySync(stub, {
      layersHidden: false,
      points: [finerWindowPoint],
      suggestions: rawLlmTrio,
      planBoxSuggestions: planBox,
    });

    expect(stub.overlays.has("plan-box:report-1:long")).toBe(false);
    expect([...stub.overlays.keys()].sort()).toEqual(
      planBox.map((item) => `suggestion:${item.report_id}:${item.suggestion_key}`).sort(),
    );
  });
});

describe("asset overlays while a gesture is in flight", () => {
  const asset: ChartAsset = {
    asset_id: "obj-1",
    symbol: "BTCUSDT",
    kind: "horizontal_line",
    anchors: [{ time: "2026-08-06T00:00:00Z", price: "100" }],
    style: {},
    note: null,
    visibility_mode: "all",
    visibility_timeframes: [],
    created_at: "2026-08-06T00:00:00Z",
    updated_at: "2026-08-06T00:00:00Z",
  };

  it("leaves the pressed asset alone mid-drag, then applies the model change on release", () => {
    // 手势期间模型若被别的响应改过，不能用旧锚点 override 正在被拖的图层；
    // 松手后的 gestureVersion 再补一次同步，把这段时间到达的模型变化应用上。
    const stub = createChartStub();
    const moved: ChartAsset = {
      ...asset,
      anchors: [{ time: "2026-08-06T00:00:00Z", price: "101" }],
    };
    const { rerender, pressedAssetIdRef } = renderOverlaySync(stub, {
      layersHidden: false,
      points: [point],
      suggestions: [],
      assets: [asset],
    });
    expect(stub.createOverlay).toHaveBeenCalledTimes(1);

    pressedAssetIdRef.current = asset.asset_id;
    rerender({ layersHidden: false, points: [point], suggestions: [], assets: [moved] });
    expect(stub.overrideOverlay).not.toHaveBeenCalled();

    pressedAssetIdRef.current = null;
    rerender({
      layersHidden: false,
      points: [point],
      suggestions: [],
      assets: [moved],
      gestureVersion: 1,
    });
    expect(stub.overrideOverlay).toHaveBeenCalledTimes(1);
    expect(stub.overlays.get(asset.asset_id)).toMatchObject({ id: asset.asset_id });
  });
});
