import { describe, expect, it } from "vitest";

import { defaultObjectiveTimeframe, defaultReferenceTimeframes } from "./analysis-reference-timeframes";
import { ANALYSIS_OBJECTIVE_TIMEFRAME_MAP, ANALYSIS_REFERENCE_TIMEFRAME_MAP } from "@/generated/gateway-contracts";
import { TIMEFRAME_OPTIONS } from "./constants";

const ALL_TIMEFRAMES = TIMEFRAME_OPTIONS.map((option) => option.id);

describe("参考周期的规则", () => {
  it("gives every period 1–3 references that never include the period itself", () => {
    expect(Object.keys(ANALYSIS_REFERENCE_TIMEFRAME_MAP).sort()).toEqual([...ALL_TIMEFRAMES].sort());
    for (const timeframe of ALL_TIMEFRAMES) {
      const defaults = defaultReferenceTimeframes(timeframe);
      expect(defaults.length).toBeGreaterThanOrEqual(1);
      expect(defaults.length).toBeLessThanOrEqual(3);
      expect(new Set(defaults).size).toBe(defaults.length);
      expect(defaults).not.toContain(timeframe);
    }
  });

  it("keeps both sides in play: 30m gets a lower tier and 2h keeps its objective", () => {
    // 锁定参考集之后，默认表就是全部证据：这两档此前一个缺时机侧、一个缺目标周期这一档。
    expect(defaultReferenceTimeframes("30m")).toEqual(["4h", "1h", "15m"]);
    expect(defaultReferenceTimeframes("2h")).toEqual(["4h", "1h", "15m"]);
  });

  it("returns a copy so callers cannot mutate the table", () => {
    const defaults = defaultReferenceTimeframes("4h");
    defaults.push("1w");

    expect(defaultReferenceTimeframes("4h")).toEqual(["1d", "1h", "15m"]);
  });
});

describe("目标周期的规则", () => {
  it("has a default for every period, and 1w has no higher level", () => {
    expect(Object.keys(ANALYSIS_OBJECTIVE_TIMEFRAME_MAP).sort()).toEqual([...ALL_TIMEFRAMES].sort());
    expect(defaultObjectiveTimeframe("4h")).toBe("1d");
    expect(defaultObjectiveTimeframe("1d")).toBe("1w");
    expect(defaultObjectiveTimeframe("1w")).toBeNull();
    // 默认表不取"顺序的下一格"：4h 的下一格是 6h，而 TP2 要看日线。
    // 没有候选集了（界面不再给控件），"严格更高"这条关系由默认表自己守住：
    // 每个非空值都必须在周期秩上排在主周期之后。
    for (const timeframe of ALL_TIMEFRAMES) {
      const objective = defaultObjectiveTimeframe(timeframe);
      if (objective !== null) {
        expect(ALL_TIMEFRAMES.indexOf(objective)).toBeGreaterThan(ALL_TIMEFRAMES.indexOf(timeframe));
      }
    }
  });

  it("keeps the objective inside the reference set whenever one exists", () => {
    // 目标周期的结构要真的在证据面里：否则 TP2 读的那一档只是单独取的一份快照，
    // 不进背景、不进分侧读数。跨端同一份断言在 `scripts/gate-contract-objective.node-test.mjs`。
    for (const timeframe of ALL_TIMEFRAMES) {
      const objective = defaultObjectiveTimeframe(timeframe);
      if (objective !== null) {
        expect(defaultReferenceTimeframes(timeframe)).toContain(objective);
      }
    }
  });
});
