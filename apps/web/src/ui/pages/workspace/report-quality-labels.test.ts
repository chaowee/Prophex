import { describe, expect, it } from "vitest";

import "@/ui/testing/preload-en-copy";
import {
  CONDITIONAL_NOT_TRIGGERED_NOTE,
  formatIssueLocation,
  formatPlanGrade,
  formatPlanMapNote,
  formatPlanRulingState,
  formatPriceLadderRole,
  formatQualityDimension,
  formatWatchReason,
} from "./report-quality-labels";

/**
 * 报告页的固定词表：网关写的是内部键与英文串，这里只钉"上屏念成什么"
 * 与"认不出来时原样留着、不替它编"。
 */

describe("formatPlanGrade", () => {
  it("reads the three executable tiers and the non-letter one as words", () => {
    expect(formatPlanGrade("A")).toBe("可执行·强");
    expect(formatPlanGrade("B")).toBe("可执行·中");
    expect(formatPlanGrade("C")).toBe("可执行·弱");
    // `watch` 不是第四个字母，是"不满足可执行条件"（`grade_plan` 的第四档）。
    expect(formatPlanGrade("watch")).toBe("仅观察");
  });

  it("passes an unknown grade through", () => {
    expect(formatPlanGrade("D")).toBe("D");
  });
});

describe("formatWatchReason", () => {
  it("reads the gateway's English reasons as sentences", () => {
    expect(formatWatchReason("insufficient price or structure window")).toBe("价位或结构窗口不足，给不出可执行方案。");
    expect(formatWatchReason("invalid stop distance")).toBe("止损距离不成立，给不出可执行方案。");
    expect(formatWatchReason("grade downgraded to watch")).toBe("条件不足以支撑执行，降为仅观察。");
    // 门槛值直接从串里取，免得两个地方各写一遍 1.2（`MIN_PLAN_RR`）。
    expect(formatWatchReason("RR below 1.2")).toBe("赔率低于系统门槛 1.2。");
  });

  it("passes an unrecognized reason through", () => {
    expect(formatWatchReason("some new reason")).toBe("some new reason");
  });
});

describe("formatPlanMapNote", () => {
  it("explains why an untriggered conditional has no target RR", () => {
    expect(formatPlanMapNote(CONDITIONAL_NOT_TRIGGERED_NOTE)).toContain("条件单未确认成交");
  });

  it("passes an unknown note through", () => {
    expect(formatPlanMapNote("mystery")).toBe("mystery");
  });
});

describe("formatIssueLocation", () => {
  it("reads a report slot as the part of the product it points at", () => {
    expect(formatIssueLocation("final_report_digest.execution_and_risk[1]")).toBe(
      "报告正文 · 执行剧本与失效风控（第 2 条）",
    );
    expect(formatIssueLocation("final_report_digest.execution_and_risk[0]", "en-US")).toBe(
      "Report body · Execution playbook & risk invalidation (item 1)",
    );
    expect(formatIssueLocation("final_report.digest.market_structure[0]")).toBe(
      "终稿报告 · 报告正文 · 盘面结构与筹码地形（第 1 条）",
    );
    expect(formatIssueLocation("final_report_structured_levels")).toBe("关键价位");
    expect(formatIssueLocation("final_report_execution_plans.short_plan.entry_hint")).toBe(
      "执行方案 · 偏空方案 · 参考入场价",
    );
  });

  it("keeps the persona prefix and anything it does not recognize", () => {
    expect(formatIssueLocation("Technical.sections[1]")).toBe("技术面 · sections[1]");
    expect(formatIssueLocation("final_report_digest.unknown_key")).toBe("报告正文 · unknown_key");
  });

  it("returns null for a missing location", () => {
    expect(formatIssueLocation(null)).toBeNull();
    expect(formatIssueLocation(undefined)).toBeNull();
  });
});

describe("formatQualityDimension", () => {
  it("reads the three dimension keys as words and passes the rest through", () => {
    expect(formatQualityDimension("consistency")).toBe("一致性");
    expect(formatQualityDimension("data_accuracy")).toBe("数据准确性");
    expect(formatQualityDimension("actionability")).toBe("可执行性");
    expect(formatQualityDimension("mystery")).toBe("mystery");
  });
});

describe("formatPlanRulingState & formatPriceLadderRole", () => {
  it("maps ruling states and spatial ladder roles in zh-CN and en-US", () => {
    expect(formatPlanRulingState("actionable_selected", "zh-CN")).toBe("激活执行");
    expect(formatPlanRulingState("resting_watch", "zh-CN")).toBe("右侧挂单观察");
    expect(formatPlanRulingState("standby", "en-US")).toBe("Standby");
    expect(formatPriceLadderRole("live_price", "zh-CN")).toBe("当前价");
    expect(formatPriceLadderRole("poc_wall", "en-US")).toBe("Prominent POC wall");
  });
});
