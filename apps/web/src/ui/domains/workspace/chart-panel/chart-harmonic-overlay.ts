import { registerOverlay, type Chart } from "klinecharts";

import { currentUiLanguage, joinList, translate } from "@/ui/lib/i18n/ui-language";
import type { HarmonicRatioKey, OutputLanguage } from "@/generated/gateway-contracts";
import { TOOL_META } from "./chart-tool-meta";
import {
  figureStyles,
  labelPosition,
  noteFigure,
  type Bounding,
  type FigureStyles,
  type Point,
} from "./chart-overlay-figure";
import {
  HARMONIC_FAMILY_LABELS,
  harmonicBand,
  harmonicProjection,
  matchingHarmonicFamilies,
  measureXabcdLegs,
  nearestHarmonicFamily,
  type HarmonicMeasurement,
} from "./chart-harmonic-templates";

/**
 * `harmonic` 图元（B 谐波充盈）+ 手画谐波的一整套读数：五锚折线 X→A→B→C→D，
 * 顶点标字母，四条腿各标实测比值；画完按网关同表（`chart-harmonic-templates`，逐值钉
 * gate-contract）逐族判达标；绘制到 C 之后实时投影 D 的 PRZ——**明确标「投影」**：
 * 它是模板比值推出来的区域，不是已发生的事实（AGENTS §2）。
 *
 * 谐波画法自成一族——五个锚点各自实心点 + 折线，与两锚趋势线、三锚通道不同形，独立成模块。
 *
 * klinecharts 的步骤语义：绘制中 `currentStep` ∈ [1, totalStep-1]（第 5 步 = X/A/B/C 已落定、
 * D 跟着指针），画完与预置锚点的资产都是 `OVERLAY_DRAW_STEP_FINISHED`（-1）。
 */

const HARMONIC_LETTERS = ["X", "A", "B", "C", "D"] as const;

/** 五组腿长比值标签（含 Cypher 族专用的 `CD/XC`）：`leg` 是坐标对下标。 */
const LEG_RATIO_LABELS: ReadonlyArray<{
  key: HarmonicRatioKey;
  text: string;
  leg: readonly [number, number];
  dy?: number;
}> = [
  { key: "ab_xa", text: "AB/XA", leg: [1, 2] },
  { key: "bc_ab", text: "BC/AB", leg: [2, 3] },
  { key: "cd_bc", text: "CD/BC", leg: [3, 4], dy: -12 },
  { key: "cd_xc", text: "CD/XC", leg: [0, 4], dy: 8 },
  { key: "ad_xa", text: "AD/XA", leg: [1, 4] },
];

export function registerHarmonicOverlay() {
  registerOverlay({
    name: TOOL_META.harmonic.overlayName,
    totalStep: TOOL_META.harmonic.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const styles = figureStyles(overlay);
      const drawing = overlay.currentStep >= 1;
      // 绘制中最后一个坐标是跟着指针的悬停点，不是已落定的锚点：比值与族判定只吃**已落定**的点。
      const placed = drawing ? overlay.points.slice(0, Math.max(0, overlay.currentStep - 1)) : overlay.points;
      const measurement = measureXabcdLegs(placed);
      return [
        ...harmonicFigures(coordinates, styles, !drawing),
        ...harmonicLabels(coordinates, placed, measurement, styles, bounding),
        ...harmonicSummary(coordinates, measurement, styles, bounding, !drawing, currentUiLanguage()),
        ...przFigures(
          coordinates,
          placed,
          measurement,
          overlay.currentStep,
          styles,
          bounding,
          currentUiLanguage(),
          chart,
        ),
        ...noteFigure(coordinates, overlay, bounding),
      ];
    },
  });
}

function harmonicFigures(coordinates: Point[], styles: FigureStyles, complete: boolean) {
  if (coordinates.length < 2) return [];
  const figures: Array<{ type: string; attrs: Record<string, unknown>; styles: unknown }> = [
    { type: "line", attrs: { coordinates }, styles: styles.line },
  ];
  // AD 对角线（虚线）：谐波的判据腿不在折线上，画出来 D 的落点才读得出"回到哪"。
  if (complete && coordinates.length >= 5) {
    figures.push({
      type: "line",
      attrs: { coordinates: [coordinates[1]!, coordinates[4]!] },
      styles: { ...styles.line, style: "dashed" },
    });
  }
  figures.push(
    ...coordinates.map((point) => ({
      type: "circle",
      attrs: { x: point.x, y: point.y, r: 2.5 },
      styles: styles.circle,
    })),
  );
  return figures;
}

function offsetLabel(point: Point, dx: number, dy: number, bounding?: Bounding) {
  const x = point.x + dx;
  const y = point.y + dy;
  if (!bounding) return { x, y };
  return {
    x: Math.min(Math.max(4, x), bounding.width - 4),
    y: Math.min(Math.max(14, y), bounding.height - 4),
  };
}

function harmonicLabels(
  coordinates: Point[],
  placed: Array<{ value?: number }>,
  measurement: HarmonicMeasurement | null,
  styles: FigureStyles,
  bounding?: Bounding,
) {
  const figures: Array<{ type: "text"; attrs: Record<string, unknown>; styles: unknown }> = [];
  // 顶点字母：落在已落定的锚点上（悬停中的那一点还没有名字）。
  placed.forEach((_, index) => {
    const point = coordinates[index];
    if (!point) return;
    figures.push({
      type: "text",
      attrs: { ...offsetLabel(point, 7, -18, bounding), text: HARMONIC_LETTERS[index] },
      styles: styles.text,
    });
  });
  // 四条腿的实测比值（两位小数）：悬停中的腿会跟着指针实时变——那是预览，不是结论。
  if (measurement) {
    for (const { key, text, leg, dy } of LEG_RATIO_LABELS) {
      const [from, to] = leg;
      const start = coordinates[from];
      const end = coordinates[to];
      const value = measurement.ratios[key];
      if (!start || !end || !placed[from] || !placed[to] || value === undefined) continue;
      figures.push({
        type: "text",
        attrs: {
          ...offsetLabel({ x: (start.x + end.x) / 2, y: (start.y + end.y) / 2 }, 6, dy ?? -12, bounding),
          text: `${text} ${value.toFixed(2)}`,
        },
        styles: styles.text,
      });
    }
  }
  return figures;
}

function harmonicSummary(
  coordinates: Point[],
  measurement: HarmonicMeasurement | null,
  styles: FigureStyles,
  bounding: Bounding | undefined,
  complete: boolean | undefined,
  language: OutputLanguage,
) {
  if (!complete || !measurement) return [];
  const point = coordinates[4];
  if (!point) return [];
  // 画完必有一句话：达标族、最近的族、或者"这不是 XABCD"——否定也要出声，
  // 沉默会被读成功能坏了（AGENTS §2：未知就说未知）。
  const text =
    measurement.bullish === null
      ? translate(
          measurement.nonMonotonicTime ? "锚点时间顺序交叉，无族判定" : "不是 X↕A↕B↕C↕D 交替结构，无族判定",
          language,
        )
      : (() => {
          const matched = matchingHarmonicFamilies(measurement, { complete: true });
          if (matched.length > 0) {
            return translate("达标：{families}", language, {
              families: joinList(
                language,
                matched.map((family) => translate(HARMONIC_FAMILY_LABELS[family], language)),
              ),
            });
          }
          const nearest = nearestHarmonicFamily(measurement);
          // 偏差按"超出带边最远的那条键"计——0% 也照实说"最近"而不假装达标。
          return nearest
            ? translate("无达标族 · 最近 {family}（偏差 {deviation}%）", language, {
                family: translate(HARMONIC_FAMILY_LABELS[nearest.family], language),
                deviation: (nearest.overshoot * 100).toFixed(1),
              })
            : null;
        })();
  if (!text) return [];
  return [
    {
      type: "text",
      attrs: { ...labelPosition(point, text, styles, bounding), text },
      styles: styles.text,
    },
  ];
}

/**
 * PRZ（潜在反转区）：X/A/B/C 落定、D 跟着指针的那一步实时投影。D 的价位由**每族自己的
 * 判据键**推出（多数族从 XA 量、Cypher 从 XC 量），达标族的区间取并集画成一带，
 * 标注写明是投影与参与投影的族名。
 */
function przFigures(
  coordinates: Point[],
  placed: Array<{ value?: number }>,
  measurement: HarmonicMeasurement | null,
  currentStep: number,
  styles: FigureStyles,
  bounding: Bounding | undefined,
  language: OutputLanguage,
  chart?: Pick<Chart, "convertToPixel">,
) {
  const drawingPRZStep = TOOL_META.harmonic.requiredAnchors;
  if (currentStep !== drawingPRZStep || placed.length < 4 || !measurement || measurement.bullish === null) {
    return [];
  }
  const [x, , , c] = coordinates;
  const xVal = placed[0]?.value;
  if (!x || !c || !bounding) return [];
  const families = matchingHarmonicFamilies(measurement, { complete: false });
  if (families.length === 0) return [];
  let top = Number.POSITIVE_INFINITY;
  let bottom = Number.NEGATIVE_INFINITY;
  const canConvertPrice = typeof chart?.convertToPixel === "function" && Number.isFinite(xVal);
  for (const family of families) {
    const { key, from } = harmonicProjection(family);
    const band = harmonicBand(family, key);
    if (!band) continue;
    const anchorIdx = from === "A" ? 1 : 3;
    const anchor = coordinates[anchorIdx];
    const anchorVal = placed[anchorIdx]?.value;
    if (!anchor) continue;
    // 在线性价格空间计算投影价位再映射到像素坐标，保证对数坐标下与 `measureXabcdLegs` 及后端判据严格一致。
    for (const ratio of band) {
      let y: number | undefined;
      if (canConvertPrice && Number.isFinite(anchorVal)) {
        const projectedPrice = anchorVal! + ratio * (xVal! - anchorVal!);
        const converted = chart!.convertToPixel([{ value: projectedPrice }]);
        const pt = Array.isArray(converted) ? converted[0] : converted;
        if (pt && typeof pt.y === "number" && Number.isFinite(pt.y)) {
          y = pt.y;
        }
      }
      if (y === undefined) {
        y = anchor.y + ratio * (x.y - anchor.y);
      }
      top = Math.min(top, y);
      bottom = Math.max(bottom, y);
    }
  }
  if (!Number.isFinite(top) || !Number.isFinite(bottom) || bottom - top < 1) return [];
  const names = joinList(
    language,
    families.map((family) => translate(HARMONIC_FAMILY_LABELS[family], language)),
  );
  const text = translate("PRZ（投影）· {families}", language, { families: names });
  return [
    {
      type: "rect",
      attrs: { x: c.x, y: top, width: Math.max(1, bounding.width - c.x), height: bottom - top },
      styles: { ...styles.rect, borderStyle: "dashed" },
    },
    {
      type: "text",
      attrs: { ...offsetLabel({ x: c.x + 6, y: top + 2 }, 0, 0, bounding), text },
      styles: styles.text,
    },
  ];
}
