import { registerOverlay } from "klinecharts";

import { FIB_FAN_LEVELS, GANN_SLOPE_MULTIPLIERS } from "@/generated/gateway-contracts";
import { clipParametricLine, resolveSubBarCoordinates } from "./chart-line-overlays";
import { TOOL_META } from "./chart-tool-meta";
import { estimateTextWidth, figureStyles, noteFigure, type FigureStyles, type Point } from "./chart-overlay-figure";

export function registerFanOverlays() {
  registerOverlay({
    name: TOOL_META.gann_fan.overlayName,
    totalStep: TOOL_META.gann_fan.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const resolved = resolveSubBarCoordinates(coordinates, overlay.points ?? [], chart);
      return [...gannFanFigures(resolved, figureStyles(overlay), bounding), ...noteFigure(resolved, overlay, bounding)];
    },
  });
  registerOverlay({
    name: TOOL_META.fibonacci_fan.overlayName,
    totalStep: TOOL_META.fibonacci_fan.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const resolved = resolveSubBarCoordinates(coordinates, overlay.points ?? [], chart);
      return [
        ...fibonacciFanFigures(resolved, figureStyles(overlay), bounding),
        ...noteFigure(resolved, overlay, bounding),
      ];
    },
  });
}

type Ray = { slope: number; label: string };
type Bounding = { width: number; height: number };

/**
 * 从原点向右发射一束射线，使用四边 Liang-Barsky 裁剪截取视口 `[0, width] x [0, height]` 内的可见段：
 * 陡峭角度线从上下沿穿出、或原点滚出左屏外时仍精确绘制，不再整条闪烁消失；标签自动内缩吸附在穿出边。
 */
function rayFigures(origin: Point, rays: ReadonlyArray<Ray>, styles: FigureStyles, bounding: Bounding) {
  const figures: Array<{ type: string; attrs: Record<string, unknown>; styles: unknown }> = [];
  const size = typeof styles.text.size === "number" ? styles.text.size : 14;
  for (const { slope, label } of rays) {
    const clipped = clipParametricLine(origin, { x: 1, y: slope }, bounding, 0);
    if (!clipped) continue;
    const [enter, exit] = clipped;
    if (Math.hypot(exit.x - enter.x, exit.y - enter.y) < 1) continue;
    figures.push({
      type: "line",
      attrs: { coordinates: [enter, exit] },
      styles: styles.line,
    });
    const textWidth = estimateTextWidth(label, size);
    const labelX = Math.min(Math.max(4, exit.x - textWidth - 4), Math.max(4, bounding.width - textWidth - 4));
    const labelY =
      exit.y <= 1
        ? Math.min(bounding.height - 4, size + 2)
        : exit.y >= bounding.height - 1
          ? Math.max(size, bounding.height - 6)
          : Math.min(Math.max(size, exit.y - 6), bounding.height - 4);
    figures.push({
      type: "text",
      attrs: { x: labelX, y: labelY, text: label },
      styles: styles.text,
    });
  }
  return figures;
}

/** 两点的正向斜率；尺度点位于原点左侧或同 x 时返回 null（对齐后端 `outside_ray_domain`）。 */
function forwardSlopeOf(start: Point, end: Point): number | null {
  const run = end.x - start.x;
  if (run <= 1e-9) return null;
  return (end.y - start.y) / run;
}

function gannFanFigures(coordinates: Point[], styles: FigureStyles, bounding?: Bounding) {
  const [origin, scale] = coordinates;
  if (!origin || !scale || !bounding) return [];
  const base = forwardSlopeOf(origin, scale);
  if (base === null) return [];
  const rays: Ray[] = GANN_SLOPE_MULTIPLIERS.flatMap(({ label, multiplier }) => [
    { slope: base * multiplier, label },
    { slope: -base * multiplier, label },
  ]);
  return rayFigures(origin, rays, styles, bounding);
}

function fibonacciFanFigures(coordinates: Point[], styles: FigureStyles, bounding?: Bounding) {
  const [origin, trend] = coordinates;
  if (!origin || !trend || !bounding) return [];
  const base = forwardSlopeOf(origin, trend);
  if (base === null) return [];
  const rays: Ray[] = FIB_FAN_LEVELS.map((level) => ({
    slope: base * level,
    label: `${(level * 100).toFixed(1)}%`,
  }));
  return rayFigures(origin, rays, styles, bounding);
}
