import { act, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { factText } from "@/ui/testing/error-fact-assertions";

// hook 级测试：只 mock 网络客户端，子 hook 的组合关系跑真实实现。
const mocks = vi.hoisted(() => ({
  loadMarketChart: vi.fn(),
  loadMarketDetail: vi.fn(),
  loadSettings: vi.fn(),
  loadReports: vi.fn(),
  loadReportDetail: vi.fn(),
  deleteReport: vi.fn(),
  loadActiveTask: vi.fn(),
  loadTask: vi.fn(),
  loadTaskEvents: vi.fn(),
  createTask: vi.fn(),
  cancelTask: vi.fn(),
  loadChartAssets: vi.fn(),
  createChartAsset: vi.fn(),
  updateChartAsset: vi.fn(),
  deleteChartAsset: vi.fn(),
  loadChartPreferences: vi.fn(),
  saveChartPreference: vi.fn(),
}));

vi.mock("@/ui/domains/workspace/market-client", () => ({
  loadMarketChart: mocks.loadMarketChart,
  loadMarketDetail: mocks.loadMarketDetail,
}));

vi.mock("@/ui/domains/settings/settings-client", () => ({
  loadSettings: mocks.loadSettings,
}));

vi.mock("@/ui/domains/report/report-client", () => ({
  loadReports: mocks.loadReports,
  loadReportDetail: mocks.loadReportDetail,
  deleteReport: mocks.deleteReport,
}));

vi.mock("@/ui/domains/workspace/task-client", () => ({
  createTask: mocks.createTask,
  cancelTask: mocks.cancelTask,
  loadActiveTask: mocks.loadActiveTask,
  loadTask: mocks.loadTask,
  loadTaskEvents: mocks.loadTaskEvents,
}));

vi.mock("@/ui/domains/workspace/chart-objects-client", () => ({
  createChartAsset: mocks.createChartAsset,
  deleteChartAsset: mocks.deleteChartAsset,
  loadChartAssets: mocks.loadChartAssets,
  updateChartAsset: mocks.updateChartAsset,
}));

vi.mock("@/ui/domains/workspace/chart-workspace-client", () => ({
  loadChartPreferences: mocks.loadChartPreferences,
  saveChartPreference: mocks.saveChartPreference,
}));

import { useWorkspaceController } from "./useWorkspaceController";
import { createControllerTestWrapper } from "./use-workspace-controller-test-wrapper";
import { CHART_DISPLAY_LIMIT } from "./workspace-controller-utils";

const BTC = "BTCUSDT";
const ETH = "ETHUSDT";

function reportRecord(reportId: string, symbol: string = BTC) {
  return {
    report_id: reportId,
    task_id: `task_${reportId}`,
    symbol,
    status: "completed" as const,
    output_language: "zh-CN" as const,
    created_at: "2026-09-13T00:00:00Z",
    updated_at: "2026-09-13T00:00:00Z",
  };
}

/** 列表信封：`total` 与 `items` 同源——夹具默认"没有更多"，要翻页的用例自己给大值。 */
const reportPage = (items: Array<ReturnType<typeof reportRecord>>, total = items.length) => ({ items, total });

function taskRecord(overrides: Record<string, unknown> = {}) {
  return {
    task_id: "t1",
    symbol: BTC,
    status: "running",
    finished_at: null,
    report_id: null,
    ...overrides,
  };
}

function renderController(initialSymbol: string = BTC, warmupBars: number = 0) {
  return renderHook(
    ({ selectedSymbolId }: { selectedSymbolId: string }) =>
      useWorkspaceController({ isActive: true, selectedSymbolId, warmupBars }),
    { initialProps: { selectedSymbolId: initialSymbol }, wrapper: createControllerTestWrapper() },
  );
}
describe("useWorkspaceController", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.loadMarketChart.mockImplementation((symbol: string, timeframe: string) =>
      Promise.resolve({
        symbol,
        timeframe,
        points: [],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
      }),
    );
    mocks.loadMarketDetail.mockImplementation((symbol: string) =>
      Promise.resolve({
        symbol,
        header: { title: symbol, meta: "" },
        market: { price: "100", badges: [], levels: [] },
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
      }),
    );
    mocks.loadSettings.mockResolvedValue({
      system: { language: "zh-CN" },
      trading_profile: { risk_per_trade_percent: "5" },
      capabilities: { settings_payload_unrecoverable: false },
    });
    mocks.loadReports.mockResolvedValue(reportPage([]));
    mocks.loadReportDetail.mockResolvedValue(null);
    mocks.deleteReport.mockResolvedValue(undefined);
    mocks.loadActiveTask.mockResolvedValue(null);
    mocks.loadTaskEvents.mockResolvedValue([]);
    mocks.loadChartAssets.mockResolvedValue([]);
    mocks.loadChartPreferences.mockResolvedValue([]);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  const detailReads = (reportId: string) =>
    mocks.loadReportDetail.mock.calls.filter(([calledId]) => calledId === reportId).length;

  it("sizes the first chart request with the indicator warm-up", async () => {
    renderController(BTC, 507);
    await waitFor(() =>
      expect(mocks.loadMarketChart).toHaveBeenCalledWith(
        BTC,
        expect.any(String),
        expect.objectContaining({ limit: CHART_DISPLAY_LIMIT + 507 }),
      ),
    );
  });

  it("reads the newest report's detail once when the list arrives", async () => {
    mocks.loadReports.mockResolvedValue(reportPage([reportRecord("r1"), reportRecord("r2")]));
    mocks.loadReportDetail.mockImplementation((reportId: string) => Promise.resolve(reportRecord(reportId)));

    const { result } = renderController();
    await waitFor(() => expect(result.current.reports.visibleReport?.report_id).toBe("r1"));

    expect(detailReads("r1")).toBe(1);
  });

  it("counts the report list as read back only for the symbol whose answer arrived", async () => {
    mocks.loadReports.mockResolvedValue(reportPage([reportRecord("r1")]));
    const { result, rerender } = renderController();
    await waitFor(() => expect(result.current.reports.reportsLoaded).toBe(true));

    rerender({ selectedSymbolId: ETH });
    expect(result.current.reports.reportsLoaded).toBe(false);
    await waitFor(() => expect(result.current.reports.reportsLoaded).toBe(true));
  });

  it("treats an answered task probe as different from one that never asked", async () => {
    mocks.loadActiveTask.mockResolvedValue(null);
    const { result, rerender } = renderController();
    await waitFor(() => expect(result.current.task.taskConfirmed).toBe(true));

    rerender({ selectedSymbolId: ETH });
    expect(result.current.task.taskConfirmed).toBe(false);
    await waitFor(() => expect(result.current.task.taskConfirmed).toBe(true));
  });

  it("tries a failed report detail once, not on every render", async () => {
    mocks.loadReports.mockResolvedValue(reportPage([reportRecord("r1")]));
    mocks.loadReportDetail.mockRejectedValue(new Error("gateway down"));
    const { result, rerender } = renderController();
    await waitFor(() => expect(factText(result.current.reports.reportDetailError)).toContain("报告详情"));

    const calls = mocks.loadReportDetail.mock.calls.length;
    rerender({ selectedSymbolId: BTC });
    rerender({ selectedSymbolId: BTC });
    await act(async () => {
      await Promise.resolve();
    });

    expect(mocks.loadReportDetail.mock.calls.length).toBe(calls);
  });

  it("drops the previous symbol's list failure when the symbol changes", async () => {
    mocks.loadReports.mockRejectedValueOnce(new Error("gateway down"));
    const { result, rerender } = renderController();
    await waitFor(() => expect(factText(result.current.reports.reportsError)).toContain("报告列表"));

    act(() => {
      rerender({ selectedSymbolId: ETH });
    });
    expect(result.current.reports.reportsError).toBeNull();
    expect(result.current.reports.reportsLoaded).toBe(false);
    await act(async () => {
      await Promise.resolve();
    });
  });

  it("auto-selects the newest report without taking over the analysis tab", async () => {
    mocks.loadReports.mockResolvedValue(reportPage([reportRecord("r1"), reportRecord("r2")]));
    mocks.loadReportDetail.mockImplementation((reportId: string) => Promise.resolve(reportRecord(reportId)));

    const { result } = renderController();
    expect(result.current.ui.researchTab).toBe("analysis");

    await waitFor(() => expect(result.current.reports.selectedReportId).toBe("r1"));
    await waitFor(() => expect(result.current.reports.visibleReport?.report_id).toBe("r1"));
    expect(mocks.loadReports).toHaveBeenCalledWith({ symbol: BTC, limit: 100 });
    // 自动选中只换内容，不抢页签；显式打开报告才切到报告页。
    expect(result.current.ui.researchTab).toBe("analysis");
    act(() => result.current.reports.openReportFromChart("r1"));
    expect(result.current.ui.researchTab).toBe("report");
  });

  it("notifies after a report is deleted", async () => {
    mocks.loadReports.mockResolvedValue(reportPage([reportRecord("r1")]));
    mocks.loadReportDetail.mockResolvedValue(reportRecord("r1"));
    mocks.deleteReport.mockResolvedValue(undefined);

    const { result } = renderController();
    await waitFor(() => expect(result.current.reports.visibleReport?.report_id).toBe("r1"));

    await act(async () => {
      await result.current.reports.deleteReport("r1");
    });

    expect(screen.getByTestId("notification-card").textContent).toContain("报告已删除");
  });

  it("clears a delete failure from the previous symbol when the symbol changes", async () => {
    mocks.loadReports.mockImplementation((options: { symbol?: string }) =>
      Promise.resolve(reportPage([reportRecord("r1", options.symbol ?? BTC)])),
    );
    mocks.loadReportDetail.mockImplementation((reportId: string) => Promise.resolve(reportRecord(reportId)));
    mocks.deleteReport.mockRejectedValue(new Error("报告正在被分析任务占用"));

    const { result, rerender } = renderController();
    await waitFor(() => expect(result.current.reports.visibleReport?.report_id).toBe("r1"));

    await act(async () => {
      await result.current.reports.deleteReport("r1");
    });
    expect(screen.getByTestId("notification-card").textContent).toContain("报告正在被分析任务占用");

    await act(async () => {
      rerender({ selectedSymbolId: ETH });
    });

    await waitFor(() => expect(screen.queryAllByTestId("notification-card")).toHaveLength(0));
  });

  it("clears the selected reference report when the symbol changes mid-flight", async () => {
    mocks.loadReports.mockImplementation((options: { symbol?: string }) =>
      Promise.resolve(reportPage([reportRecord("r1", options.symbol ?? BTC)])),
    );
    mocks.loadReportDetail.mockImplementation((reportId: string) =>
      reportId === "ref1" ? new Promise(() => undefined) : Promise.resolve(reportRecord(reportId)),
    );

    const { result, rerender } = renderController();
    await waitFor(() => expect(result.current.reports.visibleReport?.report_id).toBe("r1"));

    await act(async () => {
      result.current.analysis.selectReferenceReport("ref1");
    });
    expect(result.current.reports.referenceReportId).toBe("ref1");

    await act(async () => {
      rerender({ selectedSymbolId: ETH });
    });

    expect(result.current.reports.referenceReportId).toBe("");
  });

  it("never re-reads the detail of a report that was just deleted", async () => {
    mocks.loadReports
      .mockResolvedValueOnce(reportPage([reportRecord("r1"), reportRecord("r2")]))
      .mockImplementation(() => new Promise(() => undefined));
    mocks.loadReportDetail.mockImplementation((reportId: string) => Promise.resolve(reportRecord(reportId)));

    const { result } = renderController();
    await waitFor(() => expect(result.current.reports.visibleReport?.report_id).toBe("r1"));

    const readsBeforeDelete = detailReads("r1");
    expect(readsBeforeDelete).toBe(1);

    await act(async () => {
      await result.current.reports.deleteReport("r1");
    });

    expect(result.current.reports.visibleReport).toBeNull();
    expect(detailReads("r1")).toBe(readsBeforeDelete);
  });

  it("says it could not confirm the running task, and clears it on the next symbol", async () => {
    mocks.loadActiveTask.mockRejectedValueOnce(new Error("gateway is unreachable")).mockResolvedValue(null);

    const { result, rerender } = renderController();

    await waitFor(() => expect(result.current.task.taskProbeNotice).toContain("无法确认是否有进行中的分析任务"));

    await act(async () => {
      rerender({ selectedSymbolId: ETH });
    });
    await waitFor(() => expect(result.current.task.taskProbeNotice).toBeNull());
  });

  it("retries a failed task probe without changing symbols", async () => {
    vi.useFakeTimers();
    try {
      mocks.loadActiveTask.mockRejectedValueOnce(new Error("gateway is unreachable")).mockResolvedValue(null);
      const { result } = renderController();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(0);
      });
      expect(result.current.task.taskProbeNotice).toContain("无法确认是否有进行中的分析任务");
      expect(result.current.task.taskConfirmed).toBe(false);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(5_000);
      });
      expect(mocks.loadActiveTask).toHaveBeenCalledTimes(2);
      expect(result.current.task.taskConfirmed).toBe(true);
      expect(result.current.task.taskProbeNotice).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("polls the active task and re-reads the report list once it finishes", async () => {
    vi.useFakeTimers();
    mocks.loadActiveTask.mockResolvedValue(taskRecord());
    mocks.loadReports.mockImplementation(() => Promise.resolve(reportPage([reportRecord("r1")])));
    mocks.loadReportDetail.mockImplementation((reportId: string) => Promise.resolve(reportRecord(reportId)));
    mocks.loadTask.mockResolvedValue(taskRecord());

    const { result } = renderController();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(result.current.ui.researchTab).toBe("analysis");

    expect(mocks.loadTask).toHaveBeenCalledWith("t1", expect.objectContaining({ signal: expect.any(AbortSignal) }));
    const pollsAfterMount = mocks.loadTask.mock.calls.length;
    expect(pollsAfterMount).toBeGreaterThan(0);
    expect(detailReads("r1")).toBe(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });
    expect(mocks.loadTask.mock.calls.length).toBeGreaterThan(pollsAfterMount);

    const listReadsBeforeFinish = mocks.loadReports.mock.calls.length;
    mocks.loadTask.mockResolvedValue(
      taskRecord({ status: "completed", report_id: "r1", finished_at: "2026-09-13T00:10:00Z" }),
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_000);
    });
    expect(mocks.loadReports.mock.calls.length).toBeGreaterThan(listReadsBeforeFinish);
    expect(result.current.ui.researchTab).toBe("report");
    expect(result.current.reports.selectedReportId).toBe("r1");

    expect(detailReads("r1")).toBe(2);
  });

  it("keeps a failed report list as its own state instead of an empty list", async () => {
    mocks.loadReports.mockRejectedValue(new Error("gateway is unreachable"));

    const { result } = renderController();

    await waitFor(() => expect(result.current.reports.reportsError).not.toBeNull());
    expect(result.current.reports.reports).toEqual([]);
    expect(result.current.reports.selectedReportId).toBe("");
  });

  it("withdraws the reference selection when the report list read fails", async () => {
    mocks.loadReports.mockResolvedValue(reportPage([reportRecord("r1")]));
    const { result } = renderController();
    await waitFor(() => expect(result.current.reports.referenceReports).toHaveLength(1));

    act(() => result.current.analysis.selectReferenceReport("r1"));
    expect(result.current.reports.referenceReportId).toBe("r1");

    mocks.loadReports.mockRejectedValue(new Error("gateway is unreachable"));
    act(() => result.current.reports.retryReports());

    await waitFor(() => expect(result.current.reports.referenceReportId).toBe(""));

    mocks.createTask.mockResolvedValue(taskRecord());
    await act(async () => {
      await result.current.analysis.startAnalysis();
    });
    expect(mocks.createTask).toHaveBeenCalledWith(expect.objectContaining({ reference_report_id: null }));
  });

  it("sends the analysis payload without any technical-options selector", async () => {
    //：那一组"这次要哪几项"的开关删掉了（网关侧连字段一起删）。这条守的是**另一端**——
    // 载荷里不该再冒出那个键：留着它，网关那边是 `extra="forbid"`，请求会被整条拒掉。
    mocks.createTask.mockResolvedValue(taskRecord());
    const { result } = renderController();

    act(() => {
      void result.current.analysis.startAnalysis();
    });

    await waitFor(() => expect(mocks.createTask).toHaveBeenCalled());
    const payload: Record<string, unknown> | undefined = mocks.createTask.mock.calls[0]?.[0];
    expect(payload).toBeDefined();
    expect(payload).not.toHaveProperty("technical_options");
  });

  it("sends the selected reference report in the analysis payload", async () => {
    // 上一条的对照：没有这条，`reference_report_id: null` 那个断言会因为"根本没接上"而常绿。
    mocks.loadReports.mockResolvedValue(reportPage([reportRecord("r1")]));
    mocks.createTask.mockResolvedValue(taskRecord());
    const { result } = renderController();
    await waitFor(() => expect(result.current.reports.referenceReports).toHaveLength(1));

    act(() => result.current.analysis.selectReferenceReport("r1"));
    act(() => {
      void result.current.analysis.startAnalysis();
    });

    await waitFor(() =>
      expect(mocks.createTask).toHaveBeenCalledWith(expect.objectContaining({ reference_report_id: "r1" })),
    );
  });

  it("drops a selected reference once a successful refresh no longer offers it", async () => {
    mocks.loadReports.mockResolvedValue(reportPage([reportRecord("r1")]));
    const { result } = renderController();
    await waitFor(() => expect(result.current.reports.referenceReports).toHaveLength(1));
    act(() => result.current.analysis.selectReferenceReport("r1"));
    expect(result.current.reports.referenceReportId).toBe("r1");
    mocks.loadReports.mockResolvedValue(reportPage([reportRecord("r2")]));
    await act(async () => {
      result.current.reports.retryReports();
      await Promise.resolve();
    });
    await waitFor(() => expect(result.current.reports.referenceReportId).toBe(""));
  });

  it("surfaces a failed report detail without leaving a stale copy on screen", async () => {
    mocks.loadReports.mockResolvedValue(reportPage([reportRecord("r1")]));
    mocks.loadReportDetail.mockRejectedValue(new Error("report detail is unavailable"));

    const { result } = renderController();

    await waitFor(() => expect(result.current.reports.reportDetailError).not.toBeNull());
    expect(result.current.reports.visibleReport).toBeNull();
  });

  it("aborts the previous symbol's in-flight report detail request", async () => {
    const signals: Array<AbortSignal | undefined> = [];
    mocks.loadReports.mockImplementation((options: { symbol?: string }) =>
      Promise.resolve(reportPage([reportRecord("r1", options.symbol ?? BTC)])),
    );
    mocks.loadReportDetail.mockImplementation((_reportId: string, options?: { signal?: AbortSignal }) => {
      signals.push(options?.signal);
      return new Promise(() => undefined);
    });

    const { rerender } = renderController();
    await waitFor(() => expect(signals.length).toBeGreaterThan(0));

    await act(async () => {
      rerender({ selectedSymbolId: ETH });
    });

    expect(signals[0]?.aborted).toBe(true);
  });
});
