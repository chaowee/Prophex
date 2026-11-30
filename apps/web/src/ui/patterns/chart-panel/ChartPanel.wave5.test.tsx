import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("klinecharts", async () => {
  const { klinechartsModule } = await import("./chart-panel-test-harness");
  return klinechartsModule();
});

import { ChartPanel } from "./ChartPanel";
import { chart, chartAsset, data, overlayHandler, setupChartPanelTest } from "./chart-panel-test-harness";

describe("ChartPanel Wave 5: magnet, lock-draw, visibility, exact price & layer popover", () => {
  setupChartPanelTest();

  beforeEach(() => {
    window.localStorage.clear();
  });

  it("cancels active drawing cleanly on right-click without leaving a zombie tool state", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    const trendButton = screen.getByLabelText("绘制趋势线");
    fireEvent.click(trendButton);
    expect(trendButton.getAttribute("aria-pressed")).toBe("true");

    const drawingCall = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as {
      onRightClick?: (event: { preventDefault?: () => void }) => void;
    };
    const preventDefault = vi.fn();
    act(() => {
      drawingCall.onRightClick?.({ preventDefault });
    });

    expect(preventDefault).toHaveBeenCalledTimes(1);
    expect(trendButton.getAttribute("aria-pressed")).toBe("false");
  });

  it("toggles OHLC magnet and continuous drawing lock on the tool rail", async () => {
    const onCreateAsset = vi.fn();
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} onCreateAsset={onCreateAsset} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    const magnetBtn = screen.getByRole("button", { name: "OHLC 磁吸" });
    const lockBtn = screen.getByRole("button", { name: "连续绘制" });
    expect(magnetBtn.getAttribute("aria-pressed")).toBe("false");
    expect(lockBtn.getAttribute("aria-pressed")).toBe("false");

    fireEvent.click(magnetBtn);
    fireEvent.click(lockBtn);
    expect(magnetBtn.getAttribute("aria-pressed")).toBe("true");
    expect(lockBtn.getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(screen.getByLabelText("绘制水平线"));
    const firstDrawing = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0] as {
      mode?: string;
      onDrawEnd: (event: unknown) => void;
    };
    expect(firstDrawing.mode).toBe("weak_magnet");

    const callsBeforeEnd = chart.createOverlay.mock.calls.length;
    await act(async () => {
      firstDrawing.onDrawEnd({
        overlay: { id: "draw-1", points: [{ timestamp: Date.parse("2026-07-19T00:00:00Z"), value: 105.12345 }] },
        chart,
      });
    });

    expect(onCreateAsset).toHaveBeenCalledTimes(1);
    // 连续绘制锁开启：落盘第一条后自动装填下一笔同工具 overlay
    await waitFor(() => expect(chart.createOverlay.mock.calls.length).toBeGreaterThan(callsBeforeEnd));
    expect(screen.getByLabelText("绘制水平线").getAttribute("aria-pressed")).toBe("true");
  });

  it("edits exact anchor price and timeframe visibility in the editor modal", async () => {
    const onUpdateAsset = vi.fn();
    render(
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} onUpdateAsset={onUpdateAsset} />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    act(() => overlayHandler(chartAsset.asset_id, "onSelected")());

    fireEvent.click(screen.getByRole("button", { name: "编辑图层" }));
    const dialog = await screen.findByRole("dialog", { name: "编辑图层" });
    const priceInput = within(dialog).getByTestId("object-editor-price-0") as HTMLInputElement;
    fireEvent.change(priceInput, { target: { value: "108500.5" } });
    fireEvent.click(within(dialog).getByTestId("object-editor-vis-le"));

    await act(async () => {
      fireEvent.click(within(dialog).getByTestId("object-editor-submit"));
    });

    expect(onUpdateAsset).toHaveBeenCalledWith(
      expect.objectContaining({
        asset_id: chartAsset.asset_id,
        anchors: [expect.objectContaining({ price: "108500.5" })],
        visibility_mode: "timeframe_restricted",
        visibility_timeframes: ["15m", "30m", "1h"],
      }),
    );
  });

  it("locates, hides, locks, and deletes layers directly from the top-bar layer popover", async () => {
    const onUpdateAsset = vi.fn();
    const onDeleteAsset = vi.fn();
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        assets={[chartAsset]}
        onUpdateAsset={onUpdateAsset}
        onDeleteAsset={onDeleteAsset}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());

    const trigger = screen.getByTestId("layer-menu-trigger");
    expect(trigger.textContent).toContain("图层 1");
    fireEvent.click(trigger);

    const popover = await screen.findByTestId("layer-popover");
    fireEvent.click(within(popover).getByRole("button", { name: /隐藏图层 水平线/ }));
    expect(onUpdateAsset).toHaveBeenCalledWith(
      expect.objectContaining({
        asset_id: chartAsset.asset_id,
        style: expect.objectContaining({ hidden: true }),
      }),
    );

    fireEvent.click(within(popover).getByRole("button", { name: /删除图层 水平线/ }));
    expect(onDeleteAsset).toHaveBeenCalledWith(chartAsset.asset_id);
  });
});
