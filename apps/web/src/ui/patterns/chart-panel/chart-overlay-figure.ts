/**
 * 自研 overlay 共用的图形辅助：样式解析与备注标签。
 *
 * 从 `chart-overlay-definitions.ts` 抽出来是为了让 `chart-harmonic-overlay.ts` 用**同一份**
 * 配方（同族工具必须同形）：备注标签抄两遍，两边迟早画出两种标签。
 */

export type Point = { x: number; y: number };
export type Bounding = { width: number; height: number };
export type FigureStyles = {
  line: Record<string, unknown>;
  rect: Record<string, unknown>;
  polygon: Record<string, unknown>;
  circle: Record<string, unknown>;
  text: Record<string, unknown>;
};

function record(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : {};
}

export function figureStyles(overlay: { styles: unknown }): FigureStyles {
  const styles = record(overlay.styles);
  return {
    line: record(styles.line),
    rect: record(styles.rect),
    polygon: record(styles.polygon),
    circle: record(styles.circle),
    text: record(styles.text),
  };
}

export function readNote(value: unknown) {
  return typeof value === "object" && value !== null && "note" in value && typeof value.note === "string"
    ? value.note
    : "";
}

/**
 * 备注标签（供自定义图形复用）。
 *
 * 为什么只覆盖自定义 overlay：水平线/趋势线等用的是 KLineCharts 内置 overlay
 * （`horizontalStraightLine` / `segment` / `rayLine` …），它们由库自己绘制，无法追加 figure；
 * 要给它们画备注就得把它们全部改为自研 overlay，代价与风险都大得多。因此那些类型的备注
 * 通过"选中后在对象工具条上显示"来保证可读（见 ChartAssetToolbar），而不是画在图上。
 * 没有备注时不产出任何图形——既有对象的视觉完全不变。
 */
export function noteFigure(
  coordinates: Point[],
  overlay: { extendData?: unknown; styles: unknown },
  bounding?: Bounding,
) {
  const note = readNote(overlay.extendData);
  const point = coordinates[0];
  if (!note || !point) return [];
  const styles = figureStyles(overlay);
  return [
    {
      type: "text",
      attrs: { ...labelPosition(point, note, styles, bounding), text: note },
      styles: styles.text,
    },
  ];
}

/**
 * 文本在画布上的估宽（像素）：CJK（含全角）约占 1em，拉丁约 0.6em。标签的贴边翻转、
 * 射线族线端标签的右缘对齐共用这一把尺——两处各写一遍迟早量出两个宽。
 * `min` 是短文本的下限（空标签也要有可点的面），调用方各自决定要不要用。
 */
export function estimateTextWidth(text: string, size: number, min = 0): number {
  const wideChars = (text.match(/[\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef]/g) ?? []).length;
  return Math.max(min, (text.length - wideChars) * size * 0.6 + wideChars * size);
}

export function labelPosition(point: Point, text: string, styles: FigureStyles, bounding?: Bounding) {
  const size = typeof styles.text.size === "number" ? styles.text.size : 14;
  const width = estimateTextWidth(text, size, 56) + 12;
  if (!bounding) return { x: point.x + 8, y: point.y - 8 };
  return {
    x: point.x + width + 8 <= bounding.width ? point.x + 8 : Math.max(4, point.x - width - 8),
    y: Math.max(size, Math.min(bounding.height - 4, point.y - 8)),
  };
}
