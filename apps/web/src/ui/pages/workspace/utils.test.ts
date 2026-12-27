import { describe, expect, it } from "vitest";

import { resolveTaskTotalElapsed, resolveVisibleTaskElapsed } from "./utils";

describe("resolveTaskTotalElapsed", () => {
  it("measures a finished run between its own start and finish timestamps", () => {
    // 实机那一跑是 4 分 21 秒（16:02:00 → 16:06:21）——界面要能念出同一个数。
    expect(
      resolveTaskTotalElapsed({
        started_at: "2026-10-07T16:02:00.000Z",
        finished_at: "2026-10-07T16:06:21.000Z",
      }),
    ).toBe(261_000);
  });

  it("measures a running run up to now", () => {
    const startedAt = new Date(Date.now() - 5_000).toISOString();

    const elapsed = resolveTaskTotalElapsed({ started_at: startedAt, finished_at: null });

    expect(elapsed).not.toBeNull();
    expect(elapsed as number).toBeGreaterThanOrEqual(5_000);
    expect(elapsed as number).toBeLessThan(10_000);
  });

  it("returns null instead of zero when the run has not started yet", () => {
    // 排队中的任务没有 `started_at`：这时说「00:00」等于把"还没开始"念成"刚跑完"。
    expect(resolveTaskTotalElapsed({ started_at: null, finished_at: null })).toBeNull();
    expect(resolveTaskTotalElapsed(null)).toBeNull();
  });

  it("returns null for an unreadable timestamp instead of inventing a duration", () => {
    expect(resolveTaskTotalElapsed({ started_at: "not-a-date", finished_at: null })).toBeNull();
    expect(resolveTaskTotalElapsed({ started_at: "2026-10-07T16:02:00Z", finished_at: "not-a-date" })).toBeNull();
  });
});

describe("resolveVisibleTaskElapsed", () => {
  const baseProgress = {
    completed_stages: 2,
    total_stages: 8,
    current_index: 3,
    current_label: "technical",
    current_note: null,
    current_started_at: "2026-10-07T16:02:00.000Z",
    current_elapsed_ms: 1_000,
    last_completed_label: "technical_facts",
    completed_labels: ["data_gathering", "technical_facts"],
    degraded_labels: [],
    active_labels: [],
  };

  it("keeps ticking from current_started_at while cancellation is still in flight", () => {
    const nowMs = Date.parse("2026-10-07T16:02:09.000Z");
    expect(resolveVisibleTaskElapsed(baseProgress, "cancelled", null, nowMs)).toBe(9_000);
    expect(resolveVisibleTaskElapsed(baseProgress, "cancelled", "2026-10-07T16:02:05.000Z", nowMs)).toBe(1_000);
  });
});
