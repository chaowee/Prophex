import { registerOverlay, type Chart, type KLineData } from "klinecharts";

import { currentUiLanguage, translate } from "@/ui/lib/i18n/ui-language";
import { PLAN_BOX_OVERLAY_NAME, planBoxHorizontalBounds } from "./chart-plan-box";
import { TOOL_META } from "./chart-tool-meta";
import {
  type Bounding,
  type FigureStyles,
  type Point,
  figureStyles,
  labelPosition,
  noteFigure,
  readNote,
} from "./chart-overlay-figure";
import { registerAnchoredVwapOverlay } from "./chart-anchored-vwap-overlay";
import { registerElliottOverlay } from "./chart-elliott-overlay";
import { registerFibonacciOverlays } from "./chart-fibonacci-overlays";
import { registerHarmonicOverlay } from "./chart-harmonic-overlay";
import { registerFanOverlays } from "./chart-fan-overlays";
import { registerLineOverlays, resolveSubBarCoordinates } from "./chart-line-overlays";
import { registerPatternBoundsOverlay } from "./chart-pattern-preview";
import { priceBandFigures } from "./chart-price-band";
import { suggestionColour, suggestionFillColour } from "./chart-suggestion-colours";
import { countBarsBetween, dataPricePrecision, formatDuration, formatGroupedPrice } from "./chart-utils";

let registered = false;

/** Custom tools use explicit geometry while retaining KLineCharts' default point controls. */
export function registerProphexOverlays() {
  if (registered) return;
  registered = true;
  // 谐波（五锚折线）、形态轮廓（四锚双边界）、射线族（江恩/扇形）与波浪各自成文件：
  // 这份文件顶着行数预算，而它们的画法各成一族。
  registerLineOverlays();
  registerAnchoredVwapOverlay();
  registerHarmonicOverlay();
  registerPatternBoundsOverlay();
  registerFanOverlays();
  registerElliottOverlay();
  registerOverlay({
    name: "prophexRectangle",
    totalStep: TOOL_META.rectangle.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const resolved = resolveSubBarCoordinates(coordinates, overlay.points ?? [], chart);
      return [...rectangleFigures(resolved, figureStyles(overlay)), ...noteFigure(resolved, overlay, bounding)];
    },
  });
  registerOverlay({
    name: "prophexPriceBand",
    totalStep: TOOL_META.rectangle.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ bounding, coordinates, overlay }) => {
      const figures = priceBandFigures(coordinates, figureStyles(overlay), bounding);
      // 带子完全在可视价格范围之外时什么都不画（连同标签）：画一条贴着边框的线会被读成
      // "带子就在那儿"。价格轴上看不见它，这里也不画。
      return figures.length > 0 ? [...figures, ...noteFigure(coordinates, overlay, bounding)] : [];
    },
  });
  registerOverlay({
    name: "prophexArrow",
    totalStep: TOOL_META.arrow.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ bounding, coordinates, overlay }) => [
      ...arrowFigures(coordinates, figureStyles(overlay)),
      ...noteFigure(coordinates, overlay, bounding),
    ],
  });
  registerOverlay({
    name: "prophexText",
    totalStep: TOOL_META.text.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ bounding, coordinates, overlay }) =>
      textFigures(coordinates, readNote(overlay.extendData), figureStyles(overlay), bounding),
  });
  registerOverlay({
    name: "prophexMarker",
    totalStep: TOOL_META.marker.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ bounding, coordinates, overlay }) =>
      markerFigures(coordinates, readNote(overlay.extendData), figureStyles(overlay), bounding),
  });
  registerOverlay({
    name: "prophexMeasure",
    totalStep: TOOL_META.measure.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => [
      ...measureFigures(
        coordinates,
        measureLabel(overlay.points, chartPrecision(chart), chartData(chart)),
        figureStyles(overlay),
        bounding,
      ),
      ...noteFigure(coordinates, overlay, bounding),
    ],
  });
  registerFibonacciOverlays();
  registerOverlay({
    // 报告方案框：**只读预览**用，与 `prophexRiskReward` 同一套图形（两个矩形 +
    // 入场线 + 盈亏比），所以这里不另写一份画法——那会多出一批必须同步的颜色字面量。
    // 差别全在点位上：三个点的 x 由 `chart-plan-box` 按下标投射出来，不是用户点的。
    // 它不在 `TOOL_META` 里、也不是任何 `ChartAssetKind`（接受后落的仍是三条横线），
    // 所以工具轨与锚点张数那些跨端整表断言一个字都不用动。
    name: PLAN_BOX_OVERLAY_NAME,
    totalStep: TOOL_META.risk_reward.requiredAnchors + 1,
    needDefaultPointFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      // 框的宽度在**渲染期**投射（每根像素宽 × `PLAN_BOX_BARS`），于是预览（三个点已分开）与
      // 存下来的对象（三个锚点同一时刻）走同一条路得到同一个框；右端再收进画布，
      // 免得那三个右端标签跑到看不见的地方。
      const bounds = planBoxHorizontalBounds(coordinates, chart.getBarSpace().bar, bounding);
      const entry = coordinates[0];
      const target = coordinates[1];
      const stop = coordinates[2];
      if (!bounds || !entry || !target || !stop) return [];
      const framed = [
        { x: bounds.left, y: entry.y },
        { x: bounds.right, y: target.y },
        { x: bounds.left, y: stop.y },
      ];
      return [
        ...riskRewardFigures(framed, overlay.points, figureStyles(overlay), bounding),
        ...noteFigure(framed, overlay, bounding),
      ];
    },
  });
  registerOverlay({
    name: "prophexRiskReward",
    totalStep: TOOL_META.risk_reward.requiredAnchors + 1,
    needDefaultPointFigure: true,
    performEventMoveForDrawing: ({ currentStep, points }) => {
      if (currentStep === 3) alignRiskRewardTime(points);
    },
    performEventPressedMove: ({ performPointIndex, points }) => {
      if (performPointIndex === 1) alignRiskRewardTime(points);
    },
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const resolved = resolveSubBarCoordinates(coordinates, overlay.points ?? [], chart);
      return [
        ...riskRewardFigures(resolved, overlay.points, figureStyles(overlay), bounding),
        ...noteFigure(resolved, overlay, bounding),
      ];
    },
  });
}

function textFigures(coordinates: Point[], note: string, styles: FigureStyles, bounding?: Bounding) {
  const point = coordinates[0];
  // 文本没有内容就没有图形：绘制端空提交已取消，这里不再用「文本」占位词兜底——
  // 它一旦出现，就是"一个写着占位词的图层"在冒充用户的判断（AGENTS §2）。
  if (!point || !note) return [];
  return [
    {
      type: "text",
      attrs: { ...labelPosition(point, note, styles, bounding), text: note },
      styles: styles.text,
    },
  ];
}
function markerFigures(coordinates: Point[], note: string, styles: FigureStyles, bounding?: Bounding) {
  const point = coordinates[0];
  if (!point) return [];
  // 空备注的标记就是一枚圆点：占位词「标记」不再冒充内容——标记的语义在位置上，
  // 没有文字时它照样成立；文本工具则根本不会带着空备注走到这里（绘制端已拦截）。
  const figures: Array<{ type: string; attrs: Record<string, unknown>; styles: unknown }> = [
    {
      type: "circle",
      attrs: { x: point.x, y: point.y, r: 6 },
      styles: styles.circle,
    },
  ];
  if (note) {
    figures.push({
      type: "text",
      attrs: { ...labelPosition(point, note, styles, bounding), text: note },
      styles: styles.text,
    });
  }
  return figures;
}
function rectangleFigures(coordinates: Point[], styles: FigureStyles) {
  const [first, second] = coordinates;
  if (!first || !second) return [];
  const left = Math.min(first.x, second.x);
  const right = Math.max(first.x, second.x);
  const top = Math.min(first.y, second.y);
  const bottom = Math.max(first.y, second.y);
  return [
    {
      type: "rect",
      attrs: { x: left, y: top, width: right - left, height: bottom - top },
      styles: styles.rect,
      ignoreEvent: true,
    },
    {
      type: "line",
      attrs: {
        coordinates: [
          { x: left, y: top },
          { x: right, y: top },
          { x: right, y: bottom },
          { x: left, y: bottom },
          { x: left, y: top },
        ],
      },
      styles: { ...styles.line, color: "transparent", size: 10, style: "solid" },
    },
  ];
}
function arrowFigures(coordinates: Point[], styles: FigureStyles) {
  const [start, end] = coordinates;
  return start && end
    ? [
        { type: "line", attrs: { coordinates }, styles: styles.line },
        {
          type: "polygon",
          attrs: { coordinates: arrowHead(start, end) },
          styles: styles.polygon,
        },
      ]
    : [];
}
/**
 * 标签的小数位是**品种精度**：读画布当前数据（与价格轴同一把尺，
 * `priceDecimalsOf`），再走千分位格式化。锚点价是像素反算的全精度浮点，按它定小数位
 * 会把浮点噪声（`125875.1664423383`）原样印上画布。数据拿不到（测试、画布未就绪）回落 2 位。
 */
function chartPrecision(chart?: Chart): number {
  return dataPricePrecision(chartData(chart));
}

function chartData(chart?: Chart): KLineData[] {
  return typeof chart?.getDataList === "function" ? chart.getDataList() : [];
}

function measureFigures(coordinates: Point[], text: string, styles: FigureStyles, bounding?: Bounding) {
  const end = coordinates[1];
  return end
    ? [
        { type: "line", attrs: { coordinates }, styles: styles.line },
        {
          type: "text",
          attrs: { ...labelPosition(end, text, styles, bounding), text },
          styles: styles.text,
        },
      ]
    : [];
}
function measureLabel(points: Array<{ value?: number; timestamp?: number }>, decimals: number, bars: KLineData[]) {
  const start = points[0]?.value;
  const end = points[1]?.value;
  if (!Number.isFinite(start) || !Number.isFinite(end)) return translate("测量", currentUiLanguage());
  const delta = end! - start!;
  const parts = [
    `${delta >= 0 ? "+" : ""}${formatGroupedPrice(delta, decimals)} (${start ? ((delta / start!) * 100).toFixed(2) : "--"}%)`,
  ];
  // 时间读数：两端的 timestamp **都能在数据里定位**才说根数与时长——
  // 一端不在就是"没量出来"，不是 0；时长也不单独给（它读的同一对锚点）。
  const [first, second] = points;
  if (Number.isFinite(first?.timestamp) && Number.isFinite(second?.timestamp)) {
    const barsCount = countBarsBetween(bars, first!.timestamp!, second!.timestamp!);
    if (barsCount !== null) {
      parts.push(
        translate("{count} 根", currentUiLanguage(), { count: barsCount }),
        formatDuration(second!.timestamp! - first!.timestamp!),
      );
    }
  }
  return parts.join(" · ");
}
function arrowHead(start: Point, end: Point) {
  const angle = Math.atan2(end.y - start.y, end.x - start.x);
  const size = 9;
  return [
    { x: end.x, y: end.y },
    {
      x: end.x - size * Math.cos(angle - Math.PI / 6),
      y: end.y - size * Math.sin(angle - Math.PI / 6),
    },
    {
      x: end.x - size * Math.cos(angle + Math.PI / 6),
      y: end.y - size * Math.sin(angle + Math.PI / 6),
    },
  ];
}

function riskRewardFigures(
  coordinates: Point[],
  values: Array<{ value?: number }>,
  styles: FigureStyles,
  bounding?: Bounding,
) {
  const [entry, target, stop] = coordinates;
  if (!entry || !target || !stop) return [];
  const left = Math.min(entry.x, target.x);
  const right = Math.max(entry.x, target.x);
  // 三个锚点的价格**都读到了**才谈盈亏比：缺值不能被当成 0 参加减法，否则画布上会印出一个
  // 像结论的 `1:1.37`（AGENTS §2 的"占位值不冒充结论"）。
  // 判据用 `Number.isFinite`——同一个文件的 `fibonacciRetracementFigures` 对同一件事就是问这一句，
  // 一份判据两处写法迟早会各说各话。
  const entryPrice = values[0]?.value;
  const targetPrice = values[1]?.value;
  const stopPrice = values[2]?.value;
  const pricesAreReadable = [entryPrice, targetPrice, stopPrice].every((price) => Number.isFinite(price));
  const reward = pricesAreReadable ? Math.abs(targetPrice! - entryPrice!) : 0;
  const risk = pricesAreReadable ? Math.abs(stopPrice! - entryPrice!) : 0;
  const sameSideStop =
    pricesAreReadable && reward > 0 && risk > 0 && (targetPrice! - entryPrice!) * (stopPrice! - entryPrice!) >= 0;
  // 收益为 0（目标与入场重合）时按无效赔率显示 `--`，与后端 `zero_reward` 口径一致。
  const ratio = pricesAreReadable && reward > 0 && risk > 0 && !sameSideStop ? (reward / risk).toFixed(2) : "--";
  const rewardStyle = {
    ...styles.rect,
    style: "stroke_fill",
    color: suggestionFillColour("target"),
    borderColor: suggestionColour("target"),
  };
  const riskStyle = {
    ...styles.rect,
    style: "stroke_fill",
    color: suggestionFillColour("invalidation"),
    borderColor: suggestionColour("invalidation"),
  };
  const label = (point: Point, text: string) => ({
    type: "text",
    attrs: {
      ...labelPosition(point, text, styles, bounding),
      text,
      baseline: "middle",
    },
    styles: styles.text,
  });
  const topY = Math.min(entry.y, target.y, stop.y);
  const bottomY = Math.max(entry.y, target.y, stop.y);
  const entryLabel = sameSideStop
    ? translate("止损与目标同侧（无效）", currentUiLanguage())
    : translate("盈亏比 1:{ratio}", currentUiLanguage(), { ratio });
  return [
    {
      type: "rect",
      attrs: {
        x: left,
        y: Math.min(entry.y, target.y),
        width: Math.max(1, right - left),
        height: Math.abs(entry.y - target.y),
      },
      styles: rewardStyle,
      ignoreEvent: true,
    },
    {
      type: "rect",
      attrs: {
        x: left,
        y: Math.min(entry.y, stop.y),
        width: Math.max(1, right - left),
        height: Math.abs(entry.y - stop.y),
      },
      styles: riskStyle,
      ignoreEvent: true,
    },
    {
      type: "line",
      attrs: {
        coordinates: [
          { x: left, y: topY },
          { x: right, y: topY },
          { x: right, y: bottomY },
          { x: left, y: bottomY },
          { x: left, y: topY },
        ],
      },
      styles: { ...styles.line, color: "transparent", size: 10, style: "solid" },
    },
    {
      type: "line",
      attrs: {
        coordinates: [
          { x: left, y: entry.y },
          { x: right, y: entry.y },
        ],
      },
      styles: styles.line,
    },
    label({ x: right, y: target.y }, translate("目标", currentUiLanguage())),
    label({ x: right, y: stop.y }, translate("止损", currentUiLanguage())),
    label({ x: right, y: entry.y }, entryLabel),
  ];
}
function alignRiskRewardTime(points: Array<{ timestamp?: number; dataIndex?: number }>) {
  if (points[1] && points[2]) {
    points[2].timestamp = points[1].timestamp;
    points[2].dataIndex = points[1].dataIndex;
  }
}
