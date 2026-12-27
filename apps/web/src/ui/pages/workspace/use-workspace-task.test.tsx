import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GATEWAY_STATUS_EVENT } from "@/ui/lib/use-polling";

const mocks = vi.hoisted(() => ({
  loadActiveTask: vi.fn(),
  loadTask: vi.fn(),
  loadTaskEvents: vi.fn(),
}));

vi.mock("@/ui/domains/workspace/task-client", () => ({
  loadActiveTask: mocks.loadActiveTask,
  loadTask: mocks.loadTask,
  loadTaskEvents: mocks.loadTaskEvents,
}));

vi.mock("@/ui/streams/task-status-context", () => ({
  useTaskStatusUpdater: () => vi.fn(),
}));

import type { TaskResponse } from "@/ui/domains/workspace/task-client";
import { useWorkspaceTask } from "./use-workspace-task";

function makeTerminalTask(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    task_id: "task_fast_1",
    symbol: "BTCUSDT",
    output_language: "zh-CN",
    status: "completed",
    workflow_snapshot: {
      core_steps: ["technical", "sentiment", "debate", "judge"],
      role_profile_id: "long_short_split",
      debate_rounds: 1,
      include_evaluator: true,
    },
    active_stage: null,
    stage_progress: {
      completed_stages: 6,
      total_stages: 6,
      current_index: 6,
      current_label: null,
      current_note: null,
      current_elapsed_ms: 500,
      last_completed_label: "evaluator",
      completed_labels: ["data_gathering", "technical_facts", "technical", "evaluator"],
      degraded_labels: [],
      active_labels: [],
      current_started_at: null,
    },
    report_id: "rpt_fast_1",
    error: null,
    created_at: "2026-10-01T00:00:00Z",
    updated_at: "2026-10-01T00:00:02Z",
    queued_at: null,
    started_at: "2026-10-01T00:00:00Z",
    finished_at: "2026-10-01T00:00:02Z",
    cancel_requested_at: null,
    restart_count: 0,
    queue_position: null,
    queue_capacity: 1,
    estimated_wait_seconds: null,
    risk_per_trade: null,
    ...overrides,
  };
}

describe("useWorkspaceTask", () => {
  beforeEach(() => {
    mocks.loadActiveTask.mockReset();
    mocks.loadTask.mockReset();
    mocks.loadTaskEvents.mockReset();
    mocks.loadActiveTask.mockResolvedValue(null);
    mocks.loadTaskEvents.mockResolvedValue([]);
  });

  afterEach(() => {
    window.dispatchEvent(new CustomEvent(GATEWAY_STATUS_EVENT, { detail: true }));
    vi.useRealTimers();
  });

  it("notifies onTaskSettled once when startAnalysis sets an already-terminal task", async () => {
    const onTaskSettled = vi.fn();
    const { result, rerender } = renderHook(() => useWorkspaceTask({ selectedSymbolId: "BTCUSDT", onTaskSettled }));
    await waitFor(() => expect(result.current.group.taskConfirmed).toBe(true));

    const settled = makeTerminalTask();
    act(() => {
      result.current.setTask(settled);
    });

    await waitFor(() => expect(onTaskSettled).toHaveBeenCalledWith("rpt_fast_1", "completed"));
    rerender();
    expect(onTaskSettled).toHaveBeenCalledTimes(1);
  });

  it("loads recorded stage events when a task settles in failed state", async () => {
    mocks.loadTaskEvents.mockResolvedValue([
      {
        seq: 1,
        event_type: "stage_failed",
        task_id: "task_fail_1",
        session_id: "session_1",
        created_at: "2026-10-01T00:00:03Z",
        payload: { stage_id: "final_report", error: "provider_timeout" },
      },
    ]);
    const onTaskSettled = vi.fn();
    const { result } = renderHook(() => useWorkspaceTask({ selectedSymbolId: "BTCUSDT", onTaskSettled }));
    await waitFor(() => expect(result.current.group.taskConfirmed).toBe(true));

    act(() => {
      result.current.setTask(
        makeTerminalTask({
          task_id: "task_fail_1",
          status: "failed",
          report_id: "rpt_partial_1",
          error: "task execution failed: RuntimeError: FinalReporter stage failed",
        }),
      );
    });

    await waitFor(() => expect(mocks.loadTaskEvents).toHaveBeenCalledWith("task_fail_1", 0));
    await waitFor(() => expect(result.current.group.taskEvents).toHaveLength(1));
    expect(onTaskSettled).toHaveBeenCalledWith("rpt_partial_1", "failed");
  });

  it("polls a running task every 2s and pauses it while the gateway is offline", async () => {
    vi.useFakeTimers();
    const runningTask = makeTerminalTask({
      task_id: "task_running_1",
      status: "running",
      report_id: null,
      finished_at: null,
    });
    mocks.loadActiveTask.mockResolvedValue(runningTask);
    mocks.loadTask.mockResolvedValue(runningTask);
    const onTaskSettled = vi.fn();
    const { unmount } = renderHook(() => useWorkspaceTask({ selectedSymbolId: "BTCUSDT", onTaskSettled }));

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(mocks.loadTask).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_999);
    });
    expect(mocks.loadTask).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(mocks.loadTask).toHaveBeenCalledTimes(2);

    window.dispatchEvent(new CustomEvent(GATEWAY_STATUS_EVENT, { detail: false }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6_000);
    });
    expect(mocks.loadTask).toHaveBeenCalledTimes(2);

    window.dispatchEvent(new CustomEvent(GATEWAY_STATUS_EVENT, { detail: true }));
    await act(async () => {
      await Promise.resolve();
    });
    expect(mocks.loadTask).toHaveBeenCalledTimes(3);
    unmount();
  });

  it("retries a failed active-task probe after 5s", async () => {
    vi.useFakeTimers();
    mocks.loadActiveTask.mockRejectedValueOnce(new Error("gateway unreachable")).mockResolvedValueOnce(null);
    const onTaskSettled = vi.fn();
    const { result, unmount } = renderHook(() => useWorkspaceTask({ selectedSymbolId: "BTCUSDT", onTaskSettled }));

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(mocks.loadActiveTask).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(4_999);
    });
    expect(mocks.loadActiveTask).toHaveBeenCalledTimes(1);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1);
    });
    expect(mocks.loadActiveTask).toHaveBeenCalledTimes(2);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(result.current.group.taskConfirmed).toBe(true);
    unmount();
  });
});
