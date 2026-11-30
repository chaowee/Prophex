import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { defaultObjectiveTimeframe, defaultReferenceTimeframes } from "./analysis-reference-timeframes";
import { useAnalysisPeriodSelection } from "./use-analysis-period-selection";

describe("useAnalysisPeriodSelection", () => {
  it("derives the reference set and objective from the analysis period", () => {
    const { result } = renderHook(() => useAnalysisPeriodSelection("4h"));

    expect(result.current.analysisTimeframe).toBe("4h");
    expect(result.current.referenceTimeframes).toEqual(defaultReferenceTimeframes("4h"));
    expect(result.current.objectiveTimeframe).toBe("1d");
  });

  it("changes both derived values when the analysis period changes, with no second state", () => {
    // 参考集与目标周期都是纯函数：换尺度之后它们自然跟着换，不存在"重置"这回事。
    const { result } = renderHook(() => useAnalysisPeriodSelection("4h"));

    act(() => result.current.setAnalysisTimeframe("1d"));

    expect(result.current.analysisTimeframe).toBe("1d");
    expect(result.current.referenceTimeframes).toEqual(defaultReferenceTimeframes("1d"));
    expect(result.current.objectiveTimeframe).toBe(defaultObjectiveTimeframe("1d"));
    expect("toggleReferenceTimeframe" in result.current).toBe(false);
    expect("setObjectiveTimeframe" in result.current).toBe(false);
  });
});
