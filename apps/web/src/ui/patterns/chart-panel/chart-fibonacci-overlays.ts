import { registerOverlay, type Chart } from "klinecharts";

import { EXTENSION_LEVELS, RETRACEMENT_LEVELS } from "@/generated/gateway-contracts";

import { resolveSubBarCoordinates } from "./chart-line-overlays";
import {
  figureStyles,
  labelPosition,
  noteFigure,
  type Bounding,
  type FigureStyles,
  type Point,
} from "./chart-overlay-figure";
import { TOOL_META } from "./chart-tool-meta";
import { dataPricePrecision, formatGroupedPrice } from "./chart-utils";

function chartPrecision(chart?: Chart): number {
  const list = typeof chart?.getDataList === "function" ? chart.getDataList() : [];
  return dataPricePrecision(list);
}

export function registerFibonacciOverlays(): void {
  registerOverlay({
    name: "prophexFibonacciRetracement",
    totalStep: TOOL_META.fibonacci_retracement.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const resolved = resolveSubBarCoordinates(coordinates, overlay.points ?? [], chart);
      return [
        ...fibonacciRetracementFigures(
          resolved,
          overlay.points,
          figureStyles(overlay),
          bounding,
          chartPrecision(chart),
        ),
        ...noteFigure(resolved, overlay, bounding),
      ];
    },
  });

  registerOverlay({
    name: "prophexFibonacciExtension",
    totalStep: TOOL_META.fibonacci_extension.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const resolved = resolveSubBarCoordinates(coordinates, overlay.points ?? [], chart);
      return [
        ...fibonacciExtensionFigures(resolved, overlay.points, figureStyles(overlay), bounding, chartPrecision(chart)),
        ...noteFigure(resolved, overlay, bounding),
      ];
    },
  });
}

function fibonacciRetracementFigures(
  coordinates: Point[],
  values: Array<{ value?: number }>,
  styles: FigureStyles,
  bounding?: Bounding,
  decimals: number = 2,
) {
  const [first, second] = coordinates;
  if (!first || !second) return [];
  const firstValue = values[0]?.value;
  const secondValue = values[1]?.value;
  return RETRACEMENT_LEVELS.flatMap((level) => {
    const y = second.y + (first.y - second.y) * level;
    const text = `${(level * 100).toFixed(1)}%${
      Number.isFinite(firstValue) && Number.isFinite(secondValue)
        ? ` ${formatGroupedPrice(secondValue! + (firstValue! - secondValue!) * level, decimals)}`
        : ""
    }`;
    return [
      {
        type: "line",
        attrs: {
          coordinates: [
            { x: first.x, y },
            { x: second.x, y },
          ],
        },
        styles: styles.line,
      },
      {
        type: "text",
        attrs: {
          ...labelPosition({ x: second.x, y }, text, styles, bounding),
          text,
          baseline: "middle",
        },
        styles: styles.text,
      },
    ];
  });
}

function fibonacciExtensionFigures(
  coordinates: Point[],
  values: Array<{ value?: number }>,
  styles: FigureStyles,
  bounding?: Bounding,
  decimals: number = 2,
) {
  const [start, end, pivot] = coordinates;
  if (!start || !end || !pivot) return [];
  const startValue = values[0]?.value;
  const endValue = values[1]?.value;
  const pivotValue = values[2]?.value;
  return EXTENSION_LEVELS.flatMap((level) => {
    const y = pivot.y + (end.y - start.y) * level;
    const text = `${(level * 100).toFixed(1)}%${
      Number.isFinite(startValue) && Number.isFinite(endValue) && Number.isFinite(pivotValue)
        ? ` ${formatGroupedPrice(pivotValue! + (endValue! - startValue!) * level, decimals)}`
        : ""
    }`;
    return [
      {
        type: "line",
        attrs: {
          coordinates: [
            { x: start.x, y },
            { x: end.x, y },
          ],
        },
        styles: styles.line,
      },
      {
        type: "text",
        attrs: {
          ...labelPosition({ x: end.x, y }, text, styles, bounding),
          text,
          baseline: "middle",
        },
        styles: styles.text,
      },
    ];
  });
}
