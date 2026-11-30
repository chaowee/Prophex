import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { rawDesignTokens } from "@/ui/tokens/raw";

vi.mock("klinecharts", async () => {
  const { klinechartsModule } = await import("./chart-panel-test-harness");
  return klinechartsModule();
});

import { ChartPanel } from "./ChartPanel";
import { chart, chartAsset, data, overlayHandler, setupChartPanelTest } from "./chart-panel-test-harness";

async function selectFirstAsset() {
  await waitFor(() => expect(chart.createOverlay).toHaveBeenCalled());
  act(() => overlayHandler(chartAsset.asset_id, "onSelected")());
}

describe("ChartPanel object editor", () => {
  setupChartPanelTest();

  beforeEach(() => {
    window.localStorage.clear();
  });

  it("edits an existing layer's note, colour and line type", async () => {
    const onUpdateAsset = vi.fn();
    const purple = rawDesignTokens.color.chart.indicatorLines[1];
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        assets={[{ ...chartAsset, note: "旧备注" }]}
        onUpdateAsset={onUpdateAsset}
      />,
    );
    await selectFirstAsset();

    fireEvent.click(screen.getByRole("button", { name: "编辑图层" }));
    const dialog = await screen.findByRole("dialog", { name: "编辑图层" });
    const note = within(dialog).getByTestId("object-editor-note") as HTMLTextAreaElement;
    expect(note.value).toBe("旧备注");
    // 备注是可编辑正文，不再套说明句的 11px/tertiary 类。
    expect(note.className).not.toContain("chart-object-editor__note");

    fireEvent.change(note, { target: { value: "判断会演化，备注要能改。" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "颜色 紫" }));
    fireEvent.click(within(dialog).getByTestId("object-editor-line-dashed"));
    await act(async () => {
      fireEvent.click(within(dialog).getByTestId("object-editor-submit"));
    });

    // 提交必须带上完整对象（后端 PATCH 是整体替换，缺字段会被静默重置）。
    expect(onUpdateAsset).toHaveBeenCalledWith(
      expect.objectContaining({
        asset_id: chartAsset.asset_id,
        note: "判断会演化，备注要能改。",
        style: expect.objectContaining({ color: purple, lineType: "dashed" }),
      }),
    );
  });

  it("clears the note when it is emptied", async () => {
    const onUpdateAsset = vi.fn();
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        assets={[{ ...chartAsset, note: "要删掉的备注" }]}
        onUpdateAsset={onUpdateAsset}
      />,
    );
    await selectFirstAsset();

    fireEvent.click(screen.getByRole("button", { name: "编辑图层" }));
    const dialog = await screen.findByRole("dialog", { name: "编辑图层" });
    fireEvent.change(within(dialog).getByTestId("object-editor-note"), { target: { value: "   " } });
    await act(async () => {
      fireEvent.click(within(dialog).getByTestId("object-editor-submit"));
    });

    expect(onUpdateAsset).toHaveBeenCalledWith(expect.objectContaining({ note: null }));
  });

  it("refuses to delete a locked layer and says why", async () => {
    const onDeleteAsset = vi.fn();
    render(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={data}
        assets={[{ ...chartAsset, style: { locked: true } }]}
        onDeleteAsset={onDeleteAsset}
      />,
    );
    await selectFirstAsset();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "删除图层" }));
    });

    expect(onDeleteAsset).not.toHaveBeenCalled();
    expect(screen.getByTestId("chart-feedback-primary").textContent).toContain("图层已锁定，请先解锁后删除。");
  });
});
