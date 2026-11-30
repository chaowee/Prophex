import type { Chart } from "klinecharts";

import { clampBarSpace, type ChartYAxisMode } from "./chart-layers-hidden";
import { parseTimeframeMs } from "./chart-utils";

const CANDLE_PANE_ID = "candle_pane";
const BAR_SPACE_PERSIST_DELAY_MS = 220;

function padTwo(value: number): string {
  return String(Math.max(0, Math.floor(value))).padStart(2, "0");
}

/**
 * 计算当前最后一根实时 K 线距离收盘的剩余时间。
 *
 * 若末根时间戳已过期（历史快照或断流陈旧 K 线），如实返回空字符串隐藏倒计时，绝不显示负数或伪造读秒。
 */
export function formatCandleCountdown(openTimestampMs: number, timeframe: string, nowMs: number = Date.now()): string {
  const periodMs = parseTimeframeMs(timeframe);
  if (periodMs === null || !Number.isFinite(openTimestampMs) || !Number.isFinite(nowMs)) return "";
  const remainingMs = openTimestampMs + periodMs - nowMs;
  if (remainingMs <= 0 || remainingMs > periodMs * 1.5) return "";
  const totalSeconds = Math.ceil(remainingMs / 1000);
  const days = Math.floor(totalSeconds / 86_400);
  const hours = Math.floor((totalSeconds % 86_400) / 3_600);
  const minutes = Math.floor((totalSeconds % 3_600) / 60);
  const seconds = totalSeconds % 60;
  if (days > 0) return `${days}d ${padTwo(hours)}:${padTwo(minutes)}:${padTwo(seconds)}`;
  if (hours > 0) return `${padTwo(hours)}:${padTwo(minutes)}:${padTwo(seconds)}`;
  return `${padTwo(minutes)}:${padTwo(seconds)}`;
}

/** 切换主图 Y 轴线性 / 对数刻度（KLineCharts v10 内置模板名为 `normal` 与 `logarithm`）。 */
export function applyYAxisMode(chart: Chart, mode: ChartYAxisMode): void {
  if (typeof chart.overrideYAxis !== "function") return;
  chart.overrideYAxis({
    paneId: CANDLE_PANE_ID,
    name: mode === "log" ? "logarithm" : "normal",
  });
}

/** 复位被手动拖拽缩放过的主图 Y 轴，使其重新跟随可视区间极值自动计算刻度。 */
export function resetCandleYAxisAutoScale(chart: Chart): void {
  if (typeof chart.getYAxes === "function") {
    const axes = chart.getYAxes({ paneId: CANDLE_PANE_ID });
    for (const axis of axes) {
      const candidate = axis as unknown as { setAutoCalcTickFlag?: (flag: boolean) => void };
      candidate.setAutoCalcTickFlag?.(true);
    }
  }
  if (typeof chart.resize === "function") {
    chart.resize();
  }
}

/** 监听用户滚轮/捏合缩放后停稳的蜡烛宽度 `barSpace` 并回调持久化。 */
export function createBarSpaceSync({
  getChart,
  isDisposed,
  onBarSpaceChange,
}: {
  getChart: () => Chart | null;
  isDisposed: () => boolean;
  onBarSpaceChange: (barSpace: number) => void;
}): { handle: () => void; dispose: () => void } {
  let timer: number | null = null;
  const clear = () => {
    if (timer !== null) window.clearTimeout(timer);
    timer = null;
  };
  const flush = () => {
    timer = null;
    const chart = getChart();
    if (!chart || isDisposed() || typeof chart.getBarSpace !== "function") return;
    const current = chart.getBarSpace();
    if (typeof current?.bar === "number" && Number.isFinite(current.bar)) {
      onBarSpaceChange(clampBarSpace(current.bar));
    }
  };
  return {
    handle: () => {
      clear();
      timer = window.setTimeout(flush, BAR_SPACE_PERSIST_DELAY_MS);
    },
    dispose: clear,
  };
}
