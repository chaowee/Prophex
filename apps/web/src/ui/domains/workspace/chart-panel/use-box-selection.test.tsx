import type { MessageFact } from "@/ui/lib/gateway-client";
import { factText } from "@/ui/testing/error-fact-assertions";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useRef, useState } from "react";
import { describe, expect, it, vi } from "vitest";
import type { Chart } from "klinecharts";

import { useBoxSelection } from "./use-box-selection";
import type { ChartAsset } from "./chart-types";

const chart = {
  convertToPixel: ((points: { timestamp?: number; value?: number } | Array<{ timestamp?: number; value?: number }>) => {
    const values = Array.isArray(points) ? points : [points];
    return values.map((point) => ({ x: point.timestamp, y: point.value }));
  }) as Chart["convertToPixel"],
};

const assets: ChartAsset[] = [
  {
    asset_id: "crossing-line",
    symbol: "BTCUSDT",
    kind: "trend_line",
    anchors: [
      { time: new Date(0).toISOString(), price: "0" },
      { time: new Date(100).toISOString(), price: "100" },
    ],
    style: {},
    visibility_mode: "all",
    visibility_timeframes: [],
    created_at: "2026-08-04T00:00:00Z",
    updated_at: "2026-08-04T00:00:00Z",
  },
];

const secondAsset: ChartAsset = {
  asset_id: "second-line",
  symbol: "BTCUSDT",
  kind: "trend_line",
  anchors: [
    { time: new Date(60).toISOString(), price: "20" },
    { time: new Date(80).toISOString(), price: "40" },
  ],
  style: {},
  visibility_mode: "all",
  visibility_timeframes: [],
  created_at: "2026-08-04T00:00:00Z",
  updated_at: "2026-08-04T00:00:00Z",
};

const viewportPoints = [
  {
    ts: "1970-01-01T00:00:00.000Z",
    time: 0,
    open: 1,
    high: 1,
    low: 1,
    close: 1,
    volume: 1,
    quote_volume: null,
    trade_count: null,
    taker_buy_base_volume: null,
    taker_buy_quote_volume: null,
  },
  {
    ts: "1970-01-01T00:00:00.100Z",
    time: 100,
    open: 1,
    high: 1,
    low: 1,
    close: 1,
    volume: 1,
    quote_volume: null,
    trade_count: null,
    taker_buy_base_volume: null,
    taker_buy_quote_volume: null,
  },
];

function SelectionHarness({ assetList = assets }: { assetList?: ChartAsset[] }) {
  const chartRef = useRef<Chart | null>(chart as Chart);
  const [selectedAssetIds, setSelectedAssetIds] = useState(new Set<string>());
  const updateSelection = (next: Set<string>) => setSelectedAssetIds(next);
  const selection = useBoxSelection({
    chartRef,
    layersHidden: false,
    assets: assetList,
    // 图层锚点时间为 0 与 100，落在该区间内才参与框选（视口过滤）。
    points: viewportPoints,
    selectedAssetIds,
    setNotice: vi.fn(),
    updateSelection,
    timeframe: "1h",
  });
  return (
    <div
      data-testid="selection-layer"
      onPointerDown={selection.onPointerDown}
      onPointerMove={selection.onPointerMove}
      onPointerUp={selection.onPointerUp}
    >
      {[...selectedAssetIds].join(",")}
    </div>
  );
}

function EmptySelectionHarness({
  onComplete,
  setNotice,
}: {
  onComplete: () => void;
  setNotice: (notice: MessageFact | null) => void;
}) {
  const selection = useBoxSelection({
    chartRef: useRef<Chart | null>(null),
    layersHidden: false,
    assets: [],
    points: [],
    selectedAssetIds: new Set(),
    onComplete,
    setNotice,
    updateSelection: () => undefined,
    timeframe: "1h",
  });
  return (
    <div
      data-testid="empty-selection-layer"
      onPointerDown={selection.onPointerDown}
      onPointerUp={selection.onPointerUp}
    />
  );
}

describe("useBoxSelection", () => {
  it("uses the release position when a captured drag has no final move event", async () => {
    render(<SelectionHarness />);
    const layer = screen.getByTestId("selection-layer");
    vi.spyOn(layer, "getBoundingClientRect").mockReturnValue({
      x: 0,
      y: 0,
      width: 200,
      height: 200,
      top: 0,
      right: 200,
      bottom: 200,
      left: 0,
      toJSON: () => ({}),
    });

    fireEvent(
      layer,
      new MouseEvent("pointerdown", {
        bubbles: true,
        button: 0,
        clientX: 40,
        clientY: 40,
      }),
    );
    fireEvent(
      layer,
      new MouseEvent("pointerup", {
        bubbles: true,
        button: 0,
        clientX: 60,
        clientY: 60,
      }),
    );

    await waitFor(() => expect(layer.textContent).toBe("crossing-line"));
  });

  it("cleans up and exits when the chart is not ready", async () => {
    const onComplete = vi.fn();
    const setNotice = vi.fn();
    render(<EmptySelectionHarness onComplete={onComplete} setNotice={setNotice} />);
    const layer = screen.getByTestId("empty-selection-layer");
    vi.spyOn(layer, "getBoundingClientRect").mockReturnValue({
      x: 0,
      y: 0,
      width: 200,
      height: 200,
      top: 0,
      right: 200,
      bottom: 200,
      left: 0,
      toJSON: () => ({}),
    });
    fireEvent(layer, new MouseEvent("pointerdown", { bubbles: true, button: 0, clientX: 10, clientY: 10 }));
    fireEvent(layer, new MouseEvent("pointerup", { bubbles: true, button: 0, clientX: 40, clientY: 40 }));
    await waitFor(() => expect(onComplete).toHaveBeenCalledTimes(1));
    // 通知槽存键事实：断言看组装出的句子（语言切换后同一事实换面）。
    expect(factText(setNotice.mock.calls.at(-1)?.[0])).toBe("当前图表不可用，未选中图层。");
  });

  it("appends to the existing selection when Shift is held", async () => {
    render(<SelectionHarness assetList={[assets[0]!, secondAsset]} />);
    const layer = screen.getByTestId("selection-layer");
    vi.spyOn(layer, "getBoundingClientRect").mockReturnValue({
      x: 0,
      y: 0,
      width: 200,
      height: 200,
      top: 0,
      right: 200,
      bottom: 200,
      left: 0,
      toJSON: () => ({}),
    });

    // 第一次框选左上角 → 命中穿过 (0,0) 的 crossing-line
    fireEvent(layer, new MouseEvent("pointerdown", { bubbles: true, button: 0, clientX: 10, clientY: 10 }));
    fireEvent(layer, new MouseEvent("pointerup", { bubbles: true, button: 0, clientX: 30, clientY: 30 }));
    await waitFor(() => expect(layer.textContent).toBe("crossing-line"));

    // Shift 追加：框选 (60,20)-(80,40) 区域 → 命中 second-line，且保留原选择
    fireEvent(
      layer,
      new MouseEvent("pointerdown", { bubbles: true, button: 0, clientX: 50, clientY: 15, shiftKey: true }),
    );
    fireEvent(
      layer,
      new MouseEvent("pointerup", { bubbles: true, button: 0, clientX: 90, clientY: 45, shiftKey: true }),
    );
    await waitFor(() => expect(layer.textContent).toBe("crossing-line,second-line"));
  });
});
