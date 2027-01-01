import { describe, expect, it } from "vitest";

import { buildExecutionPlanSection } from "./report-markdown-plan-sections";
import { makeDeleteReport } from "./rail-content-test-helper";
import type { ExecutionPlan, ExecutionPlans } from "@/generated/gateway-response-contracts";

function plan(overrides: Partial<ExecutionPlan> = {}): ExecutionPlan {
  return {
    direction: "long",
    plan_id: "long_plan",
    setup: "range_reversion",
    entry_zone: "58000 - 59000",
    entry_price_hint: "58500",
    stop_loss: "57000",
    invalidation_level: "57000",
    targets: ["62000"],
    target_refs: [],
    selected_target: "62000",
    rr: "2.33",
    grade: "B",
    status: "actionable",
    trigger_price: null,
    trigger_state: null,
    current_price: null,
    current_rr: null,
    current_grade: null,
    current_pricing_state: null,
    structure_penalty: null,
    rationale: null,
    watch_only_reason: null,
    ...overrides,
  };
}

function plans(overrides: Partial<ExecutionPlans> = {}): ExecutionPlans {
  return {
    long_plan: plan(),
    short_plan: null,
    selected_direction: "long",
    ruling_state: "actionable_selected",
    candidates: [],
    selected_plan: "long_plan",
    plan_map: null,
    resting_plan_id: null,
    resting_plan: null,
    resting_plan_map: null,
    ...overrides,
  };
}

describe("buildExecutionPlanSection", () => {
  it("returns null when the report has no execution plans", () => {
    const report = makeDeleteReport("rpt_none");
    expect(buildExecutionPlanSection(report, {}, "zh-CN")).toBeNull();
  });

  it("writes the standby verdict when no qualified plan exists", () => {
    const report = makeDeleteReport("rpt_standby", {
      execution_plans: plans({
        long_plan: null,
        selected_plan: null,
        ruling_state: "standby",
      }),
    });
    const markdown = buildExecutionPlanSection(report, {}, "zh-CN");
    expect(markdown).toContain("## 执行方案");
    expect(markdown).toContain("当前无满足赔率门槛的执行或挂单预案，保持空仓观望。");
  });

  it("renders the selected plan, target ladder, position sizing and candidate menu", () => {
    const report = makeDeleteReport("rpt_plan", {
      execution_plans: plans({
        candidates: [plan({ plan_id: "alt", grade: "C", entry_zone: "56000 - 56500" })],
      }),
      position_result: {
        bias: "long",
        summary: "仓位换算",
        account_capital: "10000",
        risk_per_trade: "1",
        max_loss_amount: "100",
        suggested_size: "0.02",
        suggested_notional: "1180",
        watch_only_reason: null,
      },
    });
    const markdown = buildExecutionPlanSection(report, {}, "zh-CN") ?? "";

    expect(markdown).toContain("本次选定：");
    expect(markdown).toContain("58,000");
    expect(markdown).toContain("57,000");
    expect(markdown).toContain("62,000");
    expect(markdown).toContain("### 仓位换算");
    expect(markdown).toContain("### 方案菜单（1）");
    expect(markdown).toContain("56,000");
  });

  it("marks a resting watch plan as a conditional observation plan", () => {
    const report = makeDeleteReport("rpt_rest", {
      execution_plans: plans({
        long_plan: null,
        selected_plan: null,
        ruling_state: "resting_watch",
        resting_plan_id: "rest",
        resting_plan: plan({ plan_id: "rest", setup: "breakout_retest", trigger_state: "waiting" }),
      }),
    });
    const markdown = buildExecutionPlanSection(report, {}, "zh-CN") ?? "";
    expect(markdown).toContain("裁决置空立即执行 · 右侧观察预案：");
    expect(markdown).toContain("预案状态");
  });
});
