import { act, renderHook } from "@testing-library/react";
import type { Chart } from "klinecharts";
import { describe, expect, it, vi } from "vitest";

import type { ChartToolPreference, PendingAnnotation } from "./chart-types";
import { useDrawingTool } from "./use-drawing-tool";

type OverlayConfig = {
  name: string;
  onDrawStart: () => void;
  onDrawing: (event: { overlay: { currentStep: number } }) => void;
  onDrawEnd: (event: unknown) => void;
};

const point = (day: number, value: number) => ({
  timestamp: Date.parse(`2026-07-${String(day).padStart(2, "0")}T00:00:00.000Z`),
  value,
});

const pendingAnnotation: PendingAnnotation = {
  tool: "text",
  draft: {
    kind: "text",
    anchors: [],
    style: {},
    visibility_mode: "all",
    visibility_timeframes: [],
  },
  position: { x: 0, y: 0 },
};

function makeChartMock() {
  return {
    createOverlay: vi.fn<(config: OverlayConfig) => string>(() => "overlay-1"),
    removeOverlay: vi.fn(),
    convertToPixel: vi.fn(() => [{ x: 10, y: 20 }]),
  };
}

type HarnessOptions = {
  preferences?: ChartToolPreference[];
  pendingAnnotation?: PendingAnnotation | null;
  chart?: Chart | null;
};

function setup(overrides: HarnessOptions = {}) {
  const chartMock = makeChartMock();
  const chartRef: { current: Chart | null } =
    overrides.chart === undefined ? { current: chartMock as unknown as Chart } : { current: overrides.chart };
  const spies = {
    onCreateAsset: vi.fn(),
    onSavePreference: vi.fn(),
    setSelectionMode: vi.fn(),
    setSelectionBox: vi.fn(),
    setLockedSkipMessage: vi.fn(),
    setPendingAnnotation: vi.fn(),
    setAnnotationDiscardRequest: vi.fn(),
  };
  const props = {
    chartRef,
    preferences: overrides.preferences ?? [],
    pendingAnnotation: overrides.pendingAnnotation ?? null,
    annotationTriggerRef: { current: null as HTMLElement | null },
    ...spies,
  };
  const view = renderHook((current: typeof props) => useDrawingTool(current), {
    initialProps: props,
  });
  return { ...view, chartMock, spies };
}

describe("useDrawingTool", () => {
  it("creates an overlay for a drawing tool", () => {
    const { result, chartMock } = setup();

    act(() => result.current.createAsset("trend_line"));

    expect(chartMock.createOverlay).toHaveBeenCalledTimes(1);
    expect(result.current.activeTool).toBe("trend_line");
    expect(result.current.activeDrawingOverlayIdRef.current).toBe("overlay-1");
  });

  it("does not activate a tool whose overlay the chart refused to create", () => {
    const { result, chartMock, spies } = setup();
    chartMock.createOverlay.mockReturnValue(null as never);

    act(() => result.current.createAsset("trend_line"));

    // 激活了却没有可取消的东西 = 界面承诺它做不到的事（AGENTS §2）。
    expect(result.current.activeTool).toBeNull();
    expect(result.current.activeDrawingOverlayIdRef.current).toBeNull();
    expect(spies.setLockedSkipMessage).toHaveBeenCalledWith(expect.stringContaining("没能启动"));
  });

  it("cancels the active drawing when the same tool is clicked again", () => {
    const { result, chartMock } = setup();

    act(() => result.current.createAsset("trend_line"));
    act(() => result.current.createAsset("trend_line"));

    expect(chartMock.createOverlay).toHaveBeenCalledTimes(1);
    expect(chartMock.removeOverlay).toHaveBeenCalledWith({ id: "overlay-1" });
    expect(result.current.activeTool).toBeNull();
    expect(result.current.activeDrawingOverlayIdRef.current).toBeNull();
  });

  it("does nothing when no chart is attached", () => {
    const { result, chartMock } = setup({ chart: null });

    act(() => result.current.createAsset("trend_line"));

    expect(chartMock.createOverlay).not.toHaveBeenCalled();
    expect(result.current.activeTool).toBeNull();
  });

  it("asks to discard the pending annotation before starting a drawing tool", () => {
    const { result, chartMock, spies } = setup({ pendingAnnotation });

    act(() => result.current.createAsset("trend_line"));

    expect(spies.setAnnotationDiscardRequest).toHaveBeenCalledWith({ tool: "trend_line" });
    expect(chartMock.createOverlay).not.toHaveBeenCalled();
  });

  it("starts drawing after the pending annotation is discarded", () => {
    const { result, chartMock, spies } = setup({ pendingAnnotation });

    act(() => result.current.createAsset("trend_line"));
    act(() => result.current.confirmDiscardAnnotation("trend_line"));

    expect(spies.setAnnotationDiscardRequest).toHaveBeenLastCalledWith(null);
    expect(spies.setPendingAnnotation).toHaveBeenCalledWith(null);
    expect(chartMock.createOverlay).toHaveBeenCalledTimes(1);
    expect(result.current.activeTool).toBe("trend_line");
  });

  it("persists the draft when the drawing has enough anchors", () => {
    const { result, chartMock, spies } = setup();

    act(() => result.current.createAsset("trend_line"));
    const config = chartMock.createOverlay.mock.calls[0]![0]!;
    act(() =>
      config.onDrawEnd({
        overlay: { id: "overlay-1", points: [point(24, 100), point(25, 110)] },
        chart: chartMock,
      }),
    );

    expect(chartMock.removeOverlay).toHaveBeenCalledWith({ id: "overlay-1" });
    expect(spies.onCreateAsset).toHaveBeenCalledTimes(1);
    expect(spies.onCreateAsset).toHaveBeenCalledWith(
      expect.objectContaining({
        kind: "trend_line",
        anchors: [
          { time: "2026-07-24T00:00:00.000Z", price: "100" },
          { time: "2026-07-25T00:00:00.000Z", price: "110" },
        ],
      }),
    );
    expect(spies.onSavePreference).toHaveBeenCalledWith("trend_line", {});
    expect(spies.setLockedSkipMessage).not.toHaveBeenCalled();
  });

  it("skips persisting when the drawing has too few anchors", () => {
    const { result, chartMock, spies } = setup();

    act(() => result.current.createAsset("trend_line"));
    const config = chartMock.createOverlay.mock.calls[0]![0]!;
    act(() => config.onDrawEnd({ overlay: { id: "overlay-1", points: [] }, chart: chartMock }));

    expect(spies.setLockedSkipMessage).toHaveBeenCalledWith("绘制尚未完成，未保存图层。请重新绘制。");
    expect(spies.onCreateAsset).not.toHaveBeenCalled();
  });

  it("routes text and marker drawings to the annotation input", () => {
    const { result, chartMock, spies } = setup();

    act(() => result.current.createAsset("text"));
    const config = chartMock.createOverlay.mock.calls[0]![0]!;
    act(() => config.onDrawEnd({ overlay: { id: "overlay-1", points: [point(24, 100)] }, chart: chartMock }));

    expect(spies.setPendingAnnotation).toHaveBeenCalledWith(
      expect.objectContaining({ tool: "text", position: { x: 10, y: 20 } }),
    );
    expect(spies.onCreateAsset).not.toHaveBeenCalled();
  });

  it("tracks the drawing progress", () => {
    const { result, chartMock } = setup();

    act(() => result.current.createAsset("trend_line"));
    const config = chartMock.createOverlay.mock.calls[0]![0]!;

    act(() => config.onDrawStart());
    expect(result.current.drawingStep).toBe(1);

    act(() => config.onDrawing({ overlay: { currentStep: 2 } }));
    expect(result.current.drawingStep).toBe(2);
  });
});
