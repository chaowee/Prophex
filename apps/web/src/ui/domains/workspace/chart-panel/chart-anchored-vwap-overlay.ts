import { registerOverlay, type Chart, type KLineData } from "klinecharts";

import { interactiveLineFigures } from "./chart-line-overlays";
import { figureStyles, noteFigure, type Bounding, type Point } from "./chart-overlay-figure";
import { TOOL_META } from "./chart-tool-meta";
import { parseTimeframeMs } from "./chart-utils";

interface AnchoredVwapPoint {
  timestamp: number;
  vwap: number;
  upper: number;
  lower: number;
}

function periodMsFromChart(chart?: Pick<Chart, "getPeriod">): number | null {
  if (!chart || typeof chart.getPeriod !== "function") return null;
  const period = chart.getPeriod();
  if (!period) return null;
  const unitMap: Record<string, string> = { minute: "m", hour: "h", day: "d", week: "w" };
  const suffix = unitMap[period.type];
  return suffix ? parseTimeframeMs(`${period.span}${suffix}`) : null;
}

/**
 * 定位锚点时间戳对应的起始 K 线下标（与后端 `Bars.index_for` 同口径）：
 * - 早于已加载窗口首根时返回 -1（缺中间成交量，不从首根伪造曲线）；
 * - 晚于末根收盘边界时返回 -1（未来锚点无已成形 K 线）。
 */
export function locateAnchoredVwapStartIndex(
  bars: ReadonlyArray<KLineData>,
  anchorTimestamp: number,
  periodMs: number | null = null,
): number {
  if (!bars.length || !Number.isFinite(anchorTimestamp)) return -1;
  const firstTs = bars[0]!.timestamp;
  const lastTs = bars[bars.length - 1]!.timestamp;
  if (anchorTimestamp < firstTs) return -1;
  if (periodMs !== null && periodMs > 0 && anchorTimestamp >= lastTs + periodMs) return -1;
  if (periodMs === null && bars.length >= 2) {
    const inferred = bars[bars.length - 1]!.timestamp - bars[bars.length - 2]!.timestamp;
    if (inferred > 0 && anchorTimestamp >= lastTs + inferred) return -1;
  }
  let lo = 0;
  let hi = bars.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (bars[mid]!.timestamp <= anchorTimestamp) lo = mid + 1;
    else hi = mid;
  }
  return lo - 1;
}

/**
 * 从锚点所在 K 线起向右逐根累计典型价成交量加权均价 `∑(TP × V) / ∑V` 及 1σ 包络。
 * 零成交量前缀不造假值，待累计成交量大于 0 后开始产出。
 */
export function computeAnchoredVwapSeries(
  bars: ReadonlyArray<KLineData>,
  anchorTimestamp: number,
  periodMs: number | null = null,
): AnchoredVwapPoint[] {
  const startIndex = locateAnchoredVwapStartIndex(bars, anchorTimestamp, periodMs);
  if (startIndex < 0) return [];
  const series: AnchoredVwapPoint[] = [];
  let cumPv = 0;
  let cumPv2 = 0;
  let cumV = 0;
  for (let i = startIndex; i < bars.length; i += 1) {
    const bar = bars[i]!;
    const tp = (bar.high + bar.low + bar.close) / 3;
    const vol = typeof bar.volume === "number" && Number.isFinite(bar.volume) && bar.volume > 0 ? bar.volume : 0;
    cumPv += tp * vol;
    cumPv2 += tp * tp * vol;
    cumV += vol;
    if (cumV <= 0) continue;
    const vwap = cumPv / cumV;
    const variance = Math.max(0, cumPv2 / cumV - vwap * vwap);
    const std = Math.sqrt(variance);
    series.push({
      timestamp: bar.timestamp,
      vwap,
      upper: vwap + std,
      lower: vwap - std,
    });
  }
  return series;
}

interface VwapCacheEntry {
  length: number;
  firstTs: number;
  lastTs: number;
  lastHigh: number;
  lastLow: number;
  lastClose: number;
  lastVolume: number;
  series: AnchoredVwapPoint[];
}

const anchoredVwapCache = new WeakMap<ReadonlyArray<KLineData>, Map<string, VwapCacheEntry>>();

function computeAnchoredVwapCached(
  bars: ReadonlyArray<KLineData>,
  anchorTimestamp: number,
  periodMs: number | null,
): AnchoredVwapPoint[] {
  const len = bars.length;
  if (len === 0) return [];
  const first = bars[0]!;
  const last = bars[len - 1]!;
  const lastVol = typeof last.volume === "number" && Number.isFinite(last.volume) ? last.volume : 0;
  const key = `${anchorTimestamp}|${periodMs ?? ""}`;
  let byKey = anchoredVwapCache.get(bars);
  if (byKey) {
    const hit = byKey.get(key);
    if (
      hit &&
      hit.length === len &&
      hit.firstTs === first.timestamp &&
      hit.lastTs === last.timestamp &&
      hit.lastHigh === last.high &&
      hit.lastLow === last.low &&
      hit.lastClose === last.close &&
      hit.lastVolume === lastVol
    ) {
      return hit.series;
    }
  } else {
    byKey = new Map();
    anchoredVwapCache.set(bars, byKey);
  }
  const series = computeAnchoredVwapSeries(bars, anchorTimestamp, periodMs);
  if (byKey.size >= 32) byKey.clear();
  byKey.set(key, {
    length: len,
    firstTs: first.timestamp,
    lastTs: last.timestamp,
    lastHigh: last.high,
    lastLow: last.low,
    lastClose: last.close,
    lastVolume: lastVol,
    series,
  });
  return series;
}

function sliceSeriesByTimestamp(series: AnchoredVwapPoint[], fromTs: number, toTs: number): AnchoredVwapPoint[] {
  let lo = 0;
  let hi = series.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (series[mid]!.timestamp < fromTs) lo = mid + 1;
    else hi = mid;
  }
  const start = lo;
  hi = series.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (series[mid]!.timestamp <= toTs) lo = mid + 1;
    else hi = mid;
  }
  return start < lo ? series.slice(start, lo) : [];
}

interface AnchoredVwapCurves {
  vwap: Point[];
  upper: Point[];
  lower: Point[];
}

function toFinitePoints(
  chart: Pick<Chart, "convertToPixel">,
  coords: Array<{ timestamp: number; value: number }>,
): Point[] {
  const converted = chart.convertToPixel(coords);
  const rawList = Array.isArray(converted) ? converted : [converted];
  return rawList.flatMap((pt) =>
    pt && typeof pt.x === "number" && typeof pt.y === "number" && Number.isFinite(pt.x) && Number.isFinite(pt.y)
      ? [{ x: pt.x, y: pt.y }]
      : [],
  );
}

export function projectAnchoredVwapCurves(
  chart: Pick<Chart, "getDataList" | "convertToPixel"> & Partial<Pick<Chart, "getPeriod" | "getVisibleRange">>,
  anchorTimestamp: number | undefined,
): AnchoredVwapCurves {
  if (typeof anchorTimestamp !== "number" || !Number.isFinite(anchorTimestamp)) {
    return { vwap: [], upper: [], lower: [] };
  }
  const bars = typeof chart.getDataList === "function" ? chart.getDataList() : [];
  if (!bars.length) return { vwap: [], upper: [], lower: [] };
  const periodMs =
    typeof chart.getPeriod === "function" ? periodMsFromChart({ getPeriod: () => chart.getPeriod!() }) : null;
  const series = computeAnchoredVwapCached(bars, anchorTimestamp, periodMs);
  if (!series.length) return { vwap: [], upper: [], lower: [] };

  let slice = series;
  if (typeof chart.getVisibleRange === "function") {
    const visible = chart.getVisibleRange();
    if (visible && Number.isFinite(visible.from) && Number.isFinite(visible.to)) {
      if (visible.from >= bars.length || visible.to < 0) return { vwap: [], upper: [], lower: [] };
      const fromIdx = Math.min(bars.length - 1, Math.max(0, Math.floor(visible.from) - 1));
      const toIdx = Math.min(bars.length - 1, Math.max(0, Math.ceil(visible.to) + 1));
      if (fromIdx > toIdx) return { vwap: [], upper: [], lower: [] };
      const fromTs = bars[fromIdx]?.timestamp ?? Number.NEGATIVE_INFINITY;
      const toTs = bars[toIdx]?.timestamp ?? Number.POSITIVE_INFINITY;
      slice = sliceSeriesByTimestamp(series, fromTs, toTs);
    }
  }
  if (!slice.length) return { vwap: [], upper: [], lower: [] };

  const hasBands = slice.some((item) => item.upper > item.vwap || item.lower < item.vwap);
  return {
    vwap: toFinitePoints(
      chart,
      slice.map((item) => ({ timestamp: item.timestamp, value: item.vwap })),
    ),
    upper: hasBands
      ? toFinitePoints(
          chart,
          slice.map((item) => ({ timestamp: item.timestamp, value: item.upper })),
        )
      : [],
    lower: hasBands
      ? toFinitePoints(
          chart,
          slice.map((item) => ({ timestamp: item.timestamp, value: item.lower })),
        )
      : [],
  };
}

export function projectAnchoredVwapPixels(
  chart: Pick<Chart, "getDataList" | "convertToPixel"> & Partial<Pick<Chart, "getPeriod" | "getVisibleRange">>,
  anchorTimestamp: number | undefined,
): Point[] {
  return projectAnchoredVwapCurves(chart, anchorTimestamp).vwap;
}

export function registerAnchoredVwapOverlay(): void {
  registerOverlay({
    name: TOOL_META.anchored_vwap.overlayName,
    totalStep: TOOL_META.anchored_vwap.requiredAnchors + 1,
    needDefaultPointFigure: true,
    needDefaultXAxisFigure: true,
    needDefaultYAxisFigure: true,
    createPointFigures: ({ chart, bounding, coordinates, overlay }) => {
      const anchorPoint = coordinates[0];
      if (!anchorPoint) return [];
      const styles = figureStyles(overlay);
      const anchorTs = overlay.points[0]?.timestamp;
      const curves = projectAnchoredVwapCurves(chart, anchorTs);
      const curve = curves.vwap;
      const baseSize = typeof styles.line.size === "number" ? styles.line.size : 1;
      const bandStyle = {
        ...styles.line,
        style: "dashed" as const,
        dashedValue: [4, 4],
        size: Math.max(1, Number((baseSize * 0.75).toFixed(2))),
      };
      const bandFigures = [
        ...(curves.upper.length >= 2
          ? [{ type: "line" as const, attrs: { coordinates: curves.upper }, styles: bandStyle, ignoreEvent: true }]
          : []),
        ...(curves.lower.length >= 2
          ? [{ type: "line" as const, attrs: { coordinates: curves.lower }, styles: bandStyle, ignoreEvent: true }]
          : []),
      ];
      if (curve.length >= 2) {
        return [
          ...bandFigures,
          ...interactiveLineFigures(curve, styles),
          ...noteFigure([curve[curve.length - 1]!], overlay, bounding as Bounding),
        ];
      }
      if (curve.length === 1) {
        const single = curve[0]!;
        const stub: Point[] = [
          { x: single.x - 4, y: single.y },
          { x: single.x + 4, y: single.y },
        ];
        return [...interactiveLineFigures(stub, styles), ...noteFigure([single], overlay, bounding as Bounding)];
      }
      return noteFigure([anchorPoint], overlay, bounding as Bounding);
    },
  });
}
