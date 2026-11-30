import { describe, expect, it } from "vitest";

import type { ReportExecutionPlan } from "./report-client";
import { planStopLevel } from "./report-plan-levels";

function plan(overrides: Partial<ReportExecutionPlan> = {}): ReportExecutionPlan {
  return {
    direction: "long",
    entry_zone: "100 - 101",
    entry_price_hint: "101",
    stop_loss: "90",
    invalidation_level: "95",
    targets: ["120"],
    grade: "B",
    status: "actionable",
    ...overrides,
  };
}

describe("planStopLevel", () => {
  it("prefers invalidation_level over the stop_loss copy", () => {
    // 两者不同时读失效位；与网关 `plan_stop_level` 同序，报告卡/对比/框共用这一条。
    expect(planStopLevel(plan())).toBe("95");
    expect(planStopLevel(plan({ invalidation_level: null }))).toBe("90");
    expect(planStopLevel(plan({ invalidation_level: "", stop_loss: null }))).toBeNull();
    expect(planStopLevel(null)).toBeNull();
  });
});
