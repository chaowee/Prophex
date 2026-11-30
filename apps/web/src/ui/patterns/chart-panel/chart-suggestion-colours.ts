import { rawDesignTokens } from "@/ui/tokens";

import type { ReportOverlayProjectionKind } from "./chart-types";

/**
 * 方案投影线的颜色只从令牌来：前端按类别从 `design-tokens.json` 读取，
 * 只读预览与方案框预览走同一张映射。
 */
const SUGGESTION_COLOURS = rawDesignTokens.color.chart.suggestion;

/** 一条投影线的颜色：类别 → 令牌。 */
export function suggestionColour(kind: ReportOverlayProjectionKind): string {
  return SUGGESTION_COLOURS[kind];
}

/** 方案框两格的填充色（收益 / 风险）——同一个令牌组，图形的两个写死色也收在这里。 */
export function suggestionFillColour(part: "target" | "invalidation"): string {
  return part === "target" ? SUGGESTION_COLOURS.targetFill : SUGGESTION_COLOURS.invalidationFill;
}

/** 给一份样式补上"它属于哪一类投影"的颜色（已有 color 的不覆盖：那是用户自己的选择）。 */
export function withSuggestionColour(
  style: Record<string, unknown>,
  kind: ReportOverlayProjectionKind,
): Record<string, unknown> {
  return { ...style, color: suggestionColour(kind) };
}
