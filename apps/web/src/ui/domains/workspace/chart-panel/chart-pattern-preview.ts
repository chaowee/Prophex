import { registerOverlay } from "klinecharts";

import { resolveSubBarCoordinates } from "./chart-line-overlays";
import { figureStyles, noteFigure, type Bounding, type FigureStyles, type Point } from "./chart-overlay-figure";

const PATTERN_BOUNDS_OVERLAY_NAME = "prophexPatternBounds";

export function registerPatternBoundsOverlay() {
  registerOverlay({
    name: PATTERN_BOUNDS_OVERLAY_NAME,
    totalStep: 5,
    needDefaultPointFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const resolved = resolveSubBarCoordinates(coordinates, overlay.points ?? [], chart);
      return [
        ...patternBoundsFigures(resolved, figureStyles(overlay), bounding),
        ...noteFigure(resolved, overlay, bounding),
      ];
    },
  });
}

function orderedSegment([first, second]: [Point, Point]): [Point, Point] {
  return first.x <= second.x ? [first, second] : [second, first];
}

function patternBoundsFigures(coordinates: Point[], styles: FigureStyles, bounding?: Bounding) {
  const [upperStart, upperEnd, lowerStart, lowerEnd] = coordinates;
  if (!upperStart || !upperEnd || !lowerStart || !lowerEnd) return [];
  const upper = orderedSegment([upperStart, upperEnd]);
  const lower = orderedSegment([lowerStart, lowerEnd]);
  return [
    {
      type: "polygon",
      attrs: { coordinates: [upper[0], upper[1], lower[1], lower[0]] },
      styles: { ...styles.rect, style: "fill" },
      ignoreEvent: true,
    },
    { type: "line", attrs: { coordinates: [upperStart, upperEnd] }, styles: styles.line },
    { type: "line", attrs: { coordinates: [lowerStart, lowerEnd] }, styles: styles.line },
    ...apexStubs(upper, lower, styles, bounding),
    ...coordinates.slice(0, 4).map((point) => ({
      type: "circle" as const,
      attrs: { x: point.x, y: point.y, r: 2 },
      styles: styles.circle,
    })),
  ];
}

/** 仅当上下边界在第二触点右前方收敛（`t > 1 && u > 1`）时绘制顶点延长虚线；喇叭口发散或已交叉形态不反向画虚线。 */
function apexStubs(upper: [Point, Point], lower: [Point, Point], styles: FigureStyles, bounding?: Bounding) {
  const intersection = forwardApexIntersection(upper, lower, bounding);
  if (!intersection) return [];
  const dashed = { ...styles.line, style: "dashed", dashedValue: [4, 4] };
  return [
    { type: "line", attrs: { coordinates: [upper[1], intersection] }, styles: dashed, ignoreEvent: true },
    { type: "line", attrs: { coordinates: [lower[1], intersection] }, styles: dashed, ignoreEvent: true },
  ];
}

function forwardApexIntersection([a, b]: [Point, Point], [c, d]: [Point, Point], bounding?: Bounding): Point | null {
  const denominator = (b.x - a.x) * (d.y - c.y) - (b.y - a.y) * (d.x - c.x);
  if (Math.abs(denominator) < 1e-9) return null;
  const t = ((c.x - a.x) * (d.y - c.y) - (c.y - a.y) * (d.x - c.x)) / denominator;
  const u = ((c.x - a.x) * (b.y - a.y) - (c.y - a.y) * (b.x - a.x)) / denominator;
  if (!Number.isFinite(t) || !Number.isFinite(u) || t <= 1 || u <= 1) return null;
  const apex = { x: a.x + t * (b.x - a.x), y: a.y + t * (b.y - a.y) };
  const maxSpanX = (bounding?.width ?? 1200) * 3;
  if (apex.x - Math.max(b.x, d.x) > maxSpanX) return null;
  return apex;
}
