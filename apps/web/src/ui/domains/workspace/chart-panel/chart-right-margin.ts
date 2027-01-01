import type { Chart } from "klinecharts";

import { writeUiPreference } from "@/ui/lib/ui-preferences";
import { readUiPreferenceRaw, useUiPreference } from "@/ui/lib/ui-preferences-store";

import { viewportIsAtLatest } from "./chart-follow-gate";

/**
 * 右侧留白是图表视口的一部分，不是一条设置项。
 *
 * - `MAX_RIGHT_MARGIN_PERCENT` 是始终可拖到的硬上限；
 * - 持久化的百分比只决定打开/回到最新时停在哪，不构成新的墙；
 * - 用户向右拖出的最后一个稳定位置，就是下次打开的位置。
 *
 * 这样既保留了“刷新后仍有呼吸空间”的原意，也允许把趋势线画到未来。
 */
export const DEFAULT_RIGHT_MARGIN_PERCENT = 5;
export const MAX_RIGHT_MARGIN_PERCENT = 80;

const CANDLE_PANE_ID = "candle_pane";
const PERSIST_DELAY_MS = 180;

function clampPercent(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_RIGHT_MARGIN_PERCENT;
  return Math.min(MAX_RIGHT_MARGIN_PERCENT, Math.max(0, Math.round(value)));
}

function parseRightMarginPercent(value: unknown): number | null {
  if (typeof value !== "object" || value === null) return null;
  const percent = (value as Record<string, unknown>).percent;
  return typeof percent === "number" ? clampPercent(percent) : null;
}

function resolveRightMarginPercent(raw: unknown): number {
  return raw !== undefined
    ? (parseRightMarginPercent(raw) ?? DEFAULT_RIGHT_MARGIN_PERCENT)
    : DEFAULT_RIGHT_MARGIN_PERCENT;
}

/** 读视口位置：从网关界面偏好快照读取，缺失时回落默认值。 */
export function readRightMarginPercent(): number {
  return resolveRightMarginPercent(readUiPreferenceRaw("chart_right_margin"));
}

export function useRightMarginPercent(): number {
  return useUiPreference("chart_right_margin", resolveRightMarginPercent);
}

export function writeRightMarginPercent(percent: number): void {
  void writeUiPreference("chart_right_margin", { percent: clampPercent(percent) }, { userInitiated: true });
}

/** 绘图区宽度（不含两侧 y 轴）；KLineCharts 的内部 pane id 是固定的。 */
function plotWidth(chart: Chart): number {
  return chart.getSize(CANDLE_PANE_ID, "main")?.width ?? 0;
}

export function rightMarginPixels(percent: number, width: number): number {
  return Math.round((width * clampPercent(percent)) / 100);
}

function maxRightOffsetPixels(width: number): number {
  return Math.round((width * MAX_RIGHT_MARGIN_PERCENT) / 100);
}

/** 当前留白占绘图区宽度的百分比；宽度或数据还没准备好时返回 null。 */
export function currentRightMarginPercent(chart: Chart): number | null {
  const width = plotWidth(chart);
  if (width <= 0) return null;
  return clampPercent((chart.getOffsetRightDistance() / width) * 100);
}

/**
 * 把指定百分比应用到图表：先放宽上限，再设置当前偏移。
 *
 * 顺序不能反：KLineCharts 在距离模式下会用上限钳制 `setOffsetRightDistance`，
 * 先设偏移会把大留白直接压回旧上限。
 */
export function applyRightMargin(chart: Chart, percent: number): boolean {
  const width = plotWidth(chart);
  if (width <= 0) return false;
  const max = maxRightOffsetPixels(width);
  chart.setMaxOffsetRightDistance(max);
  chart.setOffsetRightDistance(Math.min(rightMarginPixels(percent, width), max));
  return true;
}

/** 恢复一个具体像素偏移；整表重建后用它保住用户当前所在的留白。 */
export function applyRightOffset(chart: Chart, offsetPx: number): boolean {
  const width = plotWidth(chart);
  if (width <= 0) return false;
  const max = maxRightOffsetPixels(width);
  chart.setMaxOffsetRightDistance(max);
  chart.setOffsetRightDistance(Math.min(Math.max(0, Math.round(offsetPx)), max));
  return true;
}

/** 宽度变化后只刷新上限；浏览历史时不能把人从原来的位置搬走。 */
function applyRightMarginLimit(chart: Chart): boolean {
  const width = plotWidth(chart);
  if (width <= 0) return false;
  chart.setMaxOffsetRightDistance(maxRightOffsetPixels(width));
  return true;
}

/**
 * 容器宽度变化后的留白对账：在最新区域就按持久化百分比重落位，
 * 浏览历史时只更新上限，等回程时再按持久化值落位。
 */
export function syncRightMarginToWidth(chart: Chart, percent: number): boolean {
  const barCount = chart.getDataList().length;
  if (barCount > 0 && !viewportIsAtLatest(chart.getVisibleRange(), barCount)) {
    return applyRightMarginLimit(chart);
  }
  return applyRightMargin(chart, percent);
}

/** resize 之后引擎的主绘图区宽度要等一次 layout microtask 才更新。 */
export function scheduleRightMarginToWidth(chart: Chart, percent: number, isDisposed: () => boolean): void {
  queueMicrotask(() => {
    if (!isDisposed()) syncRightMarginToWidth(chart, percent);
  });
}

/** 拖动/缩放停稳后的留白回报：只认“最后一根 K 线可见”的位置。 */
export function createRightMarginSync({
  getChart,
  isDisposed,
  onRightMarginChange,
}: {
  getChart: () => Chart | null;
  isDisposed: () => boolean;
  onRightMarginChange: (percent: number) => void;
}): { handle: () => void; dispose: () => void } {
  let timer: number | null = null;
  const clear = () => {
    if (timer !== null) window.clearTimeout(timer);
    timer = null;
  };
  const flush = () => {
    timer = null;
    const chart = getChart();
    if (!chart || isDisposed()) return;
    const barCount = chart.getDataList().length;
    if (barCount === 0 || !viewportIsAtLatest(chart.getVisibleRange(), barCount)) return;
    const percent = currentRightMarginPercent(chart);
    if (percent === null) return;
    // 把当前留白固化成引擎的初始值：下次 resetData/回到最新都落在这里。
    applyRightOffset(chart, chart.getOffsetRightDistance());
    onRightMarginChange(percent);
  };
  return {
    handle: () => {
      clear();
      timer = window.setTimeout(flush, PERSIST_DELAY_MS);
    },
    dispose: clear,
  };
}
