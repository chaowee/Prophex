import { registerOverlay } from "klinecharts";

import { TOOL_META } from "./chart-tool-meta";
import { figureStyles, noteFigure, type FigureStyles, type Point } from "./chart-overlay-figure";

/**
 * 艾略特波浪的两件工具：**推动浪**（5 锚，记号 1–5）与**修正浪**（3 锚，记号 A/B/C）。
 * 两者是两种画法、两套锚点语义，所以是两个 kind；住同一个文件只因为折线 + 顶点记号的
 * 画法是同一份（与谐波的顶点标注同族产出，见 `chart-harmonic-overlay.ts`）。
 *
 * 有一版 8 锚合链工具（`elliott_wave`），退役删除：画一条"完整循环"
 * 要八次点击、中途无语义可依，拆开才是两个各自说得清的工具。同文件不再保留它的 overlay。
 */

const IMPULSE_LABELS = ["1", "2", "3", "4", "5"] as const;
const CORRECTION_LABELS = ["A", "B", "C"] as const;

export function registerElliottOverlay() {
  registerOverlay({
    name: TOOL_META.elliott_impulse.overlayName,
    totalStep: TOOL_META.elliott_impulse.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ bounding, coordinates, overlay }) => [
      ...waveFigures(coordinates, IMPULSE_LABELS, figureStyles(overlay), bounding),
      ...noteFigure(coordinates, overlay, bounding),
    ],
  });
  registerOverlay({
    name: TOOL_META.elliott_correction.overlayName,
    totalStep: TOOL_META.elliott_correction.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ bounding, coordinates, overlay }) => [
      ...waveFigures(coordinates, CORRECTION_LABELS, figureStyles(overlay), bounding),
      ...noteFigure(coordinates, overlay, bounding),
    ],
  });
}

function waveFigures(
  coordinates: Point[],
  labels: readonly string[],
  styles: FigureStyles,
  bounding?: { width: number; height: number },
) {
  if (coordinates.length < 2) return [];
  const figures: Array<{ type: string; attrs: Record<string, unknown>; styles: unknown }> = [
    { type: "line", attrs: { coordinates }, styles: styles.line },
    ...coordinates.map((point) => ({
      type: "circle",
      attrs: { x: point.x, y: point.y, r: 2.5 },
      styles: styles.circle,
    })),
  ];
  coordinates.forEach((point, index) => {
    const label = labels[index];
    if (!label) return;
    const x = point.x + 7;
    const y = point.y - 18;
    figures.push({
      type: "text",
      attrs: {
        x: bounding ? Math.min(Math.max(4, x), bounding.width - 4) : x,
        y: bounding ? Math.min(Math.max(14, y), bounding.height - 4) : y,
        text: label,
      },
      styles: styles.text,
    });
  });
  return figures;
}
