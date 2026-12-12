// 三态行情可用性门控、本地快照渲染与断线锁存行为。
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { formatErrorFact, type MessageFact } from "@/ui/lib/gateway-client";

import { WorkspacePage } from "./WorkspacePage";
import { createWorkspacePageWrapper as createTaskStatusWrapper } from "./workspace-page-test-wrapper";
import type { MarketChartResponse } from "./market-client";

const LOADED_BAR = { ts: "2026-07-23T09:00:00Z", open: "100", high: "101", low: "99", close: "100", volume: "1" };

const mocks = vi.hoisted(() => ({
  loadMarketChart: vi.fn(),
  loadMarketDetail: vi.fn(),
  loadReportDetail: vi.fn(),
  loadReports: vi.fn(),
  deleteReport: vi.fn().mockResolvedValue(undefined),
  loadSettings: vi.fn(),
  createTask: vi.fn(),
  loadActiveTask: vi.fn(),
  loadTask: vi.fn(),
  loadTaskEvents: vi.fn().mockResolvedValue([]),
  cancelTask: vi.fn(),
}));

vi.mock("@/ui/patterns/chart-panel", () => ({
  ChartPanel: ({
    symbol,
    data,
    marketAvailable,
    noticeMessage,
  }: {
    symbol: string;
    data: Array<{ close: string }>;
    marketAvailable?: boolean | null;
    noticeMessage?: MessageFact | null;
  }) => (
    <>
      <div data-market-available={String(marketAvailable)} data-testid="chart-data">
        {`${symbol}:${data[0]?.close ?? "--"}`}
      </div>
      {noticeMessage ? <span data-testid="chart-notice">{formatErrorFact(noticeMessage)}</span> : null}
    </>
  ),
}));

vi.mock("./market-client", () => ({
  loadMarketChart: mocks.loadMarketChart,
  loadMarketDetail: mocks.loadMarketDetail,
}));

vi.mock("./report-client", () => ({
  loadReportDetail: mocks.loadReportDetail,
  loadReports: mocks.loadReports,
  deleteReport: mocks.deleteReport,
}));

vi.mock("./task-client", () => ({
  cancelTask: mocks.cancelTask,
  createTask: mocks.createTask,
  loadActiveTask: mocks.loadActiveTask,
  loadTask: mocks.loadTask,
  loadTaskEvents: mocks.loadTaskEvents,
}));

vi.mock("../settings/settings-client", () => ({
  loadSettings: mocks.loadSettings,
}));

function setResolvedWorkspaceRequests(
  options: {
    points?: MarketChartResponse["points"];
    dataSource?: MarketChartResponse["data_source"];
    snapshotAt?: string | null;
  } = {},
) {
  mocks.loadMarketChart.mockResolvedValue({
    symbol: "BTCUSDT",
    timeframe: "1h",
    points: options.points ?? [],
    data_source: options.dataSource ?? "live",
    market_available: options.dataSource !== "cached",
    status_message: null,
    snapshot_at: options.snapshotAt ?? null,
    // 读数印的是 `refreshed_at`：夹具让它与 `snapshotAt` 同值，
    // 那些「最近快照 · 更新 HH:MM」的断言才仍指着同一个钟点。
    refreshed_at: options.snapshotAt ?? null,
  });
  mocks.loadMarketDetail.mockResolvedValue({
    symbol: "BTCUSDT",
    header: { title: "BTCUSDT", meta: "" },
    market: { price: "100", badges: [], levels: [] },
    data_source: "live",
    market_available: true,
    status_message: null,
    snapshot_at: null,
  });
  mocks.loadReportDetail.mockResolvedValue(null);
  mocks.loadReports.mockResolvedValue({ items: [], total: 0 });
  mocks.loadActiveTask.mockResolvedValue(null);
  mocks.loadSettings.mockResolvedValue({
    system: { language: "zh-CN" },
  });
}

describe("WorkspacePage canvas gate and snapshot states", () => {
  it("does not claim an outage before any diagnostics conclusion has arrived", async () => {
    setResolvedWorkspaceRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable={null} />, {
      wrapper: createTaskStatusWrapper(),
    });

    // null = 本轮没有诊断结论：不能把"还没查到"当成"行情不可用"。
    expect(await screen.findByText("正在确认行情源")).toBeTruthy();
    expect(screen.queryByText("实时行情暂不可用")).toBeNull();

    // 载荷落地之后回到正常的工具条 + 图表。
    expect(await screen.findByTestId("market-freshness")).toBeTruthy();
    expect(screen.getByTestId("chart-data")).toBeTruthy();
  });

  it("marks the readout as a snapshot when the payload is not live", async () => {
    const snapshotAt = "2026-09-17T09:00:00Z";
    setResolvedWorkspaceRequests({ points: [LOADED_BAR], dataSource: "cached", snapshotAt });

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable />, { wrapper: createTaskStatusWrapper() });

    const freshness = await screen.findByTestId("market-freshness");
    await waitFor(() => expect(freshness.textContent).toMatch(/^最近快照 · 更新 \d{2}:\d{2}:\d{2}$/));
    expect(screen.getByTestId("chart-data")).toBeTruthy();
  });

  it("says nothing extra when the source is fine", async () => {
    setResolvedWorkspaceRequests({ points: [LOADED_BAR] });

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable={false} />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    expect(screen.queryByTestId("chart-notice")).toBeNull();
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
  });

  it("takes over the first frame with the same card instead of the chart skeleton", async () => {
    mocks.loadMarketChart.mockImplementation(() => new Promise(() => undefined));
    mocks.loadMarketDetail.mockImplementation(() => new Promise(() => undefined));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    expect(await screen.findByText("正在确认行情源")).toBeTruthy();
    expect(screen.getByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.queryByTestId("market-freshness")).toBeNull();
    expect(screen.queryByTestId("chart-data")).toBeNull();
    expect(screen.queryByText("实时行情暂不可用")).toBeNull();
  });

  it("offers no retry button while it is still confirming", async () => {
    mocks.loadMarketChart.mockImplementation(() => new Promise(() => undefined));
    mocks.loadMarketDetail.mockImplementation(() => new Promise(() => undefined));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    expect(await screen.findByText("正在确认行情源")).toBeTruthy();
    expect(screen.queryByTestId("retry-connection")).toBeNull();
  });

  it("does not take over with the waiting card once the source is known good", async () => {
    mocks.loadMarketChart.mockImplementation(() => new Promise(() => undefined));
    mocks.loadMarketDetail.mockImplementation(() => new Promise(() => undefined));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable={false} />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByTestId("market-freshness")).toBeTruthy();
    expect(screen.queryByTestId("market-unavailable-detail")).toBeNull();
    expect(screen.queryByTestId("retry-connection")).toBeNull();
    expect(screen.getByTestId("chart-data").getAttribute("data-market-available")).toBe("true");
  });

  it("renders local cached bars directly when the live market is unavailable", async () => {
    setResolvedWorkspaceRequests({ points: [LOADED_BAR], dataSource: "cached", snapshotAt: "2026-09-17T09:00:00Z" });

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable={false} marketLiveStatus="attention" />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    expect(screen.getByTestId("chart-data").textContent).toBe("BTCUSDT:100");
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
    expect(screen.queryByTestId("chart-notice")).toBeNull();
    expect(screen.getByTestId("retry-market")).toBeTruthy();
    const freshness = await screen.findByTestId("market-freshness");
    await waitFor(() => expect(freshness.textContent).toMatch(/^最近快照 · 更新 \d{2}:\d{2}:\d{2}$/));
  });

  it("renders local cached bars when the source failed while keeping start-analysis disabled", async () => {
    setResolvedWorkspaceRequests({ points: [LOADED_BAR], dataSource: "cached" });

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable marketLiveStatus="fail" />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
    expect(screen.queryByTestId("chart-notice")).toBeNull();
    expect(screen.getByTestId("market-freshness").textContent).toBe("最近快照");
    expect(screen.getByTestId("retry-market")).toBeTruthy();
    const startButton = await screen.findByRole("button", { name: "开始分析" });
    expect((startButton as HTMLButtonElement).disabled).toBe(true);
  });

  it("shows the waiting card, not the chart skeleton, until the first live conclusion", async () => {
    mocks.loadMarketChart.mockImplementation(() => new Promise(() => undefined));
    mocks.loadMarketDetail.mockImplementation(() => new Promise(() => undefined));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketLiveStatus={null} />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByText("正在确认行情源")).toBeTruthy();
    expect(screen.getByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.queryByTestId("retry-connection")).toBeNull();
    expect(screen.queryByTestId("chart-data")).toBeNull();
    expect(screen.queryByTestId("market-freshness")).toBeNull();
  });

  it("opens the canvas when the first live conclusion arrives", async () => {
    setResolvedWorkspaceRequests({ points: [] });

    const view = render(<WorkspacePage selectedSymbolId="BTCUSDT" marketLiveStatus={null} />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.queryByTestId("chart-data")).toBeNull();

    setResolvedWorkspaceRequests({ points: [LOADED_BAR] });
    view.rerender(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable={false} marketLiveStatus="ok" />);
    fireEvent.click(screen.getByRole("tab", { name: "报告" }));
    fireEvent.click(screen.getByRole("tab", { name: "分析" }));

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
  });

  it("keeps the drawn chart when the connection drops after it was live", async () => {
    setResolvedWorkspaceRequests({ points: [LOADED_BAR] });

    const view = render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable={false} marketLiveStatus="ok" />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByTestId("chart-data")).toBeTruthy();

    view.rerender(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable marketLiveStatus="fail" />);

    expect(screen.getByTestId("chart-data")).toBeTruthy();
    expect(screen.getByTestId("market-freshness").textContent).toBe("行情源不可用");
    expect(screen.getByTestId("retry-market")).toBeTruthy();
    expect(screen.queryByTestId("chart-notice")).toBeNull();
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
  });

  it("does not close the global gate for a single-symbol failure", async () => {
    setResolvedWorkspaceRequests({ points: [LOADED_BAR] });
    mocks.loadMarketDetail.mockRejectedValueOnce(new Error("Binance live data is unavailable."));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable={false} marketLiveStatus="ok" />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    await waitFor(() => expect(screen.getByTestId("market-freshness").textContent).toBe("当前交易对实时行情暂不可用"));
    expect(screen.getByTestId("retry-market")).toBeTruthy();
    expect(screen.queryByTestId("chart-notice")).toBeNull();
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
  });

  it("opens on the analysis tab even while the canvas gate is closed", async () => {
    setResolvedWorkspaceRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable marketLiveStatus="fail" />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.getByRole("tab", { name: "分析" }).getAttribute("aria-selected")).toBe("true");
  });

  it("surfaces the region-restriction summary and inline retry in the top toolbar without occluding the canvas", async () => {
    setResolvedWorkspaceRequests({ points: [LOADED_BAR], dataSource: "cached", snapshotAt: "2026-09-17T09:00:00Z" });
    const retryGateway = vi.fn().mockResolvedValue(undefined);

    render(
      <WorkspacePage
        selectedSymbolId="BTCUSDT"
        marketUnavailable
        marketLiveStatus="fail"
        marketUnavailableDetail="Binance region restricted (HTTP 451)"
        onRetryGatewayConnection={retryGateway}
      />,
      { wrapper: createTaskStatusWrapper() },
    );

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    const freshness = screen.getByTestId("market-freshness");
    expect(freshness.textContent).toBe("最近快照 · 出口地区受限 (HTTP 451)");
    expect(freshness.getAttribute("title")).toContain("台湾或非受限欧洲节点");
    expect(screen.queryByTestId("chart-notice")).toBeNull();

    fireEvent.click(screen.getByTestId("retry-market"));
    await waitFor(() => expect(retryGateway).toHaveBeenCalledTimes(1));
  });
});
