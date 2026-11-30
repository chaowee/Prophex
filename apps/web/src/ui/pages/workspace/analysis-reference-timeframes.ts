import {
  ANALYSIS_OBJECTIVE_TIMEFRAME_MAP,
  ANALYSIS_REFERENCE_TIMEFRAME_MAP,
  type AnalysisTimeframe,
} from "@/generated/gateway-contracts";

/**
 * 参考周期（一次分析要看哪些周期的**事实**）与目标周期（TP2 读哪一档）的规则。
 *
 * 两者都是**分析尺度的函数**：参考集由 `ANALYSIS_REFERENCE_TIMEFRAME_MAP` 给出，目标周期由
 * `ANALYSIS_OBJECTIVE_TIMEFRAME_MAP` 给出，界面没有第二个可改的状态（逐次多选
 * 已被它取代）。想换证据就换尺度，而不是给同一张图换陪审团。
 *
 * 表的不变量：每行 1–3 档、不含主周期（本文件的测试钉住），且目标周期必须在该尺度的参考集里
 * （`scripts/gate-contract-objective.node-test.mjs` 钉住）；网关 `models/tasks.py` 那张是镜像，
 * 两份整表相等由 `scripts/gate-contract.node-test.mjs` 钉住。
 */

/** 该分析周期配好的参考集。返回副本：调用方不该改到表本身。 */
export function defaultReferenceTimeframes(timeframe: AnalysisTimeframe): AnalysisTimeframe[] {
  return [...ANALYSIS_REFERENCE_TIMEFRAME_MAP[timeframe]];
}

/** 该分析周期推导出的目标周期（TP2 读哪一档）；`1w`（没有更高档）返回 `null`。 */
export function defaultObjectiveTimeframe(timeframe: AnalysisTimeframe): AnalysisTimeframe | null {
  return ANALYSIS_OBJECTIVE_TIMEFRAME_MAP[timeframe];
}
