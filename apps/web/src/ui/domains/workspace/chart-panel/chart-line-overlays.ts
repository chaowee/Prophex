import { registerOverlay, type Chart, type OverlayFigure } from "klinecharts";

import { TOOL_META } from "./chart-tool-meta";
import {
  estimateTextWidth,
  figureStyles,
  noteFigure,
  readNote,
  type Bounding,
  type FigureStyles,
  type Point,
} from "./chart-overlay-figure";
import { parseTimeframeMs } from "./chart-utils";

const HIT_LINE_WIDTH = 10;

function periodMsFromChart(chart?: Chart): number | null {
  if (!chart || typeof chart.getPeriod !== "function") return null;
  const period = chart.getPeriod();
  if (!period) return null;
  const unitMap: Record<string, string> = { minute: "m", hour: "h", day: "d", week: "w" };
  const suffix = unitMap[period.type];
  return suffix ? parseTimeframeMs(`${period.span}${suffix}`) : null;
}

/**
 * 小周期多锚图层切到大周期后，若不同时间戳的锚点落在同一根大周期 K 线上（`x` 相同而 `timestamp` 不同），
 * 按时间戳在当前周期内的相对位置做亚根像素插值，防止趋势线/扇形/回撤坍缩成竖线或零宽消失。
 */
export function resolveSubBarCoordinates(
  coordinates: Point[],
  points: ReadonlyArray<{ timestamp?: number }>,
  chart?: Chart,
): Point[] {
  if (coordinates.length < 2) return coordinates;
  const periodMs = periodMsFromChart(chart);
  const barSpace = typeof chart?.getBarSpace === "function" ? chart.getBarSpace() : null;
  // 与后端 `anchor_pair_slope` 同口径：按完整单根步距 `bar` 映射时间占比，不做 0.8× 压缩导致斜率偏陡。
  const spanPx = Math.max(6, barSpace ? barSpace.bar : 8);
  const result = coordinates.map((coord) => ({ ...coord }));
  const visited = new Set<number>();

  for (let i = 0; i < result.length; i += 1) {
    if (visited.has(i)) continue;
    const ti = points[i]?.timestamp;
    if (!Number.isFinite(ti)) continue;
    const samePixelGroup: number[] = [i];
    for (let j = i + 1; j < result.length; j += 1) {
      if (visited.has(j)) continue;
      const tj = points[j]?.timestamp;
      if (Number.isFinite(tj) && Math.abs(result[j]!.x - result[i]!.x) < 0.5) {
        samePixelGroup.push(j);
      }
    }
    for (const idx of samePixelGroup) visited.add(idx);
    if (samePixelGroup.length < 2) continue;
    const timestamps = samePixelGroup.map((idx) => points[idx]!.timestamp!);
    const minTs = Math.min(...timestamps);
    const maxTs = Math.max(...timestamps);
    if (maxTs <= minTs) continue;
    const denom = periodMs && periodMs > maxTs - minTs ? periodMs : Math.max(1, maxTs - minTs);
    const centerTs = (minTs + maxTs) / 2;
    const baseX = result[i]!.x;
    for (const idx of samePixelGroup) {
      const offsetRatio = Math.max(-0.5, Math.min(0.5, (points[idx]!.timestamp! - centerTs) / denom));
      result[idx] = { x: baseX + offsetRatio * spanPx, y: result[idx]!.y };
    }
  }
  return result;
}

/** 双层线图元：10px 透明宽热区保障高分屏点选灵敏度 + 1px 视觉线保持精致度。 */
export function interactiveLineFigures(coordinates: Point[], styles: FigureStyles) {
  if (coordinates.length < 2) return [];
  return [
    {
      type: "line",
      attrs: { coordinates },
      styles: { ...styles.line, color: "transparent", size: HIT_LINE_WIDTH, style: "solid" },
    },
    {
      type: "line",
      attrs: { coordinates },
      styles: styles.line,
      ignoreEvent: true,
    },
  ];
}

/** 无限直线或射线裁剪至画布视口 `[0, width] x [0, height]`。 */
export function clipParametricLine(
  origin: Point,
  direction: Point,
  bounding: Bounding,
  minT: number,
): [Point, Point] | null {
  if (Math.abs(direction.x) < 1e-9 && Math.abs(direction.y) < 1e-9) return null;
  let tEnter = minT;
  let tExit = Number.POSITIVE_INFINITY;
  for (const [p0, d, minBound, maxBound] of [
    [origin.x, direction.x, 0, bounding.width],
    [origin.y, direction.y, 0, bounding.height],
  ] as const) {
    if (Math.abs(d) < 1e-9) {
      if (p0 < minBound || p0 > maxBound) return null;
      continue;
    }
    const t1 = (minBound - p0) / d;
    const t2 = (maxBound - p0) / d;
    tEnter = Math.max(tEnter, Math.min(t1, t2));
    tExit = Math.min(tExit, Math.max(t1, t2));
  }
  if (!Number.isFinite(tEnter) || !Number.isFinite(tExit) || tExit < tEnter) return null;
  return [
    { x: origin.x + tEnter * direction.x, y: origin.y + tEnter * direction.y },
    { x: origin.x + tExit * direction.x, y: origin.y + tExit * direction.y },
  ];
}

function horizontalNoteFigure(y: number, overlay: { extendData?: unknown; styles: unknown }, bounding: Bounding) {
  const note = readNote(overlay.extendData);
  if (!note) return [];
  const styles = figureStyles(overlay);
  const size = typeof styles.text.size === "number" ? styles.text.size : 14;
  const width = estimateTextWidth(note, size, 24);
  const x = Math.max(8, bounding.width - width - 12);
  const textY = y > size + 10 ? y - 6 : Math.min(bounding.height - 4, y + size + 4);
  return [
    {
      type: "text",
      attrs: { x, y: textY, text: note },
      styles: styles.text,
      ignoreEvent: true,
    },
  ];
}

export function registerLineOverlays(): void {
  registerOverlay({
    name: TOOL_META.horizontal_line.overlayName,
    totalStep: TOOL_META.horizontal_line.requiredAnchors + 1,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: false,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ bounding, coordinates, overlay }) => {
      const point = coordinates[0];
      if (!point) return [];
      const styles = figureStyles(overlay);
      const lineCoords: Point[] = [
        { x: 0, y: point.y },
        { x: bounding.width, y: point.y },
      ];
      return [...interactiveLineFigures(lineCoords, styles), ...horizontalNoteFigure(point.y, overlay, bounding)];
    },
  });

  registerOverlay({
    name: TOOL_META.vertical_line.overlayName,
    totalStep: TOOL_META.vertical_line.requiredAnchors + 1,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: false,
    createPointFigures: ({ bounding, coordinates, overlay }) => {
      const point = coordinates[0];
      if (!point) return [];
      const styles = figureStyles(overlay);
      const lineCoords: Point[] = [
        { x: point.x, y: 0 },
        { x: point.x, y: bounding.height },
      ];
      return [...interactiveLineFigures(lineCoords, styles), ...noteFigure([{ x: point.x, y: 24 }], overlay, bounding)];
    },
  });

  registerOverlay({
    name: TOOL_META.trend_line.overlayName,
    totalStep: TOOL_META.trend_line.requiredAnchors + 1,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const resolved = resolveSubBarCoordinates(coordinates, overlay.points, chart);
      const [start, end] = resolved;
      if (!start || !end) return [];
      const styles = figureStyles(overlay);
      return [...interactiveLineFigures([start, end], styles), ...noteFigure(resolved, overlay, bounding)];
    },
  });

  registerOverlay({
    name: TOOL_META.ray.overlayName,
    totalStep: TOOL_META.ray.requiredAnchors + 1,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const resolved = resolveSubBarCoordinates(coordinates, overlay.points, chart);
      const [origin, through] = resolved;
      if (!origin || !through) return [];
      const styles = figureStyles(overlay);
      const clipped = clipParametricLine(origin, { x: through.x - origin.x, y: through.y - origin.y }, bounding, 0);
      if (!clipped) return [];
      return [...interactiveLineFigures(clipped, styles), ...noteFigure(resolved, overlay, bounding)];
    },
  });

  registerOverlay({
    name: TOOL_META.parallel_channel.overlayName,
    totalStep: TOOL_META.parallel_channel.requiredAnchors + 1,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const resolved = resolveSubBarCoordinates(coordinates, overlay.points, chart);
      const [first, second, third] = resolved;
      if (!first || !second) return [];
      const styles = figureStyles(overlay);
      const dir = { x: second.x - first.x, y: second.y - first.y };
      const baseClipped = clipParametricLine(first, dir, bounding, Number.NEGATIVE_INFINITY);
      if (!baseClipped) return [];
      const figures: OverlayFigure[] = [...interactiveLineFigures(baseClipped, styles)];
      if (third) {
        const parallelClipped = clipParametricLine(third, dir, bounding, Number.NEGATIVE_INFINITY);
        if (parallelClipped) {
          figures.push(
            {
              type: "polygon",
              attrs: {
                coordinates: [baseClipped[0], baseClipped[1], parallelClipped[1], parallelClipped[0]],
              },
              styles: { ...styles.rect, style: "fill" },
              ignoreEvent: true,
            },
            ...interactiveLineFigures(parallelClipped, styles),
          );
          const midOrigin = { x: (first.x + third.x) / 2, y: (first.y + third.y) / 2 };
          const midClipped = clipParametricLine(midOrigin, dir, bounding, Number.NEGATIVE_INFINITY);
          if (midClipped) {
            figures.push({
              type: "line",
              attrs: { coordinates: midClipped },
              styles: { ...styles.line, style: "dashed", dashedValue: [4, 4] },
              ignoreEvent: true,
            });
          }
        }
      }
      return [...figures, ...noteFigure(resolved, overlay, bounding)];
    },
  });
}
