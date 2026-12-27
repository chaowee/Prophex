import type { Chart } from "klinecharts";

import { projectAnchoredVwapPixels } from "./chart-anchored-vwap-overlay";
import { toOverlayPoints } from "./chart-panel-runtime";
import {
  EXTENSION_LEVELS,
  FIB_FAN_LEVELS,
  GANN_SLOPE_MULTIPLIERS,
  RETRACEMENT_LEVELS,
  type ChartAssetKind,
} from "@/generated/gateway-contracts";
import type { ChartAsset } from "./chart-types";

type SelectionBox = { left: number; right: number; top: number; bottom: number };
type PixelPoint = { x: number; y: number };

const POINT_TOOLS = new Set<ChartAssetKind>(["text", "marker"]);

/** 射线族的基准斜率（与 `chart-fan-overlays.ts` 的 `slopeOf` 同一条式子）；同 x 时无定义。 */
function fanBaseSlope(start: PixelPoint, end: PixelPoint): number | null {
  const run = end.x - start.x;
  if (Math.abs(run) < 1e-9) return null;
  return (end.y - start.y) / run;
}

export function selectedAssetIdsForBox(
  objects: ChartAsset[],
  box: SelectionBox,
  chart: Pick<Chart, "convertToPixel"> & Partial<Pick<Chart, "getDataList" | "getPeriod" | "getVisibleRange">>,
): string[] {
  return objects.filter((object) => assetIntersectsSelection(object, box, chart)).map((object) => object.asset_id);
}

export function assetIntersectsSelection(
  object: ChartAsset,
  box: SelectionBox,
  chart: Pick<Chart, "convertToPixel"> & Partial<Pick<Chart, "getDataList" | "getPeriod" | "getVisibleRange">>,
): boolean {
  const points = projectAsset(object, chart);
  if (!points.length) return false;
  if (POINT_TOOLS.has(object.kind)) return points.some((point) => pointInBox(point, box));
  if (object.kind === "anchored_vwap") {
    const anchorTs = object.anchors[0]?.time ? Date.parse(object.anchors[0].time) : Number.NaN;
    if (typeof chart.getDataList === "function" && Number.isFinite(anchorTs)) {
      const curve = projectAnchoredVwapPixels(chart as Pick<Chart, "getDataList" | "convertToPixel">, anchorTs);
      if (curve.length >= 2) {
        return curve.slice(1).some((point, index) => segmentIntersectsBox(curve[index]!, point, box));
      }
      if (curve.length === 1) return pointInBox(curve[0]!, box);
    }
    return points.some((point) => pointInBox(point, box));
  }
  if (object.kind === "horizontal_line") return points.some((point) => point.y >= box.top && point.y <= box.bottom);
  if (object.kind === "vertical_line") return points.some((point) => point.x >= box.left && point.x <= box.right);
  if (object.kind === "rectangle" || object.kind === "risk_reward") return rectangleIntersects(points, box);
  if (object.kind === "ray" && points.length >= 2)
    return parametricLineIntersectsBox(points[0]!, subtract(points[1]!, points[0]!), box, 0);
  if (object.kind === "parallel_channel" && points.length >= 3) {
    const direction = subtract(points[1]!, points[0]!);
    return (
      parametricLineIntersectsBox(points[0]!, direction, box, Number.NEGATIVE_INFINITY) ||
      parametricLineIntersectsBox(points[2]!, direction, box, Number.NEGATIVE_INFINITY)
    );
  }
  if (object.kind === "fibonacci_retracement" && points.length >= 2) {
    // 与自研 overlay 的有界线段一致：命中判定必须限定在锚点区间内，
    // 否则框选会在空白处命中（全宽线用的就是无界 y 带）。
    return RETRACEMENT_LEVELS.some((level) =>
      segmentIntersectsBox(
        { x: points[0]!.x, y: points[1]!.y + (points[0]!.y - points[1]!.y) * level },
        { x: points[1]!.x, y: points[1]!.y + (points[0]!.y - points[1]!.y) * level },
        box,
      ),
    );
  }
  if (object.kind === "fibonacci_extension" && points.length >= 3) {
    return EXTENSION_LEVELS.some((level) =>
      segmentIntersectsBox(
        { x: points[0]!.x, y: points[2]!.y + (points[1]!.y - points[0]!.y) * level },
        { x: points[1]!.x, y: points[2]!.y + (points[1]!.y - points[0]!.y) * level },
        box,
      ),
    );
  }
  // 射线族：框选的命中与画法同一套斜率——江恩 ±倍数、扇形斐波档，
  // 退化（两锚同 x，斜率无定义）时只按两个锚点本身判。
  if (object.kind === "gann_fan" && points.length >= 2) {
    const base = fanBaseSlope(points[0]!, points[1]!);
    if (base === null) return points.some((point) => pointInBox(point, box));
    return (
      points.some((point) => pointInBox(point, box)) ||
      GANN_SLOPE_MULTIPLIERS.some(({ multiplier }) =>
        [base * multiplier, -base * multiplier].some((slope) =>
          parametricLineIntersectsBox(points[0]!, { x: 1, y: slope }, box, 0),
        ),
      )
    );
  }
  if (object.kind === "fibonacci_fan" && points.length >= 2) {
    const base = fanBaseSlope(points[0]!, points[1]!);
    if (base === null) return points.some((point) => pointInBox(point, box));
    return (
      points.some((point) => pointInBox(point, box)) ||
      FIB_FAN_LEVELS.some((level) =>
        parametricLineIntersectsBox(
          points[0]!,
          {
            x: points[1]!.x - points[0]!.x,
            y: (points[1]!.y - points[0]!.y) * level,
          },
          box,
          0,
        ),
      )
    );
  }
  return points.slice(1).some((point, index) => segmentIntersectsBox(points[index]!, point, box));
}

function projectAsset(object: ChartAsset, chart: Pick<Chart, "convertToPixel">): PixelPoint[] {
  const source = toOverlayPoints(object.anchors);
  if (!source.length) return [];
  return (chart.convertToPixel(source) as Array<Partial<PixelPoint>>).flatMap((point) => {
    if (!Number.isFinite(point.x) || !Number.isFinite(point.y)) return [];
    return [{ x: point.x!, y: point.y! }];
  });
}

function pointInBox(point: PixelPoint, box: SelectionBox): boolean {
  return point.x >= box.left && point.x <= box.right && point.y >= box.top && point.y <= box.bottom;
}

function rectangleIntersects(points: PixelPoint[], box: SelectionBox): boolean {
  if (points.length < 2) return false;
  const left = Math.min(points[0]!.x, points[1]!.x);
  const right = Math.max(points[0]!.x, points[1]!.x);
  const top = Math.min(...points.map((point) => point.y));
  const bottom = Math.max(...points.map((point) => point.y));
  return left <= box.right && right >= box.left && top <= box.bottom && bottom >= box.top;
}

function subtract(end: PixelPoint, start: PixelPoint): PixelPoint {
  return { x: end.x - start.x, y: end.y - start.y };
}

/** Slab clipping handles rays and infinite lines without arbitrary extension distances. */
function parametricLineIntersectsBox(
  origin: PixelPoint,
  direction: PixelPoint,
  box: SelectionBox,
  minimumT: number,
): boolean {
  if (direction.x === 0 && direction.y === 0) return pointInBox(origin, box);
  let enter = Number.NEGATIVE_INFINITY;
  let exit = Number.POSITIVE_INFINITY;
  for (const [originValue, delta, minimum, maximum] of [
    [origin.x, direction.x, box.left, box.right],
    [origin.y, direction.y, box.top, box.bottom],
  ] as const) {
    if (Math.abs(delta) < 1e-9) {
      if (originValue < minimum || originValue > maximum) return false;
      continue;
    }
    const first = (minimum - originValue) / delta;
    const second = (maximum - originValue) / delta;
    enter = Math.max(enter, Math.min(first, second));
    exit = Math.min(exit, Math.max(first, second));
  }
  return exit >= Math.max(enter, minimumT);
}

function segmentIntersectsBox(start: PixelPoint, end: PixelPoint, box: SelectionBox): boolean {
  if (pointInBox(start, box) || pointInBox(end, box)) return true;
  const direction = subtract(end, start);
  let enter = 0;
  let exit = 1;
  for (const [originValue, delta, minimum, maximum] of [
    [start.x, direction.x, box.left, box.right],
    [start.y, direction.y, box.top, box.bottom],
  ] as const) {
    if (Math.abs(delta) < 1e-9) {
      if (originValue < minimum || originValue > maximum) return false;
      continue;
    }
    const first = (minimum - originValue) / delta;
    const second = (maximum - originValue) / delta;
    enter = Math.max(enter, Math.min(first, second));
    exit = Math.min(exit, Math.max(first, second));
  }
  return exit >= enter;
}
