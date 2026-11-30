import type { ChartTool } from "./chart-panel-view-types";
import {
  IconAnchoredVwap,
  IconArrow,
  IconElliottCorrection,
  IconElliottImpulse,
  IconFibExtension,
  IconFibFan,
  IconFibRetracement,
  IconGannFan,
  IconHarmonic,
  IconHorizontalLine,
  IconMarker,
  IconMeasure,
  IconParallelChannel,
  IconPatternOutline,
  IconRay,
  IconRectangle,
  IconRiskReward,
  IconText,
  IconTrendLine,
  IconVerticalLine,
  type ToolIconComponent,
} from "./chart-tool-icons";

/**
 * 一工具一枚图标（谁也不与谁共用）+ **工具轨的版面**。
 *
 * 版面与图标分两张表：`TOOL_ICONS` 是"每个工具长什么样"的唯一登记处；
 * `TOOL_RAIL` 是"轨上怎么摆"——入口要么是一件平铺工具，要么是一只**抽屉**
 * （固定用组内第一件工具的图标当面孔 + 角落指示符，点击展开浮层列出组内全部工具；
 * 抽屉没有"最近用过"记忆，保持简单）。抽屉存在的理由：同族工具多了以后
 * 轨会顶到底部，而组内成员共享一套语义（斐波那契三件、波浪两件），收进一层刚好。
 *
 * 不变式钉在 `chart-tool-rail.test.ts`：展平后的工具集合与 `TOOL_META` 完全相等、
 * 每件恰好出现一次——轨上漏一件或少一件都会红。
 */
export const TOOL_ICONS: Record<ChartTool, ToolIconComponent> = {
  horizontal_line: IconHorizontalLine,
  vertical_line: IconVerticalLine,
  trend_line: IconTrendLine,
  ray: IconRay,
  parallel_channel: IconParallelChannel,
  anchored_vwap: IconAnchoredVwap,
  gann_fan: IconGannFan,
  harmonic: IconHarmonic,
  rectangle: IconRectangle,
  pattern_outline: IconPatternOutline,
  fibonacci_retracement: IconFibRetracement,
  fibonacci_extension: IconFibExtension,
  fibonacci_fan: IconFibFan,
  text: IconText,
  arrow: IconArrow,
  marker: IconMarker,
  measure: IconMeasure,
  risk_reward: IconRiskReward,
  elliott_impulse: IconElliottImpulse,
  elliott_correction: IconElliottCorrection,
};

type ToolRailEntry =
  | { type: "tool"; id: ChartTool }
  | { type: "drawer"; id: "fibonacci" | "elliott"; label: string; tools: readonly ChartTool[] };

export const TOOL_RAIL: ReadonlyArray<{ group: string; entry: ToolRailEntry }> = [
  { group: "线条与趋势", entry: { type: "tool", id: "horizontal_line" } },
  { group: "线条与趋势", entry: { type: "tool", id: "vertical_line" } },
  { group: "线条与趋势", entry: { type: "tool", id: "trend_line" } },
  { group: "线条与趋势", entry: { type: "tool", id: "ray" } },
  { group: "线条与趋势", entry: { type: "tool", id: "parallel_channel" } },
  { group: "线条与趋势", entry: { type: "tool", id: "anchored_vwap" } },
  { group: "线条与趋势", entry: { type: "tool", id: "gann_fan" } },
  { group: "线条与趋势", entry: { type: "tool", id: "harmonic" } },
  {
    group: "线条与趋势",
    entry: { type: "drawer", id: "elliott", label: "艾略特波浪", tools: ["elliott_impulse", "elliott_correction"] },
  },
  { group: "区域与比例", entry: { type: "tool", id: "rectangle" } },
  { group: "区域与比例", entry: { type: "tool", id: "pattern_outline" } },
  {
    group: "区域与比例",
    entry: {
      type: "drawer",
      id: "fibonacci",
      label: "斐波那契",
      tools: ["fibonacci_retracement", "fibonacci_extension", "fibonacci_fan"],
    },
  },
  { group: "标注", entry: { type: "tool", id: "text" } },
  { group: "标注", entry: { type: "tool", id: "arrow" } },
  { group: "标注", entry: { type: "tool", id: "marker" } },
  { group: "测量与计划", entry: { type: "tool", id: "measure" } },
  { group: "测量与计划", entry: { type: "tool", id: "risk_reward" } },
];

/** 抽屉按钮的面孔：优先亮当前激活工具，其次显示抽屉内上次选用的工具，缺省取组内第一件。 */
export function toolRailFaceIcon(
  entry: Extract<ToolRailEntry, { type: "drawer" }>,
  activeTool: ChartTool | null,
  remembered?: Partial<Record<"fibonacci" | "elliott", ChartTool>>,
): ToolIconComponent {
  if (activeTool !== null && entry.tools.includes(activeTool)) {
    return TOOL_ICONS[activeTool];
  }
  const lastUsed = remembered?.[entry.id];
  if (lastUsed && entry.tools.includes(lastUsed)) {
    return TOOL_ICONS[lastUsed];
  }
  return TOOL_ICONS[entry.tools[0]!];
}

/** 抽屉按钮的按压态：组内有激活中的工具即按下（轨上唯一的可见激活位）。 */
export function toolRailDrawerActive(
  entry: Extract<ToolRailEntry, { type: "drawer" }>,
  activeTool: ChartTool | null,
): boolean {
  return activeTool !== null && entry.tools.includes(activeTool);
}
