import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("klinecharts", async () => {
  const { klinechartsModule } = await import("./chart-panel-test-harness");
  return klinechartsModule();
});

import { ChartPanel } from "./ChartPanel";
import {
  chart,
  chartAsset,
  data,
  latestOverlayHandler,
  overlayHandler,
  reportSuggestion,
  setupChartPanelTest,
} from "./chart-panel-test-harness";

describe("ChartPanel assets and suggestions", () => {
  setupChartPanelTest();

  it("no longer opens a canvas menu on a report suggestion preview ", async () => {
    // 画布上的建议菜单已退役（组级动作只在右栏）：点这条预览不再开菜单、也不再派发任何动作。
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} suggestions={[reportSuggestion]} />);
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    expect(chart.state.overlays.has("suggestion:report-1:condition-1")).toBe(true);

    // "点了什么都不发"就长这样：预览 overlay 上没有 `onClick` 可点，那个菜单 group 也不存在。
    expect(() => overlayHandler("suggestion:report-1:condition-1", "onClick")).toThrow(/onClick' handler/);
    expect(screen.queryByRole("group", { name: "报告建议操作" })).toBeNull();
  });

  it("commits a dragged layer once at release with the final anchors", async () => {
    const onCommitMove = vi.fn();
    render(
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} onCommitMove={onCommitMove} />,
    );
    await waitFor(() => expect(chart.state.overlays.get("obj-1")).toBeTruthy());
    const overlayAt = (price: number) =>
      ({ points: [{ timestamp: Date.parse("2026-07-19T00:00:00Z"), value: price }] }) as never;

    act(() => overlayHandler("obj-1", "onPressedMoveStart")({ overlay: overlayAt(100) }));
    act(() => overlayHandler("obj-1", "onPressedMoving")({ overlay: overlayAt(101) }));
    act(() => overlayHandler("obj-1", "onPressedMoving")({ overlay: overlayAt(102) }));
    act(() => overlayHandler("obj-1", "onPressedMoveEnd")({ overlay: overlayAt(102) }));

    expect(onCommitMove).toHaveBeenCalledTimes(1);
    expect(onCommitMove).toHaveBeenCalledWith("obj-1", [{ time: "2026-07-19T00:00:00.000Z", price: "102" }]);
  });

  it("does not commit a layer that was only clicked", async () => {
    const onCommitMove = vi.fn();
    render(
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} onCommitMove={onCommitMove} />,
    );
    await waitFor(() => expect(chart.state.overlays.get("obj-1")).toBeTruthy());
    const overlay = { points: [{ timestamp: Date.parse("2026-07-19T00:00:00Z"), value: 100 }] } as never;

    act(() => overlayHandler("obj-1", "onPressedMoveStart")({ overlay }));
    act(() => overlayHandler("obj-1", "onPressedMoveEnd")({ overlay }));

    expect(onCommitMove).not.toHaveBeenCalled();
  });

  it("shows object actions for a selected hand-drawn layer", async () => {
    const onCreateAsset = vi.fn();
    const onUpdateAsset = vi.fn();
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        assets={[{ ...chartAsset, note: "等回踩到 100 再看。" }]}
        onCreateAsset={onCreateAsset}
        onUpdateAsset={onUpdateAsset}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    await act(async () => {
      overlayHandler("obj-1", "onSelected")();
    });
    expect(screen.getByRole("toolbar", { name: "已选图层操作" })).toBeTruthy();
    // 备注要读得到：内置 overlay 的种类没法把备注画在图上，至少选中时看得见。
    expect(screen.getByTestId("object-note").textContent).toBe("等回踩到 100 再看。");
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "锁定图层" }));
    });
    expect(onUpdateAsset).toHaveBeenCalledWith(expect.objectContaining({ style: { locked: true } }));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "复制图层" }));
    });
    // 复制交给调用方的是一份草稿。
    const draft = onCreateAsset.mock.calls[0]![0] as Record<string, unknown>;
    expect(draft).toMatchObject({ kind: "horizontal_line" });
  });

  it("keeps the tool bar silent while a layer saves and names the failure when it fails", async () => {
    // 用户要求删掉「已保存」「保存中」这两个状态字：它们是保存过程的回音，每落笔一次就占着工具条一行。
    // 留在工具条上的只有**实话**——失败、以及冲突后真实发生过的「已按服务器版本刷新」。
    const renderWith = (state: "saving" | "saved" | "error" | "conflict") => (
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        assets={[chartAsset]}
        assetSaveStates={{ "obj-1": state }}
      />
    );
    const { rerender } = render(renderWith("saving"));
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    act(() => overlayHandler("obj-1", "onSelected")());
    expect(screen.getByRole("toolbar", { name: "已选图层操作" })).toBeTruthy();

    expect(screen.queryByText("保存中")).toBeNull();
    rerender(renderWith("saved"));
    expect(screen.queryByText("已保存")).toBeNull();

    rerender(renderWith("error"));
    expect(screen.getByText("保存失败")).toBeTruthy();
    rerender(renderWith("conflict"));
    expect(screen.getByText("已按服务器版本刷新")).toBeTruthy();
  });

  it("blocks editing a locked layer from the floating toolbar until unlocked", async () => {
    const onUpdateAsset = vi.fn();
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        assets={[{ ...chartAsset, style: { locked: true } }]}
        onUpdateAsset={onUpdateAsset}
      />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    act(() => overlayHandler("obj-1", "onSelected")());
    expect(screen.queryByRole("button", { name: "重新定位图层" })).toBeNull();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "编辑图层" }));
    });
    expect(onUpdateAsset).not.toHaveBeenCalled();
    expect(screen.getByTestId("chart-feedback-primary").textContent).toContain("图层已锁定，请先解锁后编辑。");
  });

  it("deletes the selected layer via the command-bar button", async () => {
    const onDeleteAssets = vi.fn();
    render(
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} onDeleteAssets={onDeleteAssets} />,
    );
    await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
    act(() => latestOverlayHandler("onSelected")());
    const deleteButton = screen.getByRole("button", { name: "删除所选" });
    expect(deleteButton.hasAttribute("disabled")).toBe(false);
    fireEvent.click(deleteButton);
    expect(onDeleteAssets).toHaveBeenCalledWith(["obj-1"]);
  });

  it("clears the canvas after confirmation", async () => {
    const onDeleteAssets = vi.fn();
    render(
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} onDeleteAssets={onDeleteAssets} />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("layer-menu-trigger"));
    fireEvent.click(screen.getByRole("button", { name: "清空画布" }));
    const dialog = await screen.findByRole("dialog", { name: /清空画布/ });
    fireEvent.click(within(dialog).getByRole("button", { name: "清空" }));
    expect(onDeleteAssets).toHaveBeenCalledWith(["obj-1"]);
  });

  it("keeps layers when clear canvas is cancelled", async () => {
    const onDeleteAssets = vi.fn();
    render(
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} onDeleteAssets={onDeleteAssets} />,
    );
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("layer-menu-trigger"));
    fireEvent.click(screen.getByRole("button", { name: "清空画布" }));
    const dialog = await screen.findByRole("dialog", { name: /清空画布/ });
    fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
    expect(onDeleteAssets).not.toHaveBeenCalled();
  });

  it("does not delete anything when the canvas is already empty", async () => {
    const onDeleteAssets = vi.fn();
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} onDeleteAssets={onDeleteAssets} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    fireEvent.click(screen.getByTestId("layer-menu-trigger"));
    const clearButton = screen.getByRole("button", { name: "清空画布" });
    expect(clearButton.hasAttribute("disabled")).toBe(true);
    fireEvent.click(clearButton);
    expect(screen.queryByRole("dialog", { name: /清空画布/ })).toBeNull();
    expect(onDeleteAssets).not.toHaveBeenCalled();
  });

  it("removes a read-only suggestion overlay when the suggestion disappears", async () => {
    const suggestion = {
      report_id: "r1",
      suggestion_key: "entry",
      symbol: "BTCUSDT",
      report_version: "2026-08-15T00:00:00Z",
      kind: "entry" as const,
      side: "long" as const,
      object_kind: "horizontal_line" as const,
      anchors: [{ time: "2026-07-19T00:00:00Z", price: "100" }],
      style: {},
      note: null,
      raw_value: {},
      status: "pending" as const,
      created_at: "2026-08-15T00:00:00Z",
      updated_at: "2026-08-15T00:00:00Z",
    };
    const { rerender } = render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} suggestions={[suggestion]} />);
    await waitFor(() =>
      expect(chart.createOverlay).toHaveBeenCalledWith(expect.objectContaining({ id: "suggestion:r1:entry" })),
    );
    rerender(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} suggestions={[]} />);
    await waitFor(() => expect(chart.removeOverlay).toHaveBeenCalledWith({ id: "suggestion:r1:entry" }));
  });

  it("keeps non-blocking feedback outside the chart workarea flow", async () => {
    const { rerender } = render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} isLoadingLevels />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    const stage = screen.getByRole("application", { name: /BTCUSDT 1h/ });
    const workarea = screen.getByTestId("chart-panel__workarea");

    // 反馈层必须是 workarea **之外**的浮层：不得挂在 workarea 子树里（不参与其文档流，也不会撑高它）。
    expect(workarea.querySelector('[data-testid="chart-feedback-layer"]')).toBeNull();
    expect(workarea.querySelector('[data-testid="chart-feedback-primary"]')).toBeNull();
    expect(screen.getByTestId("chart-feedback-layer")).not.toBeNull();

    rerender(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} saveError={{ kind: "key", zh: "Save failed" }} />);
    expect(screen.getByRole("application", { name: /BTCUSDT 1h/ })).toBe(stage);
    expect(screen.getByTestId("chart-feedback-primary").textContent).toContain("Save failed");
  });
});
