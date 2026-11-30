import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("klinecharts", async () => {
  const { klinechartsModule } = await import("./chart-panel-test-harness");
  return klinechartsModule();
});

import { ChartPanel } from "./ChartPanel";
import { chart, chartAsset, data, reportSuggestion, setupChartPanelTest } from "./chart-panel-test-harness";

describe("ChartPanel layers hidden", () => {
  setupChartPanelTest();

  beforeEach(() => {
    // 偏好是持久化的：不清理会让上一个用例的"隐藏"漏到下一个。
    window.localStorage.clear();
  });

  it("starts drawn, with the toggle reading its real state", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} />);
    await waitFor(() => expect(chart.state.overlays.has("obj-1")).toBe(true));

    const toggle = screen.getByRole("button", { name: "隐藏图层" });
    expect(toggle.getAttribute("aria-pressed")).toBe("false");
    // 看得见/一共两栏的图例随浮层退役（B′）：总数只在 title 里。
    expect(toggle.getAttribute("title")).toBe("共 1 个图层");
  });

  it("hides every layer and the unaccepted previews, then brings them back", async () => {
    // "清场"是隐藏的唯一语义：未保留的建议预览一起收掉，否则画布上还留着机器的结论。
    render(
      <ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} suggestions={[reportSuggestion]} />,
    );
    await waitFor(() => expect(chart.state.overlays.size).toBeGreaterThan(0));

    fireEvent.click(screen.getByRole("button", { name: "隐藏图层" }));

    expect(chart.state.overlays.size).toBe(0);
    const shown = screen.getByRole("button", { name: "显示图层" });
    expect(shown.getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(shown);

    await waitFor(() => expect(chart.state.overlays.size).toBeGreaterThan(0));
    expect(screen.getByRole("button", { name: "隐藏图层" })).toBeTruthy();
  });

  it("keeps the preference across remounts", async () => {
    const first = render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} />);
    await waitFor(() => expect(chart.state.overlays.has("obj-1")).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "隐藏图层" }));
    first.unmount();

    // 模拟新的一次挂载：图层表清空，偏好从 localStorage 回来。
    chart.state.overlays.clear();
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} assets={[chartAsset]} />);

    expect(screen.getByRole("button", { name: "显示图层" })).toBeTruthy();
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    expect(chart.state.overlays.size).toBe(0);
  });

  it("draws nothing while the chart has no bars yet", async () => {
    render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={[]} assets={[chartAsset]} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());
    expect(chart.state.overlays.size).toBe(0);
  });
});
