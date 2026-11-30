/**
 * 画布图层与交互视口偏好（`chart_layer_view`）的读写。
 *
 * 统一承载全局「隐藏图层」、主图蜡烛宽度 `barSpace`、主图 `yAxisMode`（线性/对数）、
 * 绘图 `OHLC` 磁吸模式、连续绘制锁与工具轨折叠抽屉记忆，通过合并写入避免字段互相覆盖。
 */
import { writeUiPreference } from "@/ui/lib/ui-preferences";
import { readUiPreferenceRaw, useUiPreference } from "@/ui/lib/ui-preferences-store";

import type { ChartTool } from "./chart-panel-view-types";
import { TOOL_META } from "./chart-tool-meta";

export type ChartYAxisMode = "normal" | "log";
export type ChartMagnetMode = "normal" | "weak_magnet";
export type ChartToolDrawerId = "fibonacci" | "elliott";

export interface ChartLayerViewState {
  hidden: boolean;
  barSpace: number;
  yAxisMode: ChartYAxisMode;
  magnetMode: ChartMagnetMode;
  lockDrawing: boolean;
  drawerTools: Partial<Record<ChartToolDrawerId, ChartTool>>;
}

export const DEFAULT_BAR_SPACE = 8;
export const MIN_BAR_SPACE = 2;
export const MAX_BAR_SPACE = 50;

export function clampBarSpace(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_BAR_SPACE;
  return Math.min(MAX_BAR_SPACE, Math.max(MIN_BAR_SPACE, Math.round(value * 10) / 10));
}

function parseDrawerTools(value: unknown): Partial<Record<ChartToolDrawerId, ChartTool>> {
  if (typeof value !== "object" || value === null) return {};
  const record = value as Record<string, unknown>;
  const result: Partial<Record<ChartToolDrawerId, ChartTool>> = {};
  for (const key of ["fibonacci", "elliott"] as const) {
    const tool = record[key];
    if (typeof tool === "string" && tool in TOOL_META) {
      result[key] = tool as ChartTool;
    }
  }
  return result;
}

export function resolveChartLayerView(raw: unknown): ChartLayerViewState {
  if (typeof raw !== "object" || raw === null) {
    return {
      hidden: false,
      barSpace: DEFAULT_BAR_SPACE,
      yAxisMode: "normal",
      magnetMode: "normal",
      lockDrawing: false,
      drawerTools: {},
    };
  }
  const record = raw as Record<string, unknown>;
  const hidden = record.hidden === true ? true : false;
  const barSpace = typeof record.barSpace === "number" ? clampBarSpace(record.barSpace) : DEFAULT_BAR_SPACE;
  const yAxisMode: ChartYAxisMode = record.yAxisMode === "log" ? "log" : "normal";
  const magnetMode: ChartMagnetMode = record.magnetMode === "weak_magnet" ? "weak_magnet" : "normal";
  const lockDrawing = record.lockDrawing === true;
  const drawerTools = parseDrawerTools(record.drawerTools);
  return { hidden, barSpace, yAxisMode, magnetMode, lockDrawing, drawerTools };
}

export function readChartLayerView(): ChartLayerViewState {
  return resolveChartLayerView(readUiPreferenceRaw("chart_layer_view"));
}

export function useChartLayerView(): ChartLayerViewState {
  return useUiPreference("chart_layer_view", resolveChartLayerView);
}

export function patchChartLayerView(patch: Partial<ChartLayerViewState>, options?: { userInitiated?: boolean }): void {
  const currentRaw = readUiPreferenceRaw("chart_layer_view");
  const baseRecord =
    typeof currentRaw === "object" && currentRaw !== null ? (currentRaw as Record<string, unknown>) : {};
  const current = resolveChartLayerView(currentRaw);
  const next: ChartLayerViewState = {
    ...current,
    ...patch,
    barSpace: patch.barSpace !== undefined ? clampBarSpace(patch.barSpace) : current.barSpace,
    drawerTools: patch.drawerTools ? { ...current.drawerTools, ...patch.drawerTools } : current.drawerTools,
  };
  writeUiPreference("chart_layer_view", { ...baseRecord, ...next }, options);
}

export function readLayersHidden(): boolean {
  return readChartLayerView().hidden;
}

export function useLayersHidden(): boolean {
  return useUiPreference("chart_layer_view", (raw) => resolveChartLayerView(raw).hidden);
}

export function writeLayersHidden(hidden: boolean): void {
  patchChartLayerView({ hidden }, { userInitiated: true });
}

export function writeChartBarSpace(barSpace: number): void {
  patchChartLayerView({ barSpace }, { userInitiated: true });
}

export function rememberChartDrawerTool(drawerId: ChartToolDrawerId, tool: ChartTool): void {
  patchChartLayerView({ drawerTools: { [drawerId]: tool } }, { userInitiated: true });
}
