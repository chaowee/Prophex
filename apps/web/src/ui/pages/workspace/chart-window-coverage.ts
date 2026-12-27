import type { ChartGapRun } from "@/ui/domains/workspace/chart-panel";
import {
  clipDeclaredToPoints,
  runEnd,
  runsFromPoints,
  type DeclaredGapRun,
} from "@/ui/domains/workspace/chart-panel/chart-gap-runs";
import { timeframeMs } from "./constants";
import type { MarketChartResponse } from "@/ui/domains/workspace/market-client";
import { mergeChartResponses, trimChartPoints, windowHoles } from "./workspace-controller-utils";

/**
 * 拼装后这一屏的**完整性**。
 *
 * 分工：网关声明"缺在哪、为什么缺"，实际 points 是事实。声明先减掉已经补回来的 K 线，
 * 再作为覆盖集合；前端只补"声明没覆盖到的剩余段"（`undeclared`/`unverified`）。同一段
 * 物理缺失按理由切成多条 run 是合法的，不再要求某一条声明完整包含整段洞。
 */

export interface WindowCoverage {
  /** 屏幕上要显示/补数的游程（按 reason 切分，`segmentId` 标物理段）。 */
  holes: ChartGapRun[];
}

export const EMPTY_WINDOW_COVERAGE: WindowCoverage = { holes: [] };

/** 客户端拼装出来的窗口：网关那份响应 + 我们自己的对账结果（`coverage` 仍是他自己那一份）。 */
export type ChartWindow = MarketChartResponse & { windowCoverage: WindowCoverage };

function declaredFromWire(response: MarketChartResponse, intervalMs: number): DeclaredGapRun[] {
  if (intervalMs <= 0) return [];
  return (response.coverage?.missing ?? []).map((gap) => ({
    start: gap.start,
    missing: gap.missing,
    reason: gap.reason,
    intervalMs,
  }));
}

function toDeclared(run: ChartGapRun): DeclaredGapRun | null {
  if (run.declaration !== "declared") return null;
  return {
    start: run.start,
    missing: run.missing,
    reason: run.reason,
    intervalMs: run.intervalMs,
  };
}

/** 一份响应的声明 + 它自己的点。 */
export function windowCoverageOf(response: MarketChartResponse): WindowCoverage {
  const detected = windowHoles(response.points);
  const intervalMs = timeframeMs(response.timeframe) || detected[0]?.gridMs || 0;
  return {
    holes: runsFromPoints(
      response.points,
      declaredFromWire(response, intervalMs),
      detected,
      response.coverage !== undefined,
    ),
  };
}

/**
 * 把一份响应并入手上这一屏（**唯一的入口**）：声明、实测点、对账、裁剪都在这里。
 *
 * `replace`（或手上没有窗口、或换了 symbol/timeframe）：整窗换掉，只用 incoming 的声明。
 * 否则合并点、保留跨响应的声明游程、按预算裁剪；已补回来的 K 线会从声明里减掉，
 * 声明没覆盖的检测洞标记为 `undeclared`/`unverified`。**不再因为未声明洞拒绝合并**——
 * 图必须前进，缺口的性质由游程本身如实表达。
 */
export function mergeWindow(
  current: ChartWindow | null,
  incoming: MarketChartResponse,
  options: {
    replace?: boolean;
    metadataFrom?: "incoming" | "current";
    budget?: number;
    keep?: "newest" | "oldest";
  } = {},
): ChartWindow {
  const replace =
    !current || options.replace || current.symbol !== incoming.symbol || current.timeframe !== incoming.timeframe;
  const merged =
    current && !replace
      ? mergeChartResponses(current, incoming, {
          metadataFrom: options.metadataFrom ?? "incoming",
        })
      : { ...incoming };
  const points = options.budget
    ? trimChartPoints(merged, options.budget, options.keep ?? "newest").points
    : merged.points;
  const detected = windowHoles(points);
  const intervalMs = timeframeMs(incoming.timeframe) || detected[0]?.gridMs || 0;
  const currentDeclared =
    current && !replace
      ? current.windowCoverage.holes.map(toDeclared).filter((run): run is DeclaredGapRun => run !== null)
      : [];
  const declared = clipDeclaredToPoints([...currentDeclared, ...declaredFromWire(incoming, intervalMs)], points);
  const declarationKnown = currentDeclared.length > 0 || incoming.coverage !== undefined;
  return {
    ...merged,
    points,
    windowCoverage: {
      holes: runsFromPoints(points, declared, detected, declarationKnown),
    },
  };
}

/** 屏上还能补回来的那几段（`pending_fill`）：自愈只打这些。 */
export function pendingHoles(coverage: WindowCoverage): ChartGapRun[] {
  return coverage.holes.filter((run) => run.declaration === "declared" && run.reason === "pending_fill");
}

/**
 * 自愈请求：取手上**最靠右**那段可补缺口，`endTime` 停在它的末根开盘时间（闭区间）。
 *
 * `limit` 取"缺的根数 + 一批余量"（夹在路由允许的 100…1000 里）：比缺口宽一点，取回来的
 * 那一段就会与手上这串点重叠，合并时不会在缺口两侧各留一条缝。缺口比一屏还长时每次只补
 * 后一段（网关那边一次最多补两页），下一轮接着补更早的那一段——**收敛**，不是空转。
 */
export function healRequest(coverage: WindowCoverage, margin = 120): { endTime: string; limit: number } | null {
  const target = pendingHoles(coverage).at(-1);
  if (!target) return null;
  const startMs = Date.parse(target.start);
  const endMs = runEnd(target);
  if (!Number.isFinite(startMs) || !Number.isFinite(endMs)) return null;
  return {
    endTime: new Date(endMs).toISOString(),
    limit: Math.min(1000, Math.max(100, target.missing + margin)),
  };
}
