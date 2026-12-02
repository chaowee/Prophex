// 离线与故障态下工作台画布、网关可达性与诊断原因读数的行为。
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { formatErrorFact, type MessageFact } from "@/ui/lib/gateway-client";
import { MARKET_UNAVAILABLE_NOTICE } from "@/ui/lib/market-notices";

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

describe("WorkspacePage offline states", () => {
  it("keeps the research dock mounted while the market canvas is unavailable", async () => {
    setResolvedWorkspaceRequests();
    const retryConnection = vi.fn().mockResolvedValue(undefined);

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable onRetryGatewayConnection={retryConnection} />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.getByRole("region", { name: "主观交易画布（图表）" }).className).toContain("workspace-canvas--empty");
    expect(screen.getByText("BTCUSDT · 1h")).toBeTruthy();
    expect(screen.getByText("行情恢复后会在这里显示 K 线")).toBeTruthy();
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
    expect(screen.queryByTestId("chart-data")).toBeNull();
    expect(screen.queryByText(/错误|失败|异常/)).toBeNull();
    // 故障态只有一种形态：工具条（含周期药丸、刷新）一起让位给卡片——布局不编码原因。
    expect(screen.queryByTestId("market-freshness")).toBeNull();
    await waitFor(() => expect(mocks.loadSettings).toHaveBeenCalled());

    const initialChartCalls = mocks.loadMarketChart.mock.calls.length;
    const initialDetailCalls = mocks.loadMarketDetail.mock.calls.length;
    fireEvent.click(screen.getByTestId("retry-connection"));

    await waitFor(() => expect(retryConnection).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(mocks.loadMarketChart.mock.calls.length).toBeGreaterThan(initialChartCalls));
    await waitFor(() => expect(mocks.loadMarketDetail.mock.calls.length).toBeGreaterThan(initialDetailCalls));
  });

  it("uses the canvas-only offline state for a market request failure", async () => {
    setResolvedWorkspaceRequests();
    mocks.loadMarketDetail.mockRejectedValueOnce(new Error("Binance live data is unavailable."));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    // 首帧是"等待卡"，形状相同、文案不同：所以这里必须等到**最终那句**文案，不能只等卡片出现。
    expect(await screen.findByText("当前交易对的行情暂不可用。请重试连接。")).toBeTruthy();
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
    expect(screen.queryByTestId("chart-data")).toBeNull();
    expect(screen.queryByText(/错误|失败|异常/)).toBeNull();
    expect(screen.queryByTestId("market-freshness")).toBeNull();
    expect(screen.queryByTestId("market-unavailable-cause")).toBeNull();
  });

  it("draws the chart when the current symbol's request failed but the bars are loaded", async () => {
    setResolvedWorkspaceRequests({ points: [LOADED_BAR] });
    mocks.loadMarketDetail.mockRejectedValueOnce(new Error("Binance live data is unavailable."));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    // 详情那一路失败（503 与源不可用同一条路径）不该把已经取到的窗口一并撤掉。
    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    expect(screen.getByTestId("chart-data").textContent).toBe("BTCUSDT:100");
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
    expect(screen.queryByTestId("market-unavailable-detail")).toBeNull();
    // 本币详情失败时由顶栏常驻读数统一报出并提供就地重试，不遮挡画布。
    await waitFor(() => expect(screen.getByTestId("market-freshness").textContent).toBe("当前交易对实时行情暂不可用"));
    expect(screen.getByTestId("retry-market")).toBeTruthy();
    expect(screen.queryByTestId("chart-notice")).toBeNull();
  });

  it("shows the diagnostics detail as the cause when the source itself failed", async () => {
    setResolvedWorkspaceRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable marketUnavailableDetail="行情探测请求超时" />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    // 处置建议与诊断证据分开展示，区分「数据源故障」与「探测超时」。
    expect(screen.getByTestId("market-unavailable-detail").textContent).toBe(
      "实时行情暂不可用。请检查网关与 Binance 连接后重试。",
    );
    // 证据后面接一句**可能性**（常见原因），用逗号接：不是把可能性写成归因，也不是拿破折号占宽度。
    expect(screen.getByTestId("market-unavailable-cause").textContent).toBe(
      "诊断：行情探测请求超时，网络或代理（VPN/CLASH）不通时常见",
    );
  });

  it("names the gateway when the gateway itself is unreachable", async () => {
    setResolvedWorkspaceRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" gatewayFailure="unreachable" />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.getByTestId("market-unavailable-detail").textContent).toBe(
      "网关暂不可达。请检查网关是否在运行后重试。",
    );
    expect(screen.queryByTestId("market-freshness")).toBeNull();
  });

  it("says the local token is rejected instead of blaming the network", async () => {
    setResolvedWorkspaceRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" gatewayFailure="auth" />, {
      wrapper: createTaskStatusWrapper(),
    });

    // 401 与"够不着"是两种问题：前者网关是活的，处置办法是重启 Prophex 注入 token。
    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.getByTestId("market-unavailable-detail").textContent).toContain("本地 token 不被网关接受");
    expect(screen.getByTestId("market-unavailable-detail").textContent).toContain("重新启动 Prophex");
    expect(screen.queryByTestId("market-freshness")).toBeNull();
  });

  it("keeps the loaded bars when the gateway goes away mid-session", async () => {
    setResolvedWorkspaceRequests({ points: [LOADED_BAR] });

    render(<WorkspacePage selectedSymbolId="BTCUSDT" gatewayFailure="unreachable" />, {
      wrapper: createTaskStatusWrapper(),
    });

    // 画布留下（内存里那段 K 线还在），但"网关够不着"这件事由侧栏与通知条说。
    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    expect(screen.getByTestId("chart-data").textContent).toBe("BTCUSDT:100");
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
    expect(screen.queryByTestId("market-unavailable-detail")).toBeNull();
    // 画布留下**不等于**准入放开：开始分析仍要求后端 live 源可用。
    const startButton = await screen.findByRole("button", { name: "开始分析" });
    expect((startButton as HTMLButtonElement).disabled).toBe(true);
  });

  it("still takes over the canvas when the source is down and there is nothing to draw", async () => {
    setResolvedWorkspaceRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    // 标题与面板空态同源（MARKET_UNAVAILABLE_NOTICE）：同一个事实不写两套措辞。
    expect(screen.getByText(MARKET_UNAVAILABLE_NOTICE.title)).toBeTruthy();
    expect(screen.getByTestId("market-unavailable-detail").textContent).toBe(
      "实时行情暂不可用。请检查网关与 Binance 连接后重试。",
    );
    // 判据是"一根点都没有"：没有东西可画才接管，此时这一句由卡片说，通知条上不该再有第二处。
    expect(screen.queryByTestId("chart-data")).toBeNull();
    expect(screen.queryByTestId("chart-notice")).toBeNull();
    // 与网关那一档完全同形：差别只在文案，不在布局。
    expect(screen.queryByTestId("market-freshness")).toBeNull();
  });

  it("keeps drawing the bars it already has when only the source is down", async () => {
    setResolvedWorkspaceRequests({ points: [LOADED_BAR] });

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable marketUnavailableDetail="行情探测请求超时" />, {
      wrapper: createTaskStatusWrapper(),
    });

    // 卡片只表示"没有东西可画"：图上有数据就画，撤掉画布等于把能看的东西藏起来。
    const freshness = await screen.findByTestId("market-freshness");
    expect(freshness.textContent).toBe("行情源不可用 · 探测超时");
    expect(screen.getByTestId("retry-market")).toBeTruthy();
    await waitFor(() => expect(screen.getByTestId("chart-data").textContent).toBe("BTCUSDT:100"), { timeout: 3_000 });
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
    expect(screen.queryByTestId("market-unavailable-detail")).toBeNull();
    expect(screen.queryByTestId("retry-connection")).toBeNull();
    expect(screen.queryByText(/错误|失败|异常/)).toBeNull();
    // 常驻市场状态已归口到顶栏读数，画布通知槽不再重复遮挡图表。
    expect(screen.queryByTestId("chart-notice")).toBeNull();
  });
});
