import { tWarn } from "@/ui/lib/i18n/ui-language";
import { TOOL_META } from "./chart-tool-meta";
import type { ChartAssetKind } from "@/generated/gateway-contracts";
import type { ReportChartSuggestion } from "./chart-types";

export const CHART_TOOL_LABELS: Record<ChartAssetKind, string> = Object.fromEntries(
  Object.entries(TOOL_META).map(([kind, meta]) => [kind, meta.label]),
) as Record<ChartAssetKind, string>;

const SUGGESTION_LABELS: Record<ReportChartSuggestion["kind"], string> = {
  observation_zone: "观察区",
  entry: "入场",
  invalidation: "失效",
  target: "目标",
  condition: "观察条件",
};

export function chartToolLabel(tool: ChartAssetKind): string {
  return tWarn(CHART_TOOL_LABELS[tool]);
}

export function chartSuggestionLabel(kind: ReportChartSuggestion["kind"]): string {
  return tWarn(SUGGESTION_LABELS[kind]);
}

/** 锁定图层被删除挡住时说的那一句：右键菜单的 `title` 与实际删除提示共用。 */
export const LOCKED_DELETE_NOTICE = "图层已锁定，请先解锁后删除。";
