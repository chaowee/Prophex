import type { ReportChartSuggestion } from "./chart-types";

/**
 * 一条建议在界面上的**身份键**：`report_id:suggestion_key`。
 *
 * 复合键而不是裸 `suggestion_key`：不同报告可以有同名的键。于是所有"要认出是哪一条"的地方
 * （在途动作 `suggestionActionPendingKey`、预览开关、卡片 key、右栏定位 `focusSuggestionKey`、
 * 方案框那三条的预览键）读的都是这一个形状。
 *
 * 形状只在这里声明一次：两侧各写一份（画布那一侧与页面那一侧）、或在别处内联拼同一个串，
 * 错开一格时**没有任何门禁会红**——只会让某一条建议的错误提示悄悄挂到别的卡上。
 */
export function suggestionKeyOf(suggestion: Pick<ReportChartSuggestion, "report_id" | "suggestion_key">): string {
  return `${suggestion.report_id}:${suggestion.suggestion_key}`;
}

/**
 * 一条建议所属的**组**键：`report_id` + 方向（中间用 NUL 分隔，任何一边都不会含它）。
 *
 * 与 `suggestionKeyOf` 分开：行键回答"哪一条"，组键回答"哪一套计划"。方案框
 * 不是建议行、没有自己的行键，预览开关按组撤下时靠它对齐。
 */
export function suggestionSideKeyOf(suggestion: Pick<ReportChartSuggestion, "report_id" | "side">): string {
  return `${suggestion.report_id}\u0000${suggestion.side}`;
}
