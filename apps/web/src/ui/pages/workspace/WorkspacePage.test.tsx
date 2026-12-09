import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { WorkspacePage } from "./WorkspacePage";
import { createWorkspacePageWrapper as createTaskStatusWrapper } from "./workspace-page-test-wrapper";
import { settingsResponse } from "../settings/settings-response-test-helper";
import { resolveWorkspaceRequests } from "./workspace-requests-test-helper";
// 纯类型导入：给下面的 mock 借真实签名用。类型在编译期被擦除，所以不会把模块真的拉进来
// （`vi.hoisted` 毕竟跑在 import 之前）——而这一点正是关键：**裸 `vi.fn()` 会让夹具逃过检查**。
import type { loadMarketChart, loadMarketDetail } from "./market-client";
import type { deleteReport, loadReportDetail, loadReports } from "./report-client";
import type { cancelTask, createTask, loadActiveTask, loadTask, loadTaskEvents } from "./task-client";
import type { loadSettings } from "../settings/settings-client";

const mocks = vi.hoisted(() => ({
  referenceRequests: [] as Array<{
    symbol?: string;
    resolve: (value: unknown) => void;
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
      });
      mocks.loadMarketDetail.mockResolvedValue({
        symbol: "BTCUSDT",
        header: { title: "BTCUSDT", meta: "" },
        market: { price: "100", badges: [], levels: [] },
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: "2026-09-17T09:00:00Z",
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
    mocks.loadActiveTask.mockResolvedValue({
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
    });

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
