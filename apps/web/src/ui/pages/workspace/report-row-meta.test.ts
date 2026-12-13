import { describe, expect, it } from "vitest";

import "@/ui/testing/preload-en-copy";
import { reportRowConclusionLabel, reportRowPlanLabel } from "./report-row-meta";

const base = { status: "completed" as const };

describe("reportRowConclusionLabel", () => {
  it("uses the direction and confidence when the report has a summary", () => {
    expect(
      reportRowConclusionLabel(
        {
          ...base,
          summary: { direction: "long", confidence: "78%", thesis: "结构保持上行。" },
        },
        "zh-CN",
      ),
    ).toBe("偏多 · 78%");
  });

  it("falls back to the report status instead of inventing a direction", () => {
    expect(reportRowConclusionLabel({ ...base, summary: null }, "zh-CN")).toBe("已完成");
  });

  it("follows the current interface language, not the report's generation language", () => {
    expect(
      reportRowConclusionLabel(
        {
          ...base,
          summary: { direction: "short", confidence: "66%", thesis: "Structure is weak." },
        },
        "en-US",
      ),
    ).toBe("Short · 66%");
  });

  it("marks partial status visibly even when the report carries a summary", () => {
    expect(
      reportRowConclusionLabel(
        {
          status: "partial",
          summary: { direction: "long", confidence: "72%", thesis: "中途保留。" },
        },
        "zh-CN",
      ),
    ).toBe("偏多 · 72% · 部分结果");
    expect(
      reportRowConclusionLabel(
        {
          status: "partial",
          summary: { direction: "long", confidence: "72%", thesis: "Partial." },
        },
        "en-US",
      ),
    ).toBe("Long · 72% · Partial");
  });
});

describe("reportRowPlanLabel", () => {
  it("reports resting_watch honestly instead of claiming an executable plan", () => {
    expect(
      reportRowPlanLabel(
        {
          ruling_state: "resting_watch",
          selected_plan_setup: null,
          selected_plan_grade: null,
          execution_plans: {
            ruling_state: "resting_watch",
            selected_direction: "neutral",
            resting_plan_id: "short_range",
            candidates: [
              {
                plan_id: "short_range",
                direction: "short",
                setup: "range_reversion",
                entry_zone: "73000 - 76000",
                entry_price_hint: "73000",
                targets: ["62000"],
                grade: "C",
                status: "actionable",
              },
            ],
          },
        },
        "zh-CN",
      ),
    ).toBe("右侧挂单观察 · 区间回踩");
  });
});
