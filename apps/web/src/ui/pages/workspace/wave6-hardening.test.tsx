import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const marketMocks = vi.hoisted(() => ({
  loadMarketChart: vi.fn(),
  loadMarketDetail: vi.fn(),
  loadSettings: vi.fn(),
}));

const taskMocks = vi.hoisted(() => ({
  loadActiveTask: vi.fn(),
  loadTask: vi.fn(),
  loadTaskEvents: vi.fn(),
}));

const streamMock = vi.hoisted(() => ({
  useMarketStream: vi.fn(),
}));

vi.mock("@/ui/domains/workspace/market-client", () => ({
  loadMarketChart: marketMocks.loadMarketChart,
  loadMarketDetail: marketMocks.loadMarketDetail,
}));

vi.mock("@/ui/domains/settings/settings-client", () => ({
  loadSettings: marketMocks.loadSettings,
}));

vi.mock("@/ui/domains/workspace/task-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/domains/workspace/task-client")>()),
  loadActiveTask: taskMocks.loadActiveTask,
  loadTask: taskMocks.loadTask,
  loadTaskEvents: taskMocks.loadTaskEvents,
}));

vi.mock("@/ui/streams/market-stream-context", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/streams/market-stream-context")>()),
  useMarketStream: streamMock.useMarketStream,
}));

import { useChartPanelSeries } from "@/ui/domains/workspace/chart-panel/use-chart-panel-series";
import { TaskStatusContext } from "@/ui/streams/task-status-context";
import { useWorkspaceMarketData } from "./use-workspace-market-data";
import { useWorkspaceTask } from "./use-workspace-task";
import { chartWindowBars } from "./workspace-controller-utils";

function makePoint(index: number, close = "100") {
  const iso = new Date(Date.UTC(2026, 0, 1) + index * 3_600_000).toISOString();
  return {
    ts: iso,
    open: "100",
    high: "102",
    low: "99",
    close,
    volume: "10",
  };
}

describe("Wave 6 workspace hardening", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    marketMocks.loadSettings.mockResolvedValue({
      system: { language: "zh-CN" },
      model: { model: "deepseek-chat", available_models: ["deepseek-chat"] },
      chat_model: { model: "deepseek-chat", thinking_level: "off" },
      capabilities: { chat_vision_models: [] },
    });
    marketMocks.loadMarketDetail.mockResolvedValue({
      symbol: "BTCUSDT",
      header: { title: "BTCUSDT", meta: "" },
      market: { price: "100", badges: [], levels: [] },
      data_source: "live",
      market_available: true,
      status_message: null,
      snapshot_at: null,
    });
    streamMock.useMarketStream.mockReturnValue({
      status: "connected",
      subscribeChart: () => () => undefined,
      resubscribe: vi.fn(),
    });
  });

  afterEach(() => {
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
    vi.useRealTimers();
  });

  it("updates tail candles in O(1) while preserving existing prefix bar references", () => {
    const initial = [makePoint(0, "100"), makePoint(1, "101"), makePoint(2, "102")];
    const { result, rerender } = renderHook(
      ({ data }) => useChartPanelSeries({ data, dataTimeframe: "1h", timeframe: "1h" }),
      { initialProps: { data: initial } },
    );
    const firstBar = result.current.klineData[0];
    const secondBar = result.current.klineData[1];

    const updatedTail = [initial[0]!, initial[1]!, makePoint(2, "109")];
    rerender({ data: updatedTail });
    expect(result.current.klineData[0]).toBe(firstBar);
    expect(result.current.klineData[1]).toBe(secondBar);
    expect(result.current.klineData[2]?.close).toBe(109);

    const appended = [...updatedTail, makePoint(3, "112")];
    rerender({ data: appended });
    expect(result.current.klineData).toHaveLength(4);
    expect(result.current.klineData[0]).toBe(firstBar);
    expect(result.current.klineData[3]?.close).toBe(112);
  });

  it("preserves outside_auto_fill boundary gaps on 0-bar left pan and unlocks history after returning from settings", async () => {
    const basePoints = [makePoint(10), makePoint(11)];
    marketMocks.loadMarketChart
      .mockResolvedValueOnce({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: basePoints,
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
      })
      .mockResolvedValueOnce({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: basePoints,
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
      })
      .mockResolvedValueOnce({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: [basePoints[0]!],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
        coverage: {
          missing: [
            {
              start: makePoint(5).ts,
              missing: 5,
              reason: "outside_auto_fill",
            },
          ],
        },
      })
      .mockResolvedValueOnce({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: [makePoint(8), makePoint(9), basePoints[0]!],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
      });

    const { result, rerender } = renderHook(
      ({ isActive }) => useWorkspaceMarketData({ isActive, selectedSymbolId: "BTCUSDT", warmupBars: 0 }),
      { initialProps: { isActive: true } },
    );
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(2));

    let firstTry: Awaited<ReturnType<typeof result.current.loadOlderBars>> | undefined;
    await act(async () => {
      firstTry = await result.current.loadOlderBars();
    });
    expect(firstTry?.hasMore).toBe(false);
    expect(result.current.windowCoverage.holes[0]?.reason).toBe("outside_auto_fill");

    let blockedTry: Awaited<ReturnType<typeof result.current.loadOlderBars>> | undefined;
    await act(async () => {
      blockedTry = await result.current.loadOlderBars();
    });
    expect(blockedTry?.hasMore).toBe(false);
    expect(marketMocks.loadMarketChart).toHaveBeenCalledTimes(3);

    rerender({ isActive: false });
    rerender({ isActive: true });
    expect(result.current.historyUnlockToken).toBe(1);

    let unlockedTry: Awaited<ReturnType<typeof result.current.loadOlderBars>> | undefined;
    await act(async () => {
      unlockedTry = await result.current.loadOlderBars();
    });
    expect(unlockedTry?.points).toHaveLength(2);
    expect(unlockedTry?.hasMore).toBe(true);
  });

  it("paginates forward along historical slices instead of jumping straight to real-time when right edge was trimmed", async () => {
    const budget = chartWindowBars(0);
    const recent = Array.from({ length: budget }, (_, idx) => makePoint(1000 + idx));
    const older = Array.from({ length: 100 }, (_, idx) => makePoint(900 + idx));
    const forwardPage = Array.from({ length: 150 }, (_, idx) => makePoint(1000 + budget - 150 + idx));

    marketMocks.loadMarketChart
      .mockResolvedValueOnce({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: recent,
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
      })
      .mockResolvedValueOnce({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: recent,
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
      })
      .mockResolvedValueOnce({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: [...older, recent[0]!],
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
      })
      .mockResolvedValueOnce({
        symbol: "BTCUSDT",
        timeframe: "1h",
        points: forwardPage,
        data_source: "live",
        market_available: true,
        status_message: null,
        snapshot_at: null,
      });

    const { result } = renderHook(() =>
      useWorkspaceMarketData({ isActive: true, selectedSymbolId: "BTCUSDT", warmupBars: 0 }),
    );
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(budget));

    act(() => result.current.setViewportFollowing(false));
    await act(async () => {
      await result.current.loadOlderBars();
    });
    const trimmedNewest = result.current.chart?.points.at(-1)?.ts;
    expect(trimmedNewest).toBe(recent[budget - 101]?.ts);
    expect(result.current.hasNewerBars).toBe(true);

    act(() => result.current.loadNewerBars());
    await waitFor(() => expect(result.current.chart?.points.at(-1)?.ts).toBe(forwardPage.at(-1)?.ts));
    expect(result.current.hasNewerBars).toBe(true);
    const forwardCallArgs = marketMocks.loadMarketChart.mock.calls.at(-1);
    expect(forwardCallArgs?.[2]).toEqual(expect.objectContaining({ endTime: expect.any(String) }));
  });

  it("pauses task polling while document.visibilityState is hidden and resyncs on visible", async () => {
    vi.useFakeTimers();
    const runningTask = {
      task_id: "task_vis",
      symbol: "BTCUSDT",
      output_language: "zh-CN" as const,
      status: "running" as const,
      workflow_snapshot: {
        provider_request_timeout_seconds: 600,
        analysis_global_timeout_seconds: 1800,
        queue_timeout_seconds: 300,
      },
      active_stage: "technical",
      stage_progress: { completed: 1, total: 5, stages: [] },
      report_id: null,
      error: null,
      created_at: "2026-08-01T00:00:00Z",
      updated_at: "2026-08-01T00:00:00Z",
      queued_at: "2026-08-01T00:00:00Z",
      started_at: "2026-08-01T00:00:00Z",
      finished_at: null,
      cancel_requested_at: null,
      restart_count: 0,
      queue_position: null,
      queue_capacity: 2,
      estimated_wait_seconds: null,
    };
    taskMocks.loadActiveTask.mockResolvedValue(runningTask);
    taskMocks.loadTask.mockResolvedValue(runningTask);
    taskMocks.loadTaskEvents.mockResolvedValue([]);

    const onTaskSettled = vi.fn();
    const taskStatusValue = { status: "idle" as const, setStatus: vi.fn() };
    renderHook(() => useWorkspaceTask({ selectedSymbolId: "BTCUSDT", onTaskSettled }), {
      wrapper: ({ children }) => (
        <TaskStatusContext.Provider value={taskStatusValue}>{children}</TaskStatusContext.Provider>
      ),
    });
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(taskMocks.loadTask).toHaveBeenCalledTimes(1);

    Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6_000);
    });
    expect(taskMocks.loadTask).toHaveBeenCalledTimes(1);

    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      await Promise.resolve();
    });
    expect(taskMocks.loadTask).toHaveBeenCalledTimes(2);
  });
});
