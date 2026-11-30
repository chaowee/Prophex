import { useState } from "react";

import { defaultObjectiveTimeframe, defaultReferenceTimeframes } from "./analysis-reference-timeframes";
import type { AnalysisTimeframe } from "@/generated/gateway-contracts";

/**
 * 分析尺度是这一格**唯一**的决定：参考集与目标周期都是它的纯函数。
 * 没有第二份状态，也就没有"换尺度要不要重置"的问题——换尺度之后两者自然跟着换。
 */
export function useAnalysisPeriodSelection(initialTimeframe: AnalysisTimeframe) {
  const [analysisTimeframe, setAnalysisTimeframe] = useState<AnalysisTimeframe>(initialTimeframe);
  return {
    analysisTimeframe,
    setAnalysisTimeframe,
    referenceTimeframes: defaultReferenceTimeframes(analysisTimeframe),
    objectiveTimeframe: defaultObjectiveTimeframe(analysisTimeframe),
  };
}
