import type { WindowGapReason } from "@/generated/gateway-contracts";
import type { ChartGapRun } from "./chart-types";

/** 网关声明的一段缺口（wire 只有首根开盘 + 根数 + 理由；`end` 由 interval 派生）。 */
export interface DeclaredGapRun {
  start: string;
  missing: number;
  reason: WindowGapReason;
  intervalMs: number;
}

/** `windowHoles` 从实际点算出的物理缺口；它没有理由，只用于找"声明没覆盖到的剩余段"。 */
export interface DetectedGapHole {
  start: string;
  missing: number;
  gridMs: number;
}

interface MsRun {
  start: number;
  end: number;
  intervalMs: number;
}

function parseMs(value: string): number {
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : Number.NaN;
}

function iso(ms: number): string {
  return new Date(ms).toISOString();
}

function runEndMs(start: number, missing: number, intervalMs: number): number {
  return start + (missing - 1) * intervalMs;
}

function actualOpens(points: ReadonlyArray<{ ts: string }>): Set<number> {
  const opens = new Set<number>();
  for (const point of points) {
    const parsed = parseMs(point.ts);
    if (Number.isFinite(parsed)) opens.add(parsed);
  }
  return opens;
}

/** 从声明游程里减掉已经真实存在的 K 线（补洞后同一条声明可能只剩一部分）。 */
function subtractActual(run: MsRun, actual: Set<number>): MsRun[] {
  const parts: MsRun[] = [];
  let cursor = run.start;
  for (let open = run.start; open <= run.end; open += run.intervalMs) {
    if (!actual.has(open)) continue;
    if (open > cursor) parts.push({ start: cursor, end: open - run.intervalMs, intervalMs: run.intervalMs });
    cursor = open + run.intervalMs;
  }
  if (cursor <= run.end) parts.push({ start: cursor, end: run.end, intervalMs: run.intervalMs });
  return parts;
}

/** 从检测出的物理缺口里减掉声明覆盖的 K 线，返回未被声明覆盖的剩余游程。 */
function subtractDeclared(hole: DetectedGapHole, declared: ReadonlyArray<MsRun>): MsRun[] {
  const start = parseMs(hole.start);
  if (!Number.isFinite(start) || hole.missing < 1 || hole.gridMs <= 0) return [];
  const end = runEndMs(start, hole.missing, hole.gridMs);
  const sorted = [...declared].sort((left, right) => left.start - right.start);
  const covered = (open: number) => sorted.some((run) => run.start <= open && open <= run.end);
  const parts: MsRun[] = [];
  let cursor: number | null = null;
  for (let open = start; open <= end; open += hole.gridMs) {
    if (covered(open)) {
      if (cursor !== null) {
        parts.push({ start: cursor, end: open - hole.gridMs, intervalMs: hole.gridMs });
        cursor = null;
      }
      continue;
    }
    if (cursor === null) cursor = open;
  }
  if (cursor !== null) parts.push({ start: cursor, end, intervalMs: hole.gridMs });
  return parts;
}

function assignSegmentIds(runs: ChartGapRun[]): ChartGapRun[] {
  const sorted = [...runs].sort((left, right) => parseMs(left.start) - parseMs(right.start));
  let segmentStart: number | null = null;
  let segmentEnd = Number.NaN;
  let segmentInterval = 0;
  return sorted.map((run) => {
    const start = parseMs(run.start);
    const end = runEndMs(start, run.missing, run.intervalMs);
    if (segmentStart === null || !Number.isFinite(segmentEnd) || start > segmentEnd + segmentInterval) {
      segmentStart = start;
    }
    segmentEnd = Number.isFinite(segmentEnd) ? Math.max(segmentEnd, end) : end;
    segmentInterval = run.intervalMs;
    return { ...run, segmentId: iso(segmentStart ?? start) };
  });
}

function mergeAdjacentDeclared(runs: ChartGapRun[]): ChartGapRun[] {
  const sorted = [...runs].sort((left, right) => parseMs(left.start) - parseMs(right.start));
  const merged: ChartGapRun[] = [];
  const seen = new Set<string>();
  for (const run of sorted) {
    const key = `${run.start}|${run.missing}|${run.reason ?? "null"}|${run.declaration}|${run.intervalMs}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const previous = merged.at(-1);
    if (
      previous &&
      previous.declaration === "declared" &&
      run.declaration === "declared" &&
      previous.reason === run.reason &&
      previous.intervalMs === run.intervalMs &&
      parseMs(previous.start) + previous.missing * previous.intervalMs === parseMs(run.start)
    ) {
      merged[merged.length - 1] = {
        ...previous,
        missing: previous.missing + run.missing,
      };
      continue;
    }
    merged.push(run);
  }
  return merged;
}

/**
 * 把「网关声明的游程」与「实际点里检测出的物理缺口」合成屏幕上要显示/补数的游程。
 *
 * 声明是 canonical：它先减掉已真实存在的 K 线，再作为覆盖集合；检测洞只补声明没覆盖到的
 * 剩余段（`undeclared` / `unverified`），不再要求某一条声明"完整包含"整段洞——网关按理由
 * 切分同一段缺失是合法的。
 */
export function runsFromPoints(
  points: ReadonlyArray<{ ts: string }>,
  declared: ReadonlyArray<DeclaredGapRun>,
  detected: ReadonlyArray<DetectedGapHole>,
  declarationKnown: boolean,
): ChartGapRun[] {
  const actual = actualOpens(points);
  const declaredRuns: ChartGapRun[] = [];
  const remainingDeclared: MsRun[] = [];
  for (const declaredRun of declared) {
    const start = parseMs(declaredRun.start);
    if (!Number.isFinite(start) || declaredRun.missing < 1 || declaredRun.intervalMs <= 0) continue;
    const end = runEndMs(start, declaredRun.missing, declaredRun.intervalMs);
    for (const part of subtractActual({ start, end, intervalMs: declaredRun.intervalMs }, actual)) {
      const missing = Math.round((part.end - part.start) / part.intervalMs) + 1;
      declaredRuns.push({
        declaration: "declared",
        reason: declaredRun.reason,
        start: iso(part.start),
        missing,
        intervalMs: part.intervalMs,
        segmentId: iso(part.start),
      });
      remainingDeclared.push(part);
    }
  }
  const undeclared: ChartGapRun[] = [];
  for (const hole of detected) {
    for (const part of subtractDeclared(hole, remainingDeclared)) {
      const missing = Math.round((part.end - part.start) / part.intervalMs) + 1;
      undeclared.push({
        declaration: declarationKnown ? "undeclared" : "unverified",
        reason: null,
        start: iso(part.start),
        missing,
        intervalMs: part.intervalMs,
        segmentId: iso(part.start),
      });
    }
  }
  return assignSegmentIds(mergeAdjacentDeclared([...declaredRuns, ...undeclared]));
}

/** 合并窗口时只保留与当前点跨度相交/相邻的声明游程，丢掉已经滚出窗口的旧声明。 */
export function clipDeclaredToPoints(
  declared: ReadonlyArray<DeclaredGapRun>,
  points: ReadonlyArray<{ ts: string }>,
): DeclaredGapRun[] {
  if (points.length === 0) return [...declared];
  const first = parseMs(points[0]!.ts);
  const last = parseMs(points[points.length - 1]!.ts);
  if (!Number.isFinite(first) || !Number.isFinite(last)) return [...declared];
  return declared.filter((run) => {
    const start = parseMs(run.start);
    if (!Number.isFinite(start)) return false;
    const end = runEndMs(start, run.missing, run.intervalMs);
    return end >= first - run.intervalMs && start <= last + run.intervalMs;
  });
}

export function runEnd(run: ChartGapRun): number {
  return runEndMs(parseMs(run.start), run.missing, run.intervalMs);
}
