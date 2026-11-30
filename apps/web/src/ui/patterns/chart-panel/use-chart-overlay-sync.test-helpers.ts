import { renderHook } from "@testing-library/react";
import { vi } from "vitest";

import type { ChartAsset, ParsedChartPoint, ReportChartSuggestion } from "./chart-types";
import { useChartOverlaySync } from "./use-chart-overlay-sync";

export function suggestion(status: ReportChartSuggestion["status"]): ReportChartSuggestion {
  return {
    report_id: "report-1",
    suggestion_key: "entry",
    symbol: "BTCUSDT",
    report_version: "1",
    kind: "entry",
    side: "none",
    object_kind: "horizontal_line",
    anchors: [{ time: "2026-08-06T00:00:00Z", price: "100" }],
    style: {},
    note: null,
    raw_value: {},
    status,
    created_at: "2026-08-06T00:00:00Z",
    updated_at: "2026-08-06T00:00:00Z",
  };
}

export const point: ParsedChartPoint = {
  ts: "2026-08-06T00:00:00Z",
  time: Date.parse("2026-08-06T00:00:00Z"),
  open: 100,
  high: 101,
  low: 99,
  close: 100,
  volume: 1,
};

type PreviewOverlay = { id?: string; extendData?: { note?: string }; onClick?: () => void };

/** 只实现预览段用到的四个方法；`overlays` 就是"图上现在有什么"。 */
export function createChartStub() {
  const overlays = new Map<string, PreviewOverlay>();
  const createOverlay = vi.fn((config: PreviewOverlay) => {
    overlays.set(config.id!, config);
  });
  const overrideOverlay = vi.fn((config: PreviewOverlay) => {
    overlays.set(config.id!, config);
  });
  const removeOverlay = vi.fn(({ id }: { id: string }) => {
    overlays.delete(id);
  });
  const getOverlays = vi.fn((filter?: { id?: string }) => {
    if (filter?.id === undefined) return [...overlays.values()];
    const found = overlays.get(filter.id);
    return found ? [found] : [];
  });
  return {
    chart: { createOverlay, getOverlays, overrideOverlay, removeOverlay },
    createOverlay,
    getOverlays,
    overlays,
    overrideOverlay,
    removeOverlay,
  };
}

export type SyncProps = {
  layersHidden: boolean;
  points: ParsedChartPoint[];
  suggestions: ReportChartSuggestion[];
  planBoxSuggestions?: ReportChartSuggestion[];
  planBoxSuppression?: { reportId: string; side: "long" | "short" } | null;
  assets?: ChartAsset[];
  gestureVersion?: number;
};

export function renderOverlaySync(stub: ReturnType<typeof createChartStub>, initial: SyncProps) {
  const chartRef = { current: stub.chart as never };
  const overlaySignaturesRef = { current: new Map<string, string>() };
  const pressedAssetIdRef = { current: null as string | null };
  const gestures = {
    begin: vi.fn(),
    move: vi.fn(),
    end: vi.fn(),
    pressedAssetIdRef,
  };
  const hook = renderHook(
    ({
      layersHidden,
      points,
      suggestions,
      planBoxSuggestions,
      planBoxSuppression,
      assets = [],
      gestureVersion = 0,
    }: SyncProps) =>
      useChartOverlaySync({
        chartRef,
        chartVersion: 1,
        gestures,
        gestureVersion,
        layersHidden,
        assets,
        overlaySignaturesRef,
        parsedData: points,
        updateSelection: vi.fn(),
        onAssetContextMenu: vi.fn(),
        onOverlayInteract: vi.fn(),
        suggestions,
        planBoxSuggestions,
        planBoxSuppression,
        timeframe: "1h",
      }),
    { initialProps: initial },
  );
  return { ...hook, pressedAssetIdRef, gestures };
}

export function selectedPlanTrio(side: "long" | "short" = "long", reportId = "report-1"): ReportChartSuggestion[] {
  return [
    {
      ...suggestion("pending"),
      report_id: reportId,
      side,
      kind: "entry" as const,
      suggestion_key: `plan_box:${reportId}:plan-1:entry`,
      raw_value: { price: "100" },
    },
    {
      ...suggestion("pending"),
      report_id: reportId,
      side,
      kind: "invalidation" as const,
      suggestion_key: `plan_box:${reportId}:plan-1:invalidation`,
      raw_value: { price: "95" },
    },
    {
      ...suggestion("pending"),
      report_id: reportId,
      side,
      kind: "target" as const,
      suggestion_key: `plan_box:${reportId}:plan-1:target`,
      raw_value: { price: "110" },
    },
  ];
}
