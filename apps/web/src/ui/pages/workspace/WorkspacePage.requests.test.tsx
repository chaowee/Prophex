import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { WorkspacePage } from "./WorkspacePage";
import { createWorkspacePageWrapper as createTaskStatusWrapper } from "./workspace-page-test-wrapper";
import { settingsResponse } from "../settings/settings-response-test-helper";
// 纯类型导入：给下面的 mock 借真实签名用（类型在编译期被擦除，不会把模块拉进来——
// 而这一点正是关键：**裸 `vi.fn()` 会让夹具逃过检查**）。
import type { LoadMarketChartOptions, MarketChartResponse, loadMarketChart, loadMarketDetail } from "./market-client";
import type { deleteReport, loadReportDetail, loadReports } from "./report-client";
import type { cancelTask, createTask, loadActiveTask, loadTask, loadTaskEvents } from "./task-client";
import type { loadSettings } from "../settings/settings-client";

const mocks = vi.hoisted(() => ({
  chartRequests: [] as Array<{
    symbol: string;
    timeframe: string;
    options: LoadMarketChartOptions;
    signal?: AbortSignal;
    resolve: (value: MarketChartResponse) => void;
  }>,
  loadMarketChart: vi.fn<typeof loadMarketChart>(),
  loadMarketDetail: vi.fn<typeof loadMarketDetail>(),
  loadReportDetail: vi.fn<typeof loadReportDetail>(),
  loadReports: vi.fn<typeof loadReports>(),
  deleteReport: vi.fn<typeof deleteReport>().mockResolvedValue(undefined),
  loadSettings: vi.fn<typeof loadSettings>(),
  createTask: vi.fn<typeof createTask>(),
  loadActiveTask: vi.fn<typeof loadActiveTask>(),
  loadTask: vi.fn<typeof loadTask>(),
  loadTaskEvents: vi.fn<typeof loadTaskEvents>().mockResolvedValue([]),
  cancelTask: vi.fn<typeof cancelTask>(),
  loadOlderBars: null as (() => Promise<unknown>) | null,
}));

vi.mock("@/ui/patterns/chart-panel", () => ({
  ChartPanel: ({
    symbol,
    data,
    onLoadOlderBars,
  }: {
    symbol: string;
    data: Array<{ close: string }>;
    onLoadOlderBars?: () => Promise<unknown>;
  }) => {
    mocks.loadOlderBars = onLoadOlderBars ?? null;
    return <div data-testid="chart-data">{`${symbol}:${data[0]?.close ?? "--"}`}</div>;
  },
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

/** 换 symbol/timeframe 时的请求序列：旧的作废、新的先本地后完整。 */
describe("WorkspacePage request cancellation", () => {
  function captureRequests() {
    mocks.chartRequests.length = 0;
    mocks.loadMarketChart.mockImplementation(
      // 参数形状必须与真实签名一致：`timeframe` 与 `options` 都是**可选**的
      // （`(symbol, timeframe?, options?)`）。写成必填会让这个替身与真函数不同形。
      (symbol: string, timeframe = "1h", options: LoadMarketChartOptions = {}) =>
        new Promise<MarketChartResponse>((resolve) => {
          mocks.chartRequests.push({ symbol, timeframe, options, signal: options.signal, resolve });
        }),
    );
    mocks.loadMarketDetail.mockImplementation(async (symbol: string) => ({
      symbol,
      header: { title: symbol, meta: "" },
      market: { price: "100", badges: [], levels: [] },
      data_source: "live",
      market_available: true,
      status_message: null,
      snapshot_at: null,
    }));
    mocks.loadReports.mockResolvedValue({ items: [], total: 0 });
    mocks.loadSettings.mockResolvedValue(settingsResponse());
    mocks.loadActiveTask.mockResolvedValue(null);
  }

  it("cancels and ignores an old symbol chart response", async () => {
    captureRequests();

    const view = render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });
    // 首次挂载也有两条：纯本地首帧（fill=false）与完整窗口（不带 fill）。
    await waitFor(() => expect(mocks.chartRequests).toHaveLength(2));
    expect(mocks.chartRequests[0]?.options.fill).toBe(false);
    const btcRequest = mocks.chartRequests[1]!;
    expect(btcRequest.options.fill).not.toBe(false);

    view.rerender(<WorkspacePage selectedSymbolId="ETHUSDT" />);
    // 换 symbol：先发一帧纯本地首帧（fill=false），随后才是完整窗口请求。
    await waitFor(() => expect(mocks.chartRequests).toHaveLength(4));
    expect(btcRequest.signal?.aborted).toBe(true);
    expect(mocks.chartRequests[2]?.options.fill).toBe(false);
    expect(mocks.chartRequests[3]?.options.fill).not.toBe(false);

    await act(async () => {
      mocks.chartRequests[2]!.resolve({
        symbol: "ETHUSDT",
        timeframe: "1h",
        points: [
          {
            ts: "2026-07-18T00:00:00Z",
            open: "200",
            high: "201",
            low: "199",
            close: "200",
            volume: "1",
          },
        ],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: { missing: [] },
      });
    });
    expect(screen.getByTestId("chart-data").textContent).toBe("ETHUSDT:200");

    await act(async () => {
      btcRequest.resolve({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: [
          {
            ts: "2026-07-18T00:00:00Z",
            open: "100",
            high: "101",
            low: "99",
            close: "100",
            volume: "1",
          },
        ],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: { missing: [] },
      });
    });
    expect(screen.getByTestId("chart-data").textContent).toBe("ETHUSDT:200");
  });

  it("cancels and ignores an old timeframe history response", async () => {
    captureRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });
    await waitFor(() => expect(mocks.chartRequests).toHaveLength(2));
    await act(async () => {
      // 完整窗口（[1]）先落地；本地首帧（[0]）随后的回包会被它挡住。
      mocks.chartRequests[1]!.resolve({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: [{ ts: "2026-07-18T01:00:00Z", open: "100", high: "101", low: "99", close: "100", volume: "1" }],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: { missing: [] },
      });
    });

    // 历史加载现在由 klinecharts 的 forward（滚到左边缘）触发，这里直接调那个入口，
    // 见证不变：切换周期必须中止在飞的历史请求，否则旧响应会盖住新周期的数据。
    await act(async () => {
      void mocks.loadOlderBars?.();
    });
    await waitFor(() => expect(mocks.chartRequests).toHaveLength(3));
    const historyRequest = mocks.chartRequests[2]!;

    fireEvent.click(screen.getByTestId("timeframe-4h"));
    // 换周期：本地首帧 + 完整窗口请求，各一条。
    await waitFor(() => expect(mocks.chartRequests).toHaveLength(5));
    expect(historyRequest.signal?.aborted).toBe(true);
    expect(mocks.chartRequests[3]?.options.fill).toBe(false);
    expect(mocks.chartRequests[4]?.options.fill).not.toBe(false);

    await act(async () => {
      mocks.chartRequests[3]!.resolve({
        symbol: "BTCUSDT",
        timeframe: "4h",
        points: [{ ts: "2026-07-18T04:00:00Z", open: "400", high: "401", low: "399", close: "400", volume: "1" }],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: { missing: [] },
      });
    });
    expect(screen.getByTestId("chart-data").textContent).toBe("BTCUSDT:400");

    await act(async () => {
      historyRequest.resolve({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: [{ ts: "2026-07-18T00:00:00Z", open: "100", high: "101", low: "99", close: "100", volume: "1" }],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: { missing: [] },
      });
    });
    expect(screen.getByTestId("chart-data").textContent).toBe("BTCUSDT:400");
  });
});
