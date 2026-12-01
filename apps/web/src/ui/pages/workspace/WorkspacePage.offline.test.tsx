// 离线与快照降级态下工作台画布、顶栏读数与右栏的行为。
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
    // 处置建议与证据分开：「数据源坏了」和「探测超时」此前在界面上长得一模一样。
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

  it("does not claim an outage before any diagnostics conclusion has arrived", async () => {
    setResolvedWorkspaceRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable={null} />, {
      wrapper: createTaskStatusWrapper(),
    });

    // null = 本轮没有诊断结论：不能把"还没查到"当成"行情不可用"。
    // 窗口内出现的必须是**等待卡**（同一个位置、同一张卡，只是文案不同），而不是故障声明。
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

    // 「数据可能过期」是**状态**，必须在工具条那行常驻读数上一直看得见——通知条那份会按优先级
    // 排队，可能被压进「+N 条通知」。读数若还写「实时」，它就在替数据撒谎。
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
    // 那一句是给"这一轮行情不可信"用的：一切正常时通知条上没有它（不是常驻文案）。
    expect(screen.queryByTestId("chart-notice")).toBeNull();
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
  });

  it("takes over the first frame with the same card instead of the chart skeleton", async () => {
    // 让行情请求悬着不返回，停在首帧窗口里。
    mocks.loadMarketChart.mockImplementation(() => new Promise(() => undefined));
    mocks.loadMarketDetail.mockImplementation(() => new Promise(() => undefined));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    // 同一个位置、同一张卡：不再先画满坐标轴与网格去承诺一张图。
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
    // 本来就在等，重试没有意义：按钮不该出现（而不是出现一个点了没反应的）。
    expect(screen.queryByTestId("retry-connection")).toBeNull();
  });

  it("does not take over with the waiting card once the source is known good", async () => {
    mocks.loadMarketChart.mockImplementation(() => new Promise(() => undefined));
    mocks.loadMarketDetail.mockImplementation(() => new Promise(() => undefined));

    // 诊断已经判过"可用"，只是载荷还没到：这是"加载中"（面板在，进度照常），不是"未知"。
    // 面板内部的文案差异在 ChartPanel 层断言（这里把 ChartPanel 换成了桩）。
    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable={false} />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByTestId("market-freshness")).toBeTruthy();
    expect(screen.queryByTestId("market-unavailable-detail")).toBeNull();
    expect(screen.queryByTestId("retry-connection")).toBeNull();
    // 兜底的落点：诊断说可用 → 面板拿到的是 true（而不是"未知"）。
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

    // 锁存：连上过 live 之后断线，不把正在看的图收走——图留着，状态与重试统一归顶栏。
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

    // 全局 live 已成立：只有这一个交易对失败时，门不该关，图留 + 顶栏报出单标的暂不可用并提供重试。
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
    // 首屏固定分析：行情门只控制画布，不替用户决定研究坞的入口。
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
    expect(freshness.getAttribute("title")).toContain("非受限地区");
    expect(screen.queryByTestId("chart-notice")).toBeNull();

    fireEvent.click(screen.getByTestId("retry-market"));
    await waitFor(() => expect(retryGateway).toHaveBeenCalledTimes(1));
  });
});
