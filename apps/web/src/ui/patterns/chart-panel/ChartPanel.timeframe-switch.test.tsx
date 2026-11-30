import { act, render, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("klinecharts", async () => {
  const { klinechartsModule } = await import("./chart-panel-test-harness");
  return klinechartsModule();
});

import { ChartPanel } from "./ChartPanel";
import { chart, data, fireChartAction, setupChartPanelTest } from "./chart-panel-test-harness";

/** 一屏行情点（`ChartPanel` 的 `data` 收的是行情层形状，面板自己转成引擎形状）。 */
const bars = (timestamps: string[]) =>
  timestamps.map((ts) => ({ ts, open: "100", high: "102", low: "99", close: "101", volume: "10" }));

/** 引擎自己的列表：它那边的每根是 `{ timestamp }`，锚点就是从这里取的。 */
const engineBars = (timestamps: string[]) => timestamps.map((ts) => ({ timestamp: Date.parse(ts) }));

const NEXT = bars(["2026-07-20T00:00:00Z", "2026-07-20T04:00:00Z"]);

const clearViewportCalls = () => {
  chart.resetData.mockClear();
  chart.scrollToRealTime.mockClear();
  chart.scrollToTimestamp.mockClear();
  chart.scrollToDataIndex.mockClear();
};

/**
 * 换周期 / 换交易对之后，视口必须**停在最新那根**上——TV 的手感就是"切完就站在当下"。
 *
 * 这条是 2026-09-25 修出来的：两类"数据被换掉"的场合共用一条重建路径，
 * 都以"锚点还原"收场；而换周期时引擎里还没有新数据、锚点取不到，于是视口落在那屏的**最左**，
 * 再被引擎当成"用户在最旧那端"自动往回取数，最后连跟随态都被翻成 false（读数变「跟随已暂停」）。
 */
describe("ChartPanel timeframe switch", () => {
  setupChartPanelTest();

  it("lands on the latest bar when the new timeframe's first data arrives", async () => {
    const { rerender } = render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    // 线上时序：切换后先落一屏**空**数据（`setChart(null)` 先到），新一屏随后才到。
    rerender(<ChartPanel symbol="BTCUSDT" timeframe="4h" data={[]} />);
    clearViewportCalls();

    rerender(<ChartPanel symbol="BTCUSDT" timeframe="4h" data={NEXT} />);

    await waitFor(() => expect(chart.scrollToRealTime).toHaveBeenCalled());
    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
  });

  it("lands on the latest bar when the symbol changes too (same rule, no separate path)", async () => {
    const { rerender } = render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    rerender(<ChartPanel symbol="ETHUSDT" timeframe="1h" data={[]} />);
    clearViewportCalls();

    rerender(<ChartPanel symbol="ETHUSDT" timeframe="1h" data={NEXT} />);

    await waitFor(() => expect(chart.scrollToRealTime).toHaveBeenCalled());
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
  });

  it("still restores the anchor when the same context's window is rebuilt", async () => {
    const { rerender } = render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    // 引擎自己的列表：可视区间索引属于它，锚点也从它取（这正是 / 要保住的行为）。
    // 浏览态（视口不在最右）下重建，锚取可视**右端**那一根：`scrollToDataIndex`
    // 的引擎语义是"贴到右缘"，右端锚 + 原宽度 = 视口逐根复原；左端锚会把视口整体左移约一屏。
    const engine = engineBars(["2026-07-19T00:00:00Z", "2026-07-19T01:00:00Z", "2026-07-19T02:00:00Z"]);
    chart.getDataList.mockReturnValue(engine);
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 2, realFrom: 0, realTo: 2 });
    act(() => fireChartAction("onScroll"));
    clearViewportCalls();

    // 同一上下文里整窗被换掉（预算超窗摊销 / 重取那一屏）：**不搬视口**。
    // 新窗口里必须还找得到锚（2026-07-19T01:00:00Z 在第 0 根），否则走显式回落。
    rerender(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={bars(["2026-07-19T01:00:00Z", "2026-07-19T02:00:00Z", "2026-07-19T03:00:00Z"])}
      />,
    );

    await waitFor(() => expect(chart.scrollToDataIndex).toHaveBeenCalledWith(0));
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
  });

  it("stays put when a rebuild lands while following the live edge", async () => {
    const { rerender } = render(<ChartPanel symbol="BTCUSDT" timeframe="1h" data={data} />);
    await waitFor(() => expect(chart.setDataLoader).toHaveBeenCalled());

    // 跟随态（可视右端贴住末端）：重建时不发滚动调用，由运行时显式恢复当前留白。
    chart.getDataList.mockReturnValue(engineBars(["2026-07-19T00:00:00Z", "2026-07-19T01:00:00Z"]));
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 2, realFrom: 0, realTo: 2 });
    act(() => fireChartAction("onScroll"));
    clearViewportCalls();

    rerender(
      <ChartPanel
        symbol="BTCUSDT"
        timeframe="1h"
        data={bars(["2026-07-19T01:00:00Z", "2026-07-19T02:00:00Z", "2026-07-19T03:00:00Z"])}
      />,
    );

    await waitFor(() => expect(chart.resetData).toHaveBeenCalled());
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
    expect(chart.scrollToDataIndex).not.toHaveBeenCalled();
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
  });
});
