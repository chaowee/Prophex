// 本地已有缓存 K 线时，系统代理（Clash）未启动、死端口或节点超时的工作台交互测试。
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { WorkspacePage } from "./WorkspacePage";
import { createWorkspacePageWrapper } from "./workspace-page-test-wrapper";

const CACHED_BAR = { ts: "2026-07-23T09:00:00Z", open: "100", high: "101", low: "99", close: "100", volume: "1" };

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
  ChartPanel: ({ symbol, data }: { symbol: string; data: Array<{ close: string }> }) => (
    <div data-testid="chart-data">{`${symbol}:${data[0]?.close ?? "--"}`}</div>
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

function setupCachedWorkspace() {
  mocks.loadMarketChart.mockResolvedValue({
    symbol: "BTCUSDT",
    timeframe: "1h",
    points: [CACHED_BAR],
    data_source: "cached",
    market_available: false,
    status_message: null,
    snapshot_at: null,
    refreshed_at: "2026-09-17T09:00:00Z",
  });
  mocks.loadMarketDetail.mockResolvedValue({
    symbol: "BTCUSDT",
    header: { title: "BTCUSDT", meta: "" },
    market: { price: null, badges: [], levels: [] },
    data_source: "cached",
    market_available: false,
    status_message: null,
    snapshot_at: null,
  });
  mocks.loadReportDetail.mockResolvedValue(null);
  mocks.loadReports.mockResolvedValue({ items: [], total: 0 });
  mocks.loadActiveTask.mockResolvedValue(null);
  mocks.loadSettings.mockResolvedValue({ system: { language: "zh-CN" } });
}

describe("WorkspacePage proxy & Clash diagnostics over cached candles", () => {
  it("names missing system proxy in toolbar, opens the troubleshooting popover, and links the start-analysis hint", async () => {
    setupCachedWorkspace();
    const retryGateway = vi.fn().mockResolvedValue(undefined);

    render(
      <WorkspacePage
        selectedSymbolId="BTCUSDT"
        marketUnavailable
        marketLiveStatus="fail"
        marketUnavailableDetail="Binance live probe request_timeout"
        marketEgress={{ mode: "direct", proxy_url: null }}
        onRetryGatewayConnection={retryGateway}
      />,
      { wrapper: createWorkspacePageWrapper() },
    );

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    const trigger = screen.getByTestId("market-freshness");
    expect(trigger.textContent).toBe("最近快照 · 未开系统代理");
    expect(trigger.getAttribute("aria-expanded")).toBe("false");

    // 右栏「开始分析」禁用态直接点明开启 Clash，而非泛泛的等待文案
    const startButton = await screen.findByRole("button", { name: "开始分析" });
    expect((startButton as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("未检测到系统代理，开启 Clash 并重试后即可启动分析")).toBeTruthy();

    // 点击顶栏警告态读数展开排障浮层
    fireEvent.click(trigger);
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    const popover = screen.getByTestId("market-freshness-popover");
    expect(popover.textContent).toContain("直连（未检测到系统代理）");
    expect(popover.textContent).toContain("Clash");

    // 按 Escape 关闭浮层并将焦点归还触发按钮
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("market-freshness-popover")).toBeNull());
    expect(document.activeElement).toBe(trigger);

    // 再次展开并点击「重读代理并重试」触发网关代理重读与重连
    fireEvent.click(trigger);
    fireEvent.click(screen.getByTestId("popover-retry-market"));
    await waitFor(() => expect(retryGateway).toHaveBeenCalledTimes(1));
  });

  it("distinguishes a dead Clash proxy port from a timed-out Clash node when proxy egress is active", async () => {
    setupCachedWorkspace();

    const view = render(
      <WorkspacePage
        selectedSymbolId="BTCUSDT"
        marketUnavailable
        marketLiveStatus="fail"
        marketUnavailableDetail="Binance live probe proxy_error"
        marketEgress={{ mode: "proxy", proxy_url: "http://127.0.0.1:7890" }}
      />,
      { wrapper: createWorkspacePageWrapper() },
    );

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    expect(screen.getByTestId("market-freshness").textContent).toBe("最近快照 · 本地代理未响应");
    expect(await screen.findByText("本地系统代理未响应，检查 Clash 运行状态并重试后即可启动分析")).toBeTruthy();

    view.rerender(
      <WorkspacePage
        selectedSymbolId="BTCUSDT"
        marketUnavailable={false}
        marketLiveStatus="attention"
        marketUnavailableDetail="cached snapshot (last_success_at=2026-09-17T09:00:00+00:00; Binance live probe request_timeout)"
        marketEgress={{ mode: "proxy", proxy_url: "http://127.0.0.1:7890" }}
      />,
    );

    expect(screen.getByTestId("market-freshness").textContent).toBe("最近快照 · 代理节点超时");
    expect(screen.getByText("当前代理节点连接超时，切换 Clash 节点并重试后即可启动分析")).toBeTruthy();
  });
});
