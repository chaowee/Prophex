import { describe, expect, it } from "vitest";

import {
  computeProjectionAwaiting,
  formatProjectionTitle,
  resolveProjectionLevels,
  resolveProjectionPlan,
} from "./report-plan-projection-model";
import { makeDeleteReport } from "./rail-content-test-helper";
import type { ExecutionPlan, ExecutionPlans, PlanMap } from "@/generated/gateway-response-contracts";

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

describe("resolveProjectionPlan", () => {
  it("resolves an actionable selected plan", () => {
    const state = resolveProjectionPlan(plans());
    expect(state.rulingState).toBe("actionable_selected");
    expect(state.activePlan?.plan_id).toBe("long_plan");
    expect(state.isRestingMode).toBe(false);
  });

  it("falls back to the resting watch plan when the ruling is empty", () => {
    const restingPlan = plan({ plan_id: "resting", setup: "breakout_retest", trigger_state: "waiting" });
    const state = resolveProjectionPlan(
      plans({
        long_plan: null,
        ruling_state: "resting_watch",
        selected_plan: null,
        resting_plan_id: "resting",
        resting_plan: restingPlan,
      }),
    );
    expect(state.isRestingMode).toBe(true);
    expect(state.activePlan?.plan_id).toBe("resting");
  });
});

describe("resolveProjectionLevels", () => {
  it("prefers the selected plan levels and falls back to structured levels", () => {
    const report = makeDeleteReport("rpt_levels", {
      structured_levels: {
        observation_zone: "56000 - 56500",
        invalidation_level: "55000",
        target_level: null,
        entry_hint: null,
        observation_zone_basis: null,
        observation_zone_role: null,
        invalidation_level_basis: null,
        invalidation_level_role: null,
        target_level_basis: null,
        target_level_role: null,
        entry_hint_basis: null,
        entry_hint_role: null,
      },
    });
    const activePlan = plan();
    const withPlan = resolveProjectionLevels(report, activePlan, null);
    expect(withPlan.rawZone).toBe("58000 - 59000");
    expect(withPlan.rawStop).toBe("57000");
    expect(withPlan.fallbackTarget).toBe("62000");
    expect(withPlan.hasProjectableLevels).toBe(true);
    expect(withPlan.entryBounds).toEqual(["58000", "59000"]);
    expect(withPlan.hasValidStop).toBe(true);

    const fallback = resolveProjectionLevels(report, null, null);
    expect(fallback.rawZone).toBe("56000 - 56500");
    expect(fallback.rawStop).toBe("55000");
    expect(fallback.fallbackTarget).toBeNull();
  });

  it("reads TP1 from the plan map targets and rejects non-positive stops", () => {
    const report = makeDeleteReport("rpt_tp1");
    const map = {
      stop_loss: "0",
      targets: [{ role: "tp1", price: "63000", rr: "2.5" }],
    } as unknown as PlanMap;
    const levels = resolveProjectionLevels(report, plan({ selected_target: null, targets: [] }), map);
    expect(levels.tp1?.price).toBe("63000");
    expect(levels.fallbackTarget).toBeNull();
    expect(levels.hasValidStop).toBe(false);
  });
});

describe("computeProjectionAwaiting and title", () => {
  it("treats resting mode as awaiting entry", () => {
    expect(computeProjectionAwaiting(plan(), null, true).awaitingEntry).toBe(true);
    const conditional = plan({ setup: "breakout_retest", trigger_state: "waiting" });
    expect(computeProjectionAwaiting(conditional, null, false)).toEqual({
      isConditionalAwaiting: true,
      awaitingEntry: true,
    });
  });

  it("formats resting and actionable titles from the same plan", () => {
    const t = (key: string) => key;
    expect(
      formatProjectionTitle({
        rulingState: "resting_watch",
        activePlan: plan({ setup: "breakout_retest" }),
        isRestingMode: true,
        language: "zh-CN",
        t,
      }),
    ).toContain("右侧观察");
    expect(
      formatProjectionTitle({
        rulingState: "actionable_selected",
        activePlan: plan({ setup: "range_reversion" }),
        isRestingMode: false,
        language: "zh-CN",
        t,
      }),
    ).toContain("区间回踩");
  });
});
