import { rawDesignTokens } from "@/ui/tokens/raw";

type StyleRecord = Record<string, unknown>;

type ResolvedDrawingStyle = {
  color: string;
  fillColor: string;
  lineStyle: "solid" | "dashed";
};

/** 图形与文字的固定尺寸：偏好里没有这两个键，渲染端不猜"用户想要几号"。 */
const DEFAULT_LINE_SIZE = 1;
const DEFAULT_TEXT_SIZE = 14;

/** 图层没有颜色时渲染器真正用的那个色——编辑器要用同一份，别各留一个默认。 */
export const DEFAULT_DRAWING_COLOR = rawDesignTokens.color.chart.drawingDefault;

function record(value: unknown): StyleRecord {
  return typeof value === "object" && value !== null ? (value as StyleRecord) : {};
}

/** 只读虚线的线宽：默认 1.5，调用方可以给更粗的。 */
function readonlyLineWidth(style: StyleRecord): number {
  const size = style.size;
  return typeof size === "number" && Number.isFinite(size) ? Math.min(3, Math.max(1, size)) : 1.5;
}

function finite(value: unknown, fallback: number, min: number, max: number): number {
  return typeof value === "number" && Number.isFinite(value) ? Math.min(max, Math.max(min, value)) : fallback;
}

function colorOrDefault(value: unknown): string {
  return typeof value === "string" && value.trim().length > 0 ? value : DEFAULT_DRAWING_COLOR;
}

export function withOpacity(color: string, opacity: number): string {
  const hex = color.trim().match(/^#([0-9a-f]{6})$/i);
  if (!hex) return color;
  const value = hex[1]!;
  const red = Number.parseInt(value.slice(0, 2), 16);
  const green = Number.parseInt(value.slice(2, 4), 16);
  const blue = Number.parseInt(value.slice(4, 6), 16);
  return `rgba(${red}, ${green}, ${blue}, ${opacity})`;
}

/** 读用户偏好里那三个键：`color` / `lineType` / `opacity`（编辑器与工具栏写的就是这三个）。 */
export function resolveDrawingStyle(style: StyleRecord): ResolvedDrawingStyle {
  const opacity = finite(style.opacity, 1, 0.1, 1);
  const color = withOpacity(colorOrDefault(style.color), opacity);
  const lineStyle = style.lineType === "dashed" ? "dashed" : "solid";
  return {
    color,
    fillColor: withOpacity(colorOrDefault(style.color), opacity * 0.18),
    lineStyle,
  };
}

/** The sole conversion boundary between persisted preferences and KLineCharts. */
export function toKlineOverlayStyles(style: StyleRecord): StyleRecord {
  const resolved = resolveDrawingStyle(style);
  return {
    line: {
      color: resolved.color,
      size: DEFAULT_LINE_SIZE,
      style: resolved.lineStyle,
      dashedValue: [6, 4],
      smooth: false,
    },
    rect: {
      style: "stroke_fill",
      color: resolved.fillColor,
      borderColor: resolved.color,
      borderSize: DEFAULT_LINE_SIZE,
      borderStyle: resolved.lineStyle,
      borderDashedValue: [6, 4],
      borderRadius: 2,
    },
    polygon: {
      style: "stroke_fill",
      color: resolved.color,
      borderColor: resolved.color,
      borderSize: DEFAULT_LINE_SIZE,
      borderStyle: resolved.lineStyle,
      borderDashedValue: [6, 4],
    },
    circle: {
      style: "stroke_fill",
      color: resolved.fillColor,
      borderColor: resolved.color,
      borderSize: DEFAULT_LINE_SIZE,
      borderStyle: resolved.lineStyle,
      borderDashedValue: [6, 4],
    },
    // 手柄的**激活/悬停态**也在这层压住库默认：库默认的
    // `activeColor/activeBorderColor` 是它的蓝，悬停与选中时手柄会变回库蓝——
    // 合并泄漏只堵文字那一半，等于没堵完。
    point: {
      color: rawDesignTokens.color.chart.pointFill,
      borderColor: resolved.color,
      borderSize: 2,
      radius: 6,
      activeColor: rawDesignTokens.color.chart.pointFill,
      activeBorderColor: resolved.color,
      activeBorderSize: 3,
      activeRadius: 6,
    },
    // 画布标签的形态：**无底、无边、统一深灰**（`chart.label`）。白药丸那一版把每条
    // 斐波那契档位、备注与测量读数都画成了白盒子；去掉之后选中态仍由锚点手柄表达，
    // 可读性由字重与颜色保证。颜色不是线色：标签跟着线色会在红绿蜡烛上
    // 抢戏，深灰在明暗底上都读得清。
    //
    // **"无底"必须写成显式的 transparent/0，不能只是不写这些键**：klinecharts
    // 画 figure 前做三层合并（`OverlayView.drawFigures`：图表默认 ← overlay.styles ← figure.styles），
    // 而库默认的 overlay 文字就是蓝底白字（`getDefaultOverlayStyle().text`）——键一缺席，
    // 蓝底就合并回来，画布上每条标签都成了蓝药丸。
    text: {
      style: "fill",
      color: rawDesignTokens.color.chart.label,
      size: DEFAULT_TEXT_SIZE,
      family: rawDesignTokens.font.family.sans,
      weight: 600,
      backgroundColor: "transparent",
      borderColor: "transparent",
      borderSize: 0,
      borderRadius: 0,
      paddingLeft: 0,
      paddingRight: 0,
      paddingTop: 0,
      paddingBottom: 0,
    },
  };
}

/**
 * 报告建议的样式：**与自绘同形**。
 *
 * 不做"低饱和 + 虚线"的视觉区分：模型给的待检验候选与"我画的假设"的分辨由
 * **来源标签与处理状态**承担（`chart-labels.ts` 的来源徽章、右栏的保留/忽略），
 * 因为建议的保留 / 忽略在右栏按组进行、画布上的建议预览不响应点击——线型不是分辨手段，
 * 代价是建议在图上几乎看不见。
 *
 * 仍然尊重建议自带的颜色（入场紫、失效红、目标绿），虚线与灰不由样式强加。
 */
export function toSuggestionOverlayStyles(style: StyleRecord): StyleRecord {
  return toKlineOverlayStyles(style);
}

/**
 * 只读叠加（画布上的客观位标记）的样式：**保持低饱和 + 虚线**。
 *
 * 它与报告建议的样式分开：位标记说的是"这是一条客观读数"，而建议说的是"报告里的一个价位"
 * ——两者不是同一件事，所以也不该长成同一个样子。
 */
export function toReadonlyOverlayStyles(style: StyleRecord): StyleRecord {
  const styles = toKlineOverlayStyles(style);
  const line = record(styles.line);
  const rect = record(styles.rect);
  const polygon = record(styles.polygon);
  const circle = record(styles.circle);
  const text = record(styles.text);
  const opacity = finite(style.opacity, 1, 0.1, 1);
  const dashSource = style.dash;
  const dash =
    Array.isArray(dashSource) && dashSource.every((value) => typeof value === "number") ? dashSource : [6, 4];
  const width = readonlyLineWidth(style);
  const flat = rawDesignTokens.color.chart.flat;
  const label = rawDesignTokens.color.chart.label;
  // 默认（不透明）时保持原始令牌串，只有真的压透明度时才转 rgba——既有测试与"候选就是那支灰笔"
  // 的写法都不需要因为新增 opacity 选项而改。
  const color = opacity >= 1 ? flat : withOpacity(flat, opacity);
  const textColor = opacity >= 1 ? label : withOpacity(label, opacity);
  return {
    ...styles,
    // 线宽随周期阶梯（1d > 4h > 1h）：1px 密虚线在 K 线上几乎不存在，而"尚未保留"要表达的
    // 是**还没定**，不是**看不见**。点手柄、矩形/多边形/圆的边框都用同一线宽与同一色——
    // 同族工具必须同形。状态与聚焦只改透明度与虚线节奏，不新增颜色。
    line: { ...line, color, size: width, style: "dashed", dashedValue: dash },
    rect: {
      ...rect,
      color: withOpacity(rawDesignTokens.color.chart.flat, opacity * 0.12),
      borderColor: color,
      borderSize: width,
      borderStyle: "dashed",
      borderDashedValue: dash,
    },
    polygon: {
      ...polygon,
      color: withOpacity(rawDesignTokens.color.chart.flat, opacity * 0.16),
      borderColor: color,
      borderSize: width,
      borderStyle: "dashed",
      borderDashedValue: dash,
    },
    circle: {
      ...circle,
      color: withOpacity(rawDesignTokens.color.chart.flat, opacity * 0.12),
      borderColor: color,
      borderSize: width,
      borderStyle: "dashed",
      borderDashedValue: dash,
    },
    point: { ...record(styles.point), borderColor: color, borderSize: width },
    // 候选的标签保留那一层极淡底（`labelBackground`，令牌），但边随自绘标签一起去掉：
    // "还没保留"的低饱和已经由线与填充说了，标签不再需要第二重强调。
    text: {
      ...text,
      color: textColor,
      backgroundColor: rawDesignTokens.color.chart.labelBackground,
      borderSize: 0,
    },
  };
}
