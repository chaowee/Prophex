import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { formatErrorFact, type MessageFact } from "@/ui/lib/gateway-client";
import { MARKET_UNAVAILABLE_NOTICE } from "@/ui/lib/market-notices";
import { factText } from "@/ui/testing/error-fact-assertions";

import { WorkspacePage } from "./WorkspacePage";
import { createWorkspacePageWrapper as createTaskStatusWrapper } from "./workspace-page-test-wrapper";
import { settingsResponse } from "@/ui/domains/settings/settings-response-test-helper";
import { resolveWorkspaceRequests } from "./workspace-requests-test-helper";
// 纯类型导入：给下面的 mock 借真实签名用。类型在编译期被擦除，所以不会把模块真的拉进来
// （`vi.hoisted` 毕竟跑在 import 之前）——而这一点正是关键：**裸 `vi.fn()` 会让夹具逃过检查**。
import type {
  LoadMarketChartOptions,
  MarketChartResponse,
  loadMarketChart,
  loadMarketDetail,
} from "@/ui/domains/workspace/market-client";
import type { deleteReport, loadReportDetail, loadReports } from "@/ui/domains/report/report-client";
import type {
  TaskResponse,
  cancelTask,
  createTask,
  loadActiveTask,
  loadTask,
  loadTaskEvents,
} from "@/ui/domains/workspace/task-client";
import type { loadSettings } from "@/ui/domains/settings/settings-client";

const LOADED_BAR = {
  ts: "2026-07-23T09:00:00Z",
  open: "100",
  high: "101",
  low: "99",
  close: "100",
  volume: "1",
  quote_volume: null,
  trade_count: null,
  taker_buy_base_volume: null,
  taker_buy_quote_volume: null,
};

const captured = vi.hoisted(() => ({
  notice: "__none__" as MessageFact | null | undefined,
}));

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
  loadChartAssets: vi.fn(),
  loadChartPreferences: vi.fn(),
  loadOlderBars: null as (() => Promise<unknown>) | null,
}));

vi.mock("@/ui/domains/workspace/chart-panel", () => ({
  ChartPanel: ({
    data,
    interaction,
  }: {
    data: {
      symbol: string;
      points: Array<{ close: string }>;
      marketAvailable?: boolean | null;
      noticeMessage?: MessageFact | null;
    };
    interaction?: { onLoadOlderBars?: () => Promise<unknown> };
  }) => {
    const { symbol, points, marketAvailable, noticeMessage } = data;
    mocks.loadOlderBars = interaction?.onLoadOlderBars ?? null;
    captured.notice = noticeMessage;
    return (
      <>
        <div data-market-available={String(marketAvailable)} data-testid="chart-data">
          {`${symbol}:${points[0]?.close ?? "--"}`}
        </div>
        {noticeMessage ? <span data-testid="chart-notice">{formatErrorFact(noticeMessage)}</span> : null}
      </>
    );
  },
}));

vi.mock("@/ui/domains/workspace/market-client", () => ({
  loadMarketChart: mocks.loadMarketChart,
  loadMarketDetail: mocks.loadMarketDetail,
}));

vi.mock("@/ui/domains/report/report-client", () => ({
  loadReportDetail: mocks.loadReportDetail,
  loadReports: mocks.loadReports,
  deleteReport: mocks.deleteReport,
}));

vi.mock("@/ui/domains/workspace/task-client", () => ({
  cancelTask: mocks.cancelTask,
  createTask: mocks.createTask,
  loadActiveTask: mocks.loadActiveTask,
  loadTask: mocks.loadTask,
  loadTaskEvents: mocks.loadTaskEvents,
}));

vi.mock("@/ui/domains/settings/settings-client", () => ({
  loadSettings: mocks.loadSettings,
}));

vi.mock("@/ui/domains/workspace/chart-objects-client", () => ({
  loadChartAssets: mocks.loadChartAssets,
  createChartAsset: vi.fn(),
  updateChartAsset: vi.fn(),
  deleteChartAsset: vi.fn(),
}));

vi.mock("@/ui/domains/workspace/chart-workspace-client", () => ({
  loadChartPreferences: mocks.loadChartPreferences,
  saveChartPreference: vi.fn(),
}));

function setResolvedSnapshotRequests(
  options: {
    points?: MarketChartResponse["points"];
    dataSource?: MarketChartResponse["data_source"];
    snapshotAt?: string | null;
  } = {},
) {
  resolveWorkspaceRequests(mocks);
  mocks.loadMarketChart.mockResolvedValue({
    symbol: "BTCUSDT",
    timeframe: "1h",
    points: options.points ?? [],
    data_source: options.dataSource ?? "live",
    market_available: options.dataSource !== "cached",
    status_message: null,
    snapshot_at: options.snapshotAt ?? null,
    refreshed_at: options.snapshotAt ?? null,
    coverage: { missing: [] },
    status_code: null,
  });
}

beforeEach(() => {
  vi.resetAllMocks();
  captured.notice = "__none__";
  mocks.chartRequests.length = 0;
  mocks.loadOlderBars = null;
  mocks.deleteReport.mockResolvedValue(undefined);
  mocks.loadTaskEvents.mockResolvedValue([]);
  mocks.loadChartAssets.mockResolvedValue([]);
  mocks.loadChartPreferences.mockResolvedValue([]);
  resolveWorkspaceRequests(mocks);
});

afterEach(() => {
  vi.useRealTimers();
});

describe("WorkspacePage market refresh", () => {
  function setResolvedWorkspaceRequests() {
    resolveWorkspaceRequests(mocks);
  }

  it("restores extra chart timeframes and the full default workflow", async () => {
    setResolvedWorkspaceRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    // 分析步骤固定为完整管线：工作台不再有步骤 chip；「技术输入」入口在「本次分析」卡片里。
    expect(screen.queryByRole("button", { name: /多空辩论/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /裁判综合/ })).toBeNull();
    // 首帧是"等待卡"（还没有诊断结论也没有载荷），所以这里要等到行情落地再看工具条。
    expect(await screen.findByLabelText("行情摘要")).toBeTruthy();
    // 设置夹具不带 `capabilities`：入口照旧挂着一个（ 起它叫「技术输入」，
    // 顺带回答"送进去了什么"）。
    expect(screen.queryByRole("button", { name: "指标检查" })).toBeNull();
    expect(screen.getByRole("button", { name: "技术输入" })).toBeTruthy();
    // 常驻的「刷新」按钮已撤；失败态那枚「重试」只在该出现时出现。
    expect(screen.queryByTestId("refresh-market")).toBeNull();
    expect(screen.queryByTestId("retry-market")).toBeNull();
    // 夹具里流是断的、也没有可用的快照时刻 ⇒ 如实说"没连上"，而不是说成在等。
    expect(screen.getByTestId("market-freshness").textContent).toBe("未连接到实时流");
    // 这两条必须在打开浮层之前断言：Radix 对话框会把背景内容标记为 aria-hidden。
    expect(screen.getByRole("heading", { name: "BTCUSDT" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "行情结构" })).toBeNull();
    const timeframeControl = within(screen.getByLabelText("图表周期"));
    const moreTimeframes = timeframeControl.getByTestId("timeframe-more");
    // 低频周期走浮层：行内展开会把头部撑成两行、直接压掉图表高度。
    expect(moreTimeframes.getAttribute("aria-haspopup")).toBe("dialog");
    expect(timeframeControl.queryByTestId("timeframe-2h")).toBeNull();
    expect(timeframeControl.getByTestId("timeframe-1h").getAttribute("aria-pressed")).toBe("true");
    await act(async () => {
      fireEvent.click(moreTimeframes);
    });
    const catalog = await screen.findByRole("dialog", { name: "图表周期" });
    expect(within(catalog).getByTestId("timeframe-option-2h")).toBeTruthy();
    expect(within(catalog).getByTestId("timeframe-option-3d")).toBeTruthy();
  });

  it("keeps the entries mounted and re-reads settings when the gateway answers", async () => {
    //：「技术输入」入口与指标检查都不靠运行时旗标挂载——清单那一半（送进去了什么）
    // 与核对能力无关，核对页签本身也总是可用。
    // 网关**后**起来时仍要重读一次设置，否则语言/模型清单会停在上一次的值。
    // 计数只做**相对**断言：这个文件没有 beforeEach 清桩，绝对值是跨用例累加的。
    setResolvedWorkspaceRequests();
    mocks.loadSettings.mockRejectedValueOnce(new Error("gateway unreachable"));

    const view = render(<WorkspacePage selectedSymbolId="BTCUSDT" gatewayFailure="unreachable" />, {
      wrapper: createTaskStatusWrapper(),
    });

    // 网关够不着时图表头换成离线卡，但研究台仍挂着（同一行里的「技术输入」就是锚点）。
    const techButton = await screen.findByRole("button", { name: "技术输入" });
    await act(async () => {
      fireEvent.click(techButton);
    });
    const dialog = await screen.findByRole("dialog", { name: "技术输入" }, { timeout: 5_000 });
    expect(within(dialog).getByText("激活技术指标")).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("tab", { name: "数据核对" }));
    expect(within(dialog).getByText("检查对象 BTCUSDT · 4小时 · 流派预设 · 均衡全景")).toBeTruthy();

    mocks.loadSettings.mockResolvedValue(settingsResponse());
    const callsBeforeRecovery = mocks.loadSettings.mock.calls.length;
    view.rerender(<WorkspacePage selectedSymbolId="BTCUSDT" gatewayFailure={null} />);

    expect(mocks.loadSettings.mock.calls.length).toBeGreaterThan(callsBeforeRecovery);

    // 重读设置是异步落地：在测试结束前把它冲干净，避免更新发生在 act 之外。
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
  });

  it("states which timeframe the report uses without inventing an alignment action", async () => {
    setResolvedWorkspaceRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    // 同上：先等行情落地（首帧是等待卡，没有周期控件）。
    await screen.findByTestId("timeframe-more");
    await act(async () => {
      fireEvent.click(screen.getByTestId("timeframe-more"));
    });
    const catalog = await screen.findByRole("dialog", { name: "图表周期" });

    // 两个周期各自独立是有意的：只陈述事实，不提供"对齐"动作。
    expect(within(catalog).getByText(/报告按分析周期（当前 4小时）生成/)).toBeTruthy();
    expect(within(catalog).queryByTestId("align-analysis-timeframe")).toBeNull();
    // 平铺：11 个周期都在，且没有分组标题。
    expect(catalog.querySelectorAll("[data-testid^='timeframe-option-']")).toHaveLength(11);
    expect(within(catalog).queryByText("天与周")).toBeNull();
  });

  it("polls the local snapshot each second only for a disconnected active workspace", async () => {
    vi.useFakeTimers();
    try {
      mocks.loadSettings.mockResolvedValue(settingsResponse());
      mocks.loadMarketChart.mockResolvedValue({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: [],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: { missing: [] },
        status_code: null,
        refreshed_at: null,
      });
      mocks.loadMarketDetail.mockResolvedValue({
        symbol: "BTCUSDT",
        header: { title: "BTCUSDT", meta: "" },
        market: { price: "100", badges: [], levels: [] },
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        status_code: null,
        refreshed_at: null,
      });
      mocks.loadReports.mockResolvedValue({ items: [], total: 0 });

      const view = render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });
      const initialChartCalls = mocks.loadMarketChart.mock.calls.length;
      const initialDetailCalls = mocks.loadMarketDetail.mock.calls.length;

      await act(async () => {
        vi.advanceTimersByTime(1_000);
        await Promise.resolve();
        await Promise.resolve();
      });
      expect(mocks.loadMarketChart).toHaveBeenCalledTimes(initialChartCalls + 1);
      expect(mocks.loadMarketDetail).toHaveBeenCalledTimes(initialDetailCalls + 1);

      view.rerender(<WorkspacePage selectedSymbolId="BTCUSDT" isActive={false} />);
      await act(async () => {
        vi.advanceTimersByTime(1_000);
        await Promise.resolve();
      });
      expect(mocks.loadMarketChart).toHaveBeenCalledTimes(initialChartCalls + 1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("runs a periodic REST backfill with fill=true every 15s when the live stream is disconnected", async () => {
    vi.useFakeTimers();
    try {
      mocks.loadSettings.mockResolvedValue(settingsResponse());
      mocks.loadMarketChart.mockResolvedValue({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: [],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: "2026-09-17T09:00:00Z",
        coverage: { missing: [] },
        status_code: null,
        refreshed_at: null,
      });
      mocks.loadMarketDetail.mockResolvedValue({
        symbol: "BTCUSDT",
        header: { title: "BTCUSDT", meta: "" },
        market: { price: "100", badges: [], levels: [] },
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: "2026-09-17T09:00:00Z",
        status_code: null,
        refreshed_at: null,
      });
      mocks.loadReports.mockResolvedValue({ items: [], total: 0 });

      render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });
      await act(async () => {
        await Promise.resolve();
        await Promise.resolve();
      });
      mocks.loadMarketChart.mockClear();

      await act(async () => {
        await vi.advanceTimersByTimeAsync(15_000);
      });
      const fillCalls = mocks.loadMarketChart.mock.calls.filter(
        (call) => (call[2] as { fill?: boolean } | undefined)?.fill === true,
      );
      expect(fillCalls.length).toBeGreaterThanOrEqual(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("starts the full workflow with a derived judge step", async () => {
    setResolvedWorkspaceRequests();
    mocks.createTask.mockResolvedValue({
      task_id: "task-1",
      output_language: "zh-CN",
      status: "queued",
      // 不能是 `{}`：`workflow_snapshot` 是 `WorkflowConfigResponse`，六个字段都要有。
      // 原先这里写的是空对象，靠无类型 mock 逃过了检查。
      workflow_snapshot: {
        core_steps: ["technical", "sentiment", "debate", "judge"],
        role_profile_id: "long_short_split",
        debate_rounds: 1,
        include_evaluator: true,
      },
    });
    mocks.loadTask.mockResolvedValue({
      task_id: "task-1",
      symbol: "BTCUSDT",
      output_language: "zh-CN",
      status: "queued",
      workflow_snapshot: {
        core_steps: ["technical", "sentiment", "debate", "judge"],
        role_profile_id: "long_short_split",
        debate_rounds: 1,
        include_evaluator: true,
      },
      active_stage: null,
      stage_progress: {
        completed_stages: 0,
        total_stages: 4,
        current_index: 0,
        current_label: null,
        current_note: null,
        current_elapsed_ms: 0,
        completed_labels: [],
        degraded_labels: [],
        active_labels: [],
        current_started_at: null,
        last_completed_label: null,
      },
      report_id: null,
      error: null,
      created_at: "2026-07-19T00:00:00Z",
      updated_at: "2026-07-19T00:00:00Z",
      queued_at: "2026-07-19T00:00:00Z",
      started_at: null,
      finished_at: null,
      cancel_requested_at: null,
      restart_count: 0,
      queue_position: 1,
      queue_capacity: 1,
      estimated_wait_seconds: 0,
      risk_per_trade: null,
    });

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });
    const startButton = await screen.findByRole("button", { name: "开始分析" });
    await waitFor(() => expect((startButton as HTMLButtonElement).disabled).toBe(false));
    await act(async () => {
      fireEvent.click(startButton);
    });

    await waitFor(() => expect(mocks.createTask).toHaveBeenCalledTimes(1));
    expect(mocks.createTask.mock.calls[0]?.[0].workflow).toMatchObject({
      core_steps: ["technical", "sentiment", "debate", "judge"],
      role_profile_id: "long_short_split",
    });
    expect(screen.getByRole("button", { name: "取消" })).not.toBeNull();
  });

  it("restores the active task for the selected symbol after a workbench reload", async () => {
    setResolvedWorkspaceRequests();
    const onTaskStatusChange = vi.fn();
    const wrapper = createTaskStatusWrapper(onTaskStatusChange);
    const restoredTask: TaskResponse = {
      task_id: "task-restored",
      symbol: "BTCUSDT",
      output_language: "zh-CN",
      status: "running",
      workflow_snapshot: {
        core_steps: ["technical"],
        role_profile_id: null,
        debate_rounds: 1,
        include_evaluator: true,
      },
      active_stage: "technical",
      stage_progress: {
        completed_stages: 0,
        total_stages: 1,
        current_index: 0,
        current_label: "technical",
        current_note: null,
        current_elapsed_ms: 0,
        completed_labels: [],
        degraded_labels: [],
        active_labels: [],
        current_started_at: null,
        last_completed_label: null,
      },
      report_id: null,
      error: null,
      created_at: "2026-08-04T00:00:00Z",
      updated_at: "2026-08-04T00:00:00Z",
      queued_at: null,
      started_at: "2026-08-04T00:00:00Z",
      finished_at: null,
      cancel_requested_at: null,
      restart_count: 1,
      queue_position: null,
      queue_capacity: 1,
      estimated_wait_seconds: null,
      risk_per_trade: null,
    };
    mocks.loadActiveTask.mockResolvedValue(restoredTask);
    mocks.loadTask.mockResolvedValue(restoredTask);

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper });

    await waitFor(() => expect(mocks.loadActiveTask).toHaveBeenCalledWith("BTCUSDT"));
    await waitFor(() => expect(onTaskStatusChange).toHaveBeenCalledWith("running"));
    expect(screen.getByRole("button", { name: "取消" })).toBeTruthy();
  });

  it("renders the analysis panel from the watchlist seed before probe/detail answer", async () => {
    setResolvedWorkspaceRequests();
    // 这两条故意永远不返回：首帧只能靠 watchlist 快照，不能先闪未知态。
    mocks.loadActiveTask.mockImplementation(() => new Promise(() => undefined));
    mocks.loadMarketDetail.mockImplementation(() => new Promise(() => undefined));

    render(
      <WorkspacePage
        selectedSymbolId="BTCUSDT"
        symbolSeed={{
          symbol: "BTCUSDT",
          analysisStatus: "idle",
          dataSource: "live",
          marketAvailable: true,
        }}
      />,
      { wrapper: createTaskStatusWrapper() },
    );

    expect(screen.getByText("待启动")).toBeTruthy();
    expect(screen.queryByText("正在确认任务状态…")).toBeNull();
    expect((screen.getByRole("button", { name: "开始分析" }) as HTMLButtonElement).disabled).toBe(false);

    // 这两条永不返回，但其余几路（行情/报告/设置）会在这之后落地；在 act 内冲干净，
    // 首帧断言仍然在它们落地之前完成。
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
  });
});

describe("WorkspacePage canvas gate and snapshot states", () => {
  it("does not claim an outage before any diagnostics conclusion has arrived", async () => {
    setResolvedSnapshotRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable={null} />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByText("正在确认行情源")).toBeTruthy();
    expect(screen.queryByText("实时行情暂不可用")).toBeNull();

    expect(await screen.findByTestId("market-freshness")).toBeTruthy();
    expect(screen.getByTestId("chart-data")).toBeTruthy();
  });

  it("marks the readout as a snapshot when the payload is not live", async () => {
    const snapshotAt = "2026-09-17T09:00:00Z";
    setResolvedSnapshotRequests({ points: [LOADED_BAR], dataSource: "cached", snapshotAt });

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable />, { wrapper: createTaskStatusWrapper() });

    const freshness = await screen.findByTestId("market-freshness");
    await waitFor(() => expect(freshness.textContent).toMatch(/^最近快照 · 更新 \d{2}:\d{2}:\d{2}$/));
    expect(screen.getByTestId("chart-data")).toBeTruthy();
  });

  it("says nothing extra when the source is fine", async () => {
    setResolvedSnapshotRequests({ points: [LOADED_BAR] });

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
    setResolvedSnapshotRequests({ points: [LOADED_BAR], dataSource: "cached", snapshotAt: "2026-09-17T09:00:00Z" });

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
    setResolvedSnapshotRequests({ points: [LOADED_BAR], dataSource: "cached" });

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
    setResolvedSnapshotRequests({ points: [] });

    const view = render(<WorkspacePage selectedSymbolId="BTCUSDT" marketLiveStatus={null} />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.queryByTestId("chart-data")).toBeNull();

    setResolvedSnapshotRequests({ points: [LOADED_BAR] });
    view.rerender(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable={false} marketLiveStatus="ok" />);
    fireEvent.click(screen.getByRole("tab", { name: "报告" }));
    fireEvent.click(screen.getByRole("tab", { name: "分析" }));

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
  });

  it("keeps the drawn chart when the connection drops after it was live", async () => {
    setResolvedSnapshotRequests({ points: [LOADED_BAR] });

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
    setResolvedSnapshotRequests({ points: [LOADED_BAR] });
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
    setResolvedSnapshotRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable marketLiveStatus="fail" />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.getByRole("tab", { name: "分析" }).getAttribute("aria-selected")).toBe("true");
  });

  it("surfaces the region-restriction summary and inline retry in the top toolbar without occluding the canvas", async () => {
    setResolvedSnapshotRequests({ points: [LOADED_BAR], dataSource: "cached", snapshotAt: "2026-09-17T09:00:00Z" });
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

describe("WorkspacePage offline states", () => {
  it("keeps the research dock mounted while the market canvas is unavailable", async () => {
    setResolvedSnapshotRequests();
    const retryConnection = vi.fn().mockResolvedValue(undefined);

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable onRetryGatewayConnection={retryConnection} />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.getByRole("region", { name: "主观交易画布（图表）" }).className).toContain("workspace-canvas--empty");
    expect(screen.getByText("BTCUSDT · 1小时")).toBeTruthy();
    expect(screen.getByText("行情恢复后会在这里显示 K 线")).toBeTruthy();
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
    expect(screen.queryByTestId("chart-data")).toBeNull();
    expect(screen.queryByText(/错误|失败|异常/)).toBeNull();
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
    setResolvedSnapshotRequests();
    mocks.loadMarketDetail.mockRejectedValueOnce(new Error("Binance live data is unavailable."));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    expect(await screen.findByText("当前交易对的行情暂不可用。请重试连接。")).toBeTruthy();
    expect(screen.getByLabelText("研究坞")).toBeTruthy();
    expect(screen.queryByTestId("chart-data")).toBeNull();
    expect(screen.queryByText(/错误|失败|异常/)).toBeNull();
    expect(screen.queryByTestId("market-freshness")).toBeNull();
    expect(screen.queryByTestId("market-unavailable-cause")).toBeNull();
  });

  it("draws the chart when the current symbol's request failed but the bars are loaded", async () => {
    setResolvedSnapshotRequests({ points: [LOADED_BAR] });
    mocks.loadMarketDetail.mockRejectedValueOnce(new Error("Binance live data is unavailable."));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    expect(screen.getByTestId("chart-data").textContent).toBe("BTCUSDT:100");
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
    expect(screen.queryByTestId("market-unavailable-detail")).toBeNull();
    await waitFor(() => expect(screen.getByTestId("market-freshness").textContent).toBe("当前交易对实时行情暂不可用"));
    expect(screen.getByTestId("retry-market")).toBeTruthy();
    expect(screen.queryByTestId("chart-notice")).toBeNull();
  });

  it("shows the diagnostics detail as the cause when the source itself failed", async () => {
    setResolvedSnapshotRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable marketUnavailableDetail="行情探测请求超时" />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.getByTestId("market-unavailable-detail").textContent).toBe(
      "实时行情暂不可用。请检查网关与 Binance 连接后重试。",
    );
    expect(screen.getByTestId("market-unavailable-cause").textContent).toBe(
      "诊断：行情探测请求超时，网络或系统代理不通时常见",
    );
  });

  it("names the gateway when the gateway itself is unreachable", async () => {
    setResolvedSnapshotRequests();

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
    setResolvedSnapshotRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" gatewayFailure="auth" />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.getByTestId("market-unavailable-detail").textContent).toContain("本地 token 不被网关接受");
    expect(screen.getByTestId("market-unavailable-detail").textContent).toContain("重新启动 Prophex");
    expect(screen.queryByTestId("market-freshness")).toBeNull();
  });

  it("keeps the loaded bars when the gateway goes away mid-session", async () => {
    setResolvedSnapshotRequests({ points: [LOADED_BAR] });

    render(<WorkspacePage selectedSymbolId="BTCUSDT" gatewayFailure="unreachable" />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    expect(screen.getByTestId("chart-data").textContent).toBe("BTCUSDT:100");
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
    expect(screen.queryByTestId("market-unavailable-detail")).toBeNull();
    const startButton = await screen.findByRole("button", { name: "开始分析" });
    expect((startButton as HTMLButtonElement).disabled).toBe(true);
  });

  it("still takes over the canvas when the source is down and there is nothing to draw", async () => {
    setResolvedSnapshotRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable />, {
      wrapper: createTaskStatusWrapper(),
    });

    expect(await screen.findByLabelText("行情连接状态")).toBeTruthy();
    expect(screen.getByText(MARKET_UNAVAILABLE_NOTICE.title)).toBeTruthy();
    expect(screen.getByTestId("market-unavailable-detail").textContent).toBe(
      "实时行情暂不可用。请检查网关与 Binance 连接后重试。",
    );
    expect(screen.queryByTestId("chart-data")).toBeNull();
    expect(screen.queryByTestId("chart-notice")).toBeNull();
    expect(screen.queryByTestId("market-freshness")).toBeNull();
  });

  it("keeps drawing the bars it already has when only the source is down", async () => {
    setResolvedSnapshotRequests({ points: [LOADED_BAR] });

    render(<WorkspacePage selectedSymbolId="BTCUSDT" marketUnavailable marketUnavailableDetail="行情探测请求超时" />, {
      wrapper: createTaskStatusWrapper(),
    });

    const freshness = await screen.findByTestId("market-freshness");
    expect(freshness.textContent).toBe("行情源不可用 · 探测超时");
    expect(screen.getByTestId("retry-market")).toBeTruthy();
    await waitFor(() => expect(screen.getByTestId("chart-data").textContent).toBe("BTCUSDT:100"), { timeout: 3_000 });
    expect(screen.queryByLabelText("行情连接状态")).toBeNull();
    expect(screen.queryByTestId("market-unavailable-detail")).toBeNull();
    expect(screen.queryByTestId("retry-connection")).toBeNull();
    expect(screen.queryByText(/错误|失败|异常/)).toBeNull();
    expect(screen.queryByTestId("chart-notice")).toBeNull();
  });
});

describe("WorkspacePage proxy & Clash diagnostics over cached candles", () => {
  function setupCachedWorkspace() {
    resolveWorkspaceRequests(mocks);
    mocks.loadMarketChart.mockResolvedValue({
      symbol: "BTCUSDT",
      timeframe: "1h",
      points: [LOADED_BAR],
      data_source: "cached",
      market_available: false,
      status_message: null,
      snapshot_at: null,
      status_code: null,
      refreshed_at: "2026-09-17T09:00:00Z",
      coverage: { missing: [] },
    });
    mocks.loadMarketDetail.mockResolvedValue({
      symbol: "BTCUSDT",
      header: { title: "BTCUSDT", meta: "" },
      market: { price: "--", badges: [], levels: [] },
      data_source: "cached",
      market_available: false,
      status_message: null,
      snapshot_at: null,
      status_code: null,
      refreshed_at: null,
    });
  }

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
      { wrapper: createTaskStatusWrapper() },
    );

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    const trigger = screen.getByTestId("market-freshness");
    expect(trigger.textContent).toBe("最近快照 · 未开系统代理");
    expect(trigger.getAttribute("aria-expanded")).toBe("false");

    const startButton = await screen.findByRole("button", { name: "开始分析" });
    expect((startButton as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("未检测到系统代理，开启系统代理并重试后即可启动分析")).toBeTruthy();

    fireEvent.click(trigger);
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    const popover = screen.getByTestId("market-freshness-popover");
    expect(popover.textContent).toContain("直连（未检测到系统代理）");
    expect(popover.textContent).toContain("HTTP / 混合端口");

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByTestId("market-freshness-popover")).toBeNull());
    expect(document.activeElement).toBe(trigger);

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
      { wrapper: createTaskStatusWrapper() },
    );

    expect(await screen.findByTestId("chart-data")).toBeTruthy();
    expect(screen.getByTestId("market-freshness").textContent).toBe("最近快照 · 本地代理未响应");
    expect(await screen.findByText("本机系统代理未响应，检查代理软件运行状态并重试后即可启动分析")).toBeTruthy();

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
    expect(screen.getByText("当前代理节点连接超时，切换代理节点并重试后即可启动分析")).toBeTruthy();
  });
});

describe("WorkspacePage request cancellation", () => {
  function captureRequests() {
    mocks.chartRequests.length = 0;
    mocks.loadMarketChart.mockImplementation(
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
      status_code: null,
      snapshot_at: null,
      refreshed_at: null,
    }));
    mocks.loadReports.mockResolvedValue({ items: [], total: 0 });
    mocks.loadSettings.mockResolvedValue(settingsResponse());
    mocks.loadActiveTask.mockResolvedValue(null);
  }

  it("cancels and ignores an old symbol chart response", async () => {
    captureRequests();

    const view = render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });
    await waitFor(() => expect(mocks.chartRequests).toHaveLength(2));
    expect(mocks.chartRequests[0]?.options.fill).toBe(false);
    const btcRequest = mocks.chartRequests[1]!;
    expect(btcRequest.options.fill).not.toBe(false);

    view.rerender(<WorkspacePage selectedSymbolId="ETHUSDT" />);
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
            quote_volume: null,
            trade_count: null,
            taker_buy_base_volume: null,
            taker_buy_quote_volume: null,
          },
        ],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: { missing: [] },
        status_code: null,
        refreshed_at: null,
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
            quote_volume: null,
            trade_count: null,
            taker_buy_base_volume: null,
            taker_buy_quote_volume: null,
          },
        ],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: { missing: [] },
        status_code: null,
        refreshed_at: null,
      });
    });
    expect(screen.getByTestId("chart-data").textContent).toBe("ETHUSDT:200");
  });

  it("cancels and ignores an old timeframe history response", async () => {
    captureRequests();

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });
    await waitFor(() => expect(mocks.chartRequests).toHaveLength(2));
    await act(async () => {
      mocks.chartRequests[1]!.resolve({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: [
          {
            ts: "2026-07-18T01:00:00Z",
            open: "100",
            high: "101",
            low: "99",
            close: "100",
            volume: "1",
            quote_volume: null,
            trade_count: null,
            taker_buy_base_volume: null,
            taker_buy_quote_volume: null,
          },
        ],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: { missing: [] },
        status_code: null,
        refreshed_at: null,
      });
    });

    await act(async () => {
      void mocks.loadOlderBars?.();
    });
    await waitFor(() => expect(mocks.chartRequests).toHaveLength(3));
    const historyRequest = mocks.chartRequests[2]!;

    fireEvent.click(screen.getByTestId("timeframe-4h"));
    await waitFor(() => expect(mocks.chartRequests).toHaveLength(5));
    expect(historyRequest.signal?.aborted).toBe(true);
    expect(mocks.chartRequests[3]?.options.fill).toBe(false);
    expect(mocks.chartRequests[4]?.options.fill).not.toBe(false);

    await act(async () => {
      mocks.chartRequests[3]!.resolve({
        symbol: "BTCUSDT",
        timeframe: "4h",
        points: [
          {
            ts: "2026-07-18T04:00:00Z",
            open: "400",
            high: "401",
            low: "399",
            close: "400",
            volume: "1",
            quote_volume: null,
            trade_count: null,
            taker_buy_base_volume: null,
            taker_buy_quote_volume: null,
          },
        ],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: { missing: [] },
        status_code: null,
        refreshed_at: null,
      });
    });
    expect(screen.getByTestId("chart-data").textContent).toBe("BTCUSDT:400");

    await act(async () => {
      historyRequest.resolve({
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
            quote_volume: null,
            trade_count: null,
            taker_buy_base_volume: null,
            taker_buy_quote_volume: null,
          },
        ],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: { missing: [] },
        status_code: null,
        refreshed_at: null,
      });
    });
    expect(screen.getByTestId("chart-data").textContent).toBe("BTCUSDT:400");
  });
});

describe("WorkspacePage notice slot", () => {
  it("hands the strip both facts when the gateway is simply down", async () => {
    mocks.loadMarketChart.mockRejectedValue(new Error("offline"));
    mocks.loadChartAssets.mockRejectedValue(new Error("offline"));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    await waitFor(() => {
      const notice = factText(captured.notice);
      expect(notice).toContain("没取到");
      expect(notice).toContain("图层工作区这次没读到");
    });
  });

  it("still shows the layer sentence on its own when the chart succeeded", async () => {
    mocks.loadChartAssets.mockRejectedValue(new Error("offline"));

    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });

    await waitFor(() => {
      expect(factText(captured.notice)).toContain("图层工作区这次没读到");
    });
    expect(factText(captured.notice)).not.toContain("没取到");
  });

  it("keeps the disconnected fallback silent: it auto-retries, so no fake failure notice", async () => {
    vi.useFakeTimers();
    render(<WorkspacePage selectedSymbolId="BTCUSDT" />, { wrapper: createTaskStatusWrapper() });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(mocks.loadMarketChart).toHaveBeenCalled();

    mocks.loadMarketChart.mockRejectedValue(new Error("offline"));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3_000);
    });

    expect(screen.queryByTestId("retry-market")).toBeNull();
  });
});
