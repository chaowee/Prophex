import { act, render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { GATEWAY_STATUS_EVENT } from "@/ui/lib/use-polling";

import { AnalysisProgressPanel } from "./AnalysisProgressPanel";
import type { TaskResponse } from "@/ui/domains/workspace/task-client";

const BASE = "2026-10-01T00:00:00Z";

function makeRunningTask(): TaskResponse {
  return {
    task_id: "task_running_1",
    symbol: "BTCUSDT",
    output_language: "zh-CN",
    status: "running",
    workflow_snapshot: {
      core_steps: ["technical", "sentiment", "debate", "judge"],
      role_profile_id: "long_short_split",
      debate_rounds: 1,
      include_evaluator: true,
    },
    active_stage: "technical",
    stage_progress: {
      completed_stages: 0,
      total_stages: 6,
      current_index: 0,
      current_label: "technical",
      current_note: null,
      current_elapsed_ms: 0,
      last_completed_label: null,
      completed_labels: [],
      degraded_labels: [],
      active_labels: ["technical"],
      current_started_at: BASE,
    },
    report_id: null,
    error: null,
    created_at: BASE,
    updated_at: BASE,
    queued_at: BASE,
    started_at: BASE,
    finished_at: null,
    cancel_requested_at: null,
    restart_count: 0,
    queue_position: null,
    queue_capacity: 1,
    estimated_wait_seconds: null,
    risk_per_trade: null,
  };
}

describe("AnalysisProgressPanel", () => {
  afterEach(() => {
    window.dispatchEvent(new CustomEvent(GATEWAY_STATUS_EVENT, { detail: true }));
    vi.useRealTimers();
  });

  it("keeps the 1s elapsed clock ticking while the gateway is offline", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(BASE));
    window.dispatchEvent(new CustomEvent(GATEWAY_STATUS_EVENT, { detail: false }));

    const { container, unmount } = render(
      <AnalysisProgressPanel
        task={makeRunningTask()}
        progressSteps={[]}
        completedStepCount={0}
        degradedInputCount={0}
        degradedContentCount={0}
        elapsed="00:00"
        totalElapsed={0}
        taskEventsSuffix=""
        taskEvents={[]}
        cancellationPending={false}
        isCancelling={false}
        onCancel={vi.fn()}
      />,
    );
    const clockText = () => container.querySelector(".analysis-progress__clock")?.textContent ?? "";
    expect(clockText()).toContain("当前耗时 00:00");

    act(() => {
      vi.advanceTimersByTime(2_000);
    });
    expect(clockText()).toContain("当前耗时 00:02");
    unmount();
  });
});
