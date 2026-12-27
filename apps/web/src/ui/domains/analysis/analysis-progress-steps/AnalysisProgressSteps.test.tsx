import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";

import { buildAnalysisSteps } from "./analysis-progress-steps-model";
import { AnalysisProgressSteps } from "./AnalysisProgressSteps";
import { formatStageLabel, ROUND_STAGE_FAMILIES } from "@/ui/lib/presentation";
import type { StageProgressResponse, WorkflowConfigResponse } from "@/ui/lib/workflow-types";

const workflow: WorkflowConfigResponse = {
  core_steps: ["technical", "sentiment", "debate"],
  role_profile_id: "long_short_split",
  debate_rounds: 1,
  include_evaluator: true,
};

function progress(overrides: Partial<StageProgressResponse> = {}): StageProgressResponse {
  return {
    completed_stages: 0,
    total_stages: 7,
    current_index: 0,
    current_label: null,
    current_note: null,
    current_elapsed_ms: 0,
    completed_labels: [],
    degraded_labels: [],
    active_labels: [],
    current_started_at: null,
    last_completed_label: null,
    ...overrides,
  };
}

describe("buildAnalysisSteps", () => {
  it("builds the top-level chain with debate collapsed to a single step", () => {
    const steps = buildAnalysisSteps(workflow, progress());
    expect(steps.map((step) => step.id)).toEqual([
      "data_gathering",
      "technical_facts",
      "technical",
      "sentiment",
      "debate",
      "final_report",
      "evaluator",
    ]);
    expect(steps.map((step) => step.state)).toEqual([
      "pending",
      "pending",
      "pending",
      "pending",
      "pending",
      "pending",
      "pending",
    ]);
  });

  it("marks completed, active and pending stages from progress labels", () => {
    const steps = buildAnalysisSteps(
      workflow,
      progress({
        completed_labels: ["data_gathering", "technical_facts"],
        current_label: "long_round_1",
      }),
    );
    const byId = Object.fromEntries(steps.map((step) => [step.id, step]));
    expect(byId["data_gathering"]?.state).toBe("done");
    expect(byId["technical"]?.state).toBe("pending");
    expect(byId["debate"]?.state).toBe("active");
    expect(byId["final_report"]?.state).toBe("pending");
    expect(byId["debate"]?.label).toBe("多空辩论");
  });

  it("marks degraded stages and keeps mandatory final_report and evaluator steps", () => {
    const steps = buildAnalysisSteps(
      { ...workflow, include_evaluator: false },
      progress({ degraded_labels: ["technical"], current_label: "sentiment" }),
    );
    const byId = Object.fromEntries(steps.map((step) => [step.id, step]));
    expect(byId["technical"]?.state).toBe("degraded");
    expect(byId["sentiment"]?.state).toBe("active");
    expect(byId["final_report"]?.state).toBe("pending");
    expect(byId["evaluator"]?.state).toBe("pending");
  });

  it("highlights both parallel wave stages simultaneously when active_labels lists them", () => {
    const steps = buildAnalysisSteps(
      workflow,
      progress({
        completed_labels: ["data_gathering", "technical_facts"],
        current_label: "sentiment",
        active_labels: ["technical", "sentiment"],
      }),
    );
    const byId = Object.fromEntries(steps.map((step) => [step.id, step]));
    expect(byId["data_gathering"]?.state).toBe("done");
    expect(byId["technical"]?.state).toBe("active");
    expect(byId["sentiment"]?.state).toBe("active");
    expect(byId["debate"]?.state).toBe("pending");
  });
});

describe("轮次阶段的归属：名单一份、两格各认自己那族", () => {
  const debateWorkflow: WorkflowConfigResponse = {
    core_steps: ["technical", "sentiment", "debate", "judge"],
    role_profile_id: "long_short_split",
    debate_rounds: 2,
    include_evaluator: true,
  };

  it("每种轮次阶段都被翻成中文", () => {
    for (const family of ROUND_STAGE_FAMILIES) {
      expect(formatStageLabel(`${family}_2`)).not.toBe(`${family}_2`);
    }
  });

  it("裁判那族只点亮「裁判综合」，多空两族只点亮「多空辩论」", () => {
    const steps = buildAnalysisSteps(
      debateWorkflow,
      progress({
        completed_labels: ["judge_round_1"],
        current_label: "judge_round_1",
        last_completed_label: "judge_round_1",
      }),
    );
    const byId = Object.fromEntries(steps.map((step) => [step.id, step]));
    expect(byId["judge"]?.state).toBe("done");
    expect(byId["debate"]?.state).toBe("pending");
    expect(steps.some((step) => step.id.includes("round"))).toBe(false);
  });

  it("辩论还有下一轮在跑时那一格读「进行中」，不是「已完成」", () => {
    const steps = buildAnalysisSteps(
      debateWorkflow,
      progress({
        completed_labels: ["long_round_1", "short_round_1", "judge_round_1"],
        current_label: "long_rebuttal_round_2",
        last_completed_label: "judge_round_1",
      }),
    );
    const byId = Object.fromEntries(steps.map((step) => [step.id, step]));
    expect(byId["debate"]?.state).toBe("active");
    expect(byId["judge"]?.state).toBe("done");
  });

  it("刚跑完的那一格读「已完成」：current_label 与 last_completed_label 已写成同一个值", () => {
    const steps = buildAnalysisSteps(
      debateWorkflow,
      progress({
        completed_labels: ["long_round_1", "short_round_1"],
        current_label: "short_round_1",
        last_completed_label: "short_round_1",
      }),
    );
    const byId = Object.fromEntries(steps.map((step) => [step.id, step]));
    expect(byId["debate"]?.state).toBe("done");
  });
});

describe("AnalysisProgressSteps", () => {
  it("announces a degraded step through screen-reader text, not only color", () => {
    const steps = buildAnalysisSteps(
      { ...workflow, include_evaluator: false },
      progress({ degraded_labels: ["technical"], current_label: "sentiment" }),
    );
    render(<AnalysisProgressSteps steps={steps} />);
    const items = screen.getAllByRole("listitem");
    const degraded = items.find((item) => item.getAttribute("data-state") === "degraded");
    expect(degraded).toBeDefined();
    expect(degraded?.textContent).toContain("结果降级");
    const active = items.find((item) => item.getAttribute("data-state") === "active");
    expect(active?.textContent).not.toContain("结果降级");
  });
});
