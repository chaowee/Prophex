import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { WorkspaceAnalysisWorkbench, type WorkspaceAnalysisWorkbenchProps } from "./WorkspaceAnalysisWorkbench";
import { readinessFor } from "./symbol-readiness-test-helper";
import type { RuntimeEventResponse, TaskResponse } from "./task-client";
import { makePositionGroup } from "./trading-profile-test-fixture";

function props(overrides: Record<string, unknown> = {}): WorkspaceAnalysisWorkbenchProps {
  const task = (overrides.task ?? null) as TaskResponse | null;
  return {
    symbol: "BTCUSDT",
    task,
    readiness: readinessFor({ task, taskConfirmed: true }),
    taskEvents: [],
    analysisTimeframe: "1d",
    reference: undefined,
    referenceError: null,
    onRetryReference: vi.fn(),
    isStarting: false,
    isCancelling: false,
    onAnalysisTimeframeChange: vi.fn(),
    onOpenTechnicalInputs: vi.fn(),
    position: makePositionGroup(),
    onOpenHistory: vi.fn(),
    onClearHistory: vi.fn(),
    onStart: vi.fn(),
    onCancel: vi.fn(),
    ...overrides,
  };
}

function runningTask(): TaskResponse {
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
    active_stage: "short_round_1",
    stage_progress: {
      completed_stages: 6,
      total_stages: 11,
      current_index: 6,
      current_label: "short_round_1",
      current_note: null,
      current_elapsed_ms: 1_000,
      last_completed_label: "long_round_1",
      completed_labels: ["data_gathering", "technical_facts", "technical", "sentiment", "long_round_1"],
      degraded_labels: ["data_gathering", "short_round_1"],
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
  };
}

function degradedEvent(): RuntimeEventResponse {
  return {
    seq: 1,
    event_type: "stage_degraded",
    task_id: "t1",
    session_id: "s1",
    created_at: "2026-10-22T00:00:30Z",
    payload: {
      stage_id: "short_round_1",
      persona: "Short",
      round: 1,
      reason: "missing_sections",
    },
  };
}

describe("WorkspaceAnalysisWorkbench degraded summary", () => {
  it("splits input degradation from content degradation and shows the reason", () => {
    render(
      <WorkspaceAnalysisWorkbench
        {...props({
          task: runningTask(),
          taskEvents: [degradedEvent()],
        })}
      />,
    );

    expect(screen.getByText("其中 1 步输入降级 · 1 步内容降级")).toBeTruthy();
    expect(screen.getByText("模型未给出分节，已用正文开头回退")).toBeTruthy();
  });
});
