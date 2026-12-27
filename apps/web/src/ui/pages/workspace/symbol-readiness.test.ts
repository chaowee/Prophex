import { describe, expect, it } from "vitest";

import { buildSymbolReadiness, type SymbolReadinessInput } from "./symbol-readiness";
import type { TaskResponse } from "@/ui/domains/workspace/task-client";

function task(overrides: Partial<TaskResponse> = {}): TaskResponse {
  return {
    task_id: "t1",
    symbol: "BTCUSDT",
    output_language: "zh-CN",
    status: "running",
    workflow_snapshot: {
      core_steps: ["technical", "sentiment", "debate"],
      role_profile_id: "long_short_split",
      debate_rounds: 1,
      include_evaluator: true,
    },
    active_stage: null,
    stage_progress: {
      completed_stages: 0,
      total_stages: 3,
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
    created_at: "2026-10-22T00:00:00Z",
    updated_at: "2026-10-22T00:01:00Z",
    queued_at: null,
    started_at: "2026-10-22T00:00:00Z",
    finished_at: null,
    cancel_requested_at: null,
    restart_count: 0,
    queue_position: null,
    queue_capacity: 4,
    estimated_wait_seconds: null,
    risk_per_trade: null,
    ...overrides,
  };
}

function input(overrides: Partial<SymbolReadinessInput> = {}): SymbolReadinessInput {
  return {
    symbol: "BTCUSDT",
    seed: { symbol: "BTCUSDT", analysisStatus: "idle", dataSource: "live", marketAvailable: true },
    cachedActiveTask: null,
    task: null,
    taskConfirmed: true,
    taskProbeNotice: null,
    detailSymbol: null,
    detailDataSource: null,
    marketSourceDown: false,
    ...overrides,
  };
}

describe("buildSymbolReadiness", () => {
  it("renders the watchlist seed as the first frame instead of an unknown flash", () => {
    const readiness = buildSymbolReadiness(input({ taskConfirmed: false }));

    expect(readiness.task).toEqual({ kind: "idle" });
    expect(readiness.market).toBe("live");
    expect(readiness.statusLabel).toBe("待启动");
    expect(readiness.canStart).toBe(true);
    expect(readiness.hint).toBeNull();
  });

  it("does not enable the start button while the seed says a task is running", () => {
    const readiness = buildSymbolReadiness(
      input({
        taskConfirmed: false,
        seed: { symbol: "BTCUSDT", analysisStatus: "running", dataSource: "live", marketAvailable: true },
      }),
    );

    expect(readiness.task).toEqual({ kind: "active", task: null });
    expect(readiness.statusLabel).toBe("分析执行中");
    expect(readiness.canStart).toBe(false);
  });

  it("lets a successful probe override a stale running seed", () => {
    const readiness = buildSymbolReadiness(
      input({
        taskConfirmed: true,
        task: null,
        seed: { symbol: "BTCUSDT", analysisStatus: "running", dataSource: "live", marketAvailable: true },
      }),
    );

    expect(readiness.task).toEqual({ kind: "idle" });
    expect(readiness.statusLabel).toBe("待启动");
    expect(readiness.canStart).toBe(true);
  });

  it("keeps a running task that was observed before leaving the symbol", () => {
    const running = task();
    const readiness = buildSymbolReadiness(
      input({
        taskConfirmed: false,
        task: null,
        cachedActiveTask: running,
      }),
    );

    expect(readiness.task).toEqual({ kind: "active", task: running });
    expect(readiness.canStart).toBe(false);
  });

  it("shows the probe failure as unknown with the original notice", () => {
    const readiness = buildSymbolReadiness(
      input({ taskConfirmed: false, taskProbeNotice: "无法确认是否有进行中的分析任务。" }),
    );

    expect(readiness.task).toEqual({ kind: "unknown", notice: "无法确认是否有进行中的分析任务。" });
    expect(readiness.statusLabel).toBe("正在确认任务状态…");
    expect(readiness.canStart).toBe(false);
    expect(readiness.hint).toEqual({ kind: "task_probe_failed", notice: "无法确认是否有进行中的分析任务。" });
  });

  it("lets a fresh cached detail override a stale live seed", () => {
    const readiness = buildSymbolReadiness(input({ detailSymbol: "BTCUSDT", detailDataSource: "cached" }));

    expect(readiness.market).toBe("cached");
    expect(readiness.canStart).toBe(false);
    expect(readiness.hint).toEqual({ kind: "market" });
  });

  it("lets the page-level market-source verdict win over the seed", () => {
    const readiness = buildSymbolReadiness(input({ marketSourceDown: true }));

    expect(readiness.market).toBe("unavailable");
    expect(readiness.canStart).toBe(false);
    expect(readiness.hint).toEqual({ kind: "market" });
  });

  it("stays unknown when there is neither a seed nor a fresh answer", () => {
    const readiness = buildSymbolReadiness(input({ seed: null, taskConfirmed: false }));

    expect(readiness.task).toEqual({ kind: "unknown", notice: null });
    expect(readiness.market).toBe("unknown");
    expect(readiness.statusLabel).toBe("正在确认任务状态…");
    expect(readiness.canStart).toBe(false);
    expect(readiness.hint).toEqual({ kind: "market" });
  });

  it("ignores a seed that belongs to another symbol", () => {
    const readiness = buildSymbolReadiness(
      input({
        taskConfirmed: false,
        seed: { symbol: "ETHUSDT", analysisStatus: "idle", dataSource: "live", marketAvailable: true },
      }),
    );

    expect(readiness.task).toEqual({ kind: "unknown", notice: null });
    expect(readiness.market).toBe("unknown");
    expect(readiness.canStart).toBe(false);
  });

  it("labels a terminal task from the task itself", () => {
    const completed = task({ status: "completed", finished_at: "2026-10-22T00:05:00Z" });
    const readiness = buildSymbolReadiness(input({ task: completed }));

    expect(readiness.task).toEqual({ kind: "terminal", task: completed });
    expect(readiness.statusLabel).toBe("分析已完成");
    expect(readiness.canStart).toBe(true);
  });

  it("distinguishes queue timeout expiry from user cancellation", () => {
    const timedOut = task({
      status: "cancelled",
      error: "queue_timeout",
      finished_at: "2026-10-22T00:05:00Z",
    });
    const readiness = buildSymbolReadiness(input({ task: timedOut }));

    expect(readiness.statusLabel).toBe("排队等待超时，请重新发起");
    expect(readiness.canStart).toBe(true);
  });
});
