import { registerIndicator, type IndicatorFigure, type KLineData } from "klinecharts";

import { registerProphexExtraIndicators } from "./prophex-extra-indicators";
import {
  buildChannelFigures,
  chartPalette,
  createChannelBandDraw,
  createDualRegimeCloudDraw,
  createReferenceLinesDraw,
  createSuperTrendRibbonDraw,
  solidLineStyle,
} from "./prophex-indicator-bands";
import { registerProphexModernIndicators } from "./prophex-modern-indicators";

/**
 * Prophex 自研与口径对齐指标注册中心：
 * - `prophexSuperTrend`：SMA(TR, period) 播种 + Wilder 平滑；
 * - `prophexMacd`：统一 `1× (DIF - DEA)` 柱状图（与网关分析/核对层同源）；
 * - `prophexBoll`：统一总体标准差 `ddof = 0`（与网关分析/核对层同源）；
 * - `prophexAtr`：Wilder ATR(14)；
 * - `prophexIchimoku`：一目均衡表 (9, 26, 52)，先行带 A/B 做 26 根前向位移。
 */

function emaSeries(values: number[], period: number): Array<number | undefined> {
  const n = Math.max(1, Math.round(period));
  if (values.length < n) return values.map(() => undefined);
  const alpha = 2 / (n + 1);
  const out: Array<number | undefined> = new Array(values.length).fill(undefined);
  let sum = 0;
  for (let i = 0; i < n; i += 1) sum += values[i]!;
  let prev = sum / n;
  out[n - 1] = prev;
  for (let i = n; i < values.length; i += 1) {
    prev = prev * (1 - alpha) + alpha * values[i]!;
    out[i] = prev;
  }
  return out;
}

export function calcSuperTrend(
  dataList: KLineData[],
  calcParams: number[],
): Array<{ supertrend?: number; supertrendUp?: number; supertrendDown?: number }> {
  const period = Math.max(1, Math.round(calcParams[0] ?? 10));
  const multiplier = Math.max(0.1, calcParams[1] ?? 3);
  const trSamples: number[] = [];
  let prevClose = Number.NaN;
  let prevAtr = Number.NaN;
  let prevFinalUpper = Number.NaN;
  let prevFinalLower = Number.NaN;
  let trend = 1;

  return dataList.map((data, index) => {
    const result: { supertrend?: number; supertrendUp?: number; supertrendDown?: number } = {};
    if (index > 0) {
      const trueRange = Math.max(data.high - data.low, Math.abs(data.high - prevClose), Math.abs(data.low - prevClose));
      if (index < period) {
        trSamples.push(trueRange);
      } else if (index === period) {
        trSamples.push(trueRange);
        prevAtr = trSamples.reduce((acc, item) => acc + item, 0) / trSamples.length;
      } else {
        prevAtr = (prevAtr * (period - 1) + trueRange) / period;
      }
    }
    const priorClose = prevClose;
    prevClose = data.close;
    if (index < period || !Number.isFinite(prevAtr)) return result;

    const mid = (data.high + data.low) / 2;
    const basicUpper = mid + multiplier * prevAtr;
    const basicLower = mid - multiplier * prevAtr;
    const finalUpper =
      !Number.isFinite(prevFinalUpper) || priorClose > prevFinalUpper || basicUpper < prevFinalUpper
        ? basicUpper
        : prevFinalUpper;
    const finalLower =
      !Number.isFinite(prevFinalLower) || priorClose < prevFinalLower || basicLower > prevFinalLower
        ? basicLower
        : prevFinalLower;
    if (!Number.isFinite(prevFinalUpper)) {
      trend = data.close > finalLower ? 1 : -1;
    } else if (trend === 1 && data.close < finalLower) {
      trend = -1;
    } else if (trend === -1 && data.close > finalUpper) {
      trend = 1;
    }
    const value = trend === 1 ? finalLower : finalUpper;
    result.supertrend = value;
    if (trend === 1) result.supertrendUp = value;
    else result.supertrendDown = value;
    prevFinalUpper = finalUpper;
    prevFinalLower = finalLower;
    return result;
  });
}

export function calcMacd(
  dataList: KLineData[],
  calcParams: number[],
): Array<{ dif?: number; dea?: number; macd?: number }> {
  const fastPeriod = Math.max(1, Math.round(calcParams[0] ?? 12));
  const slowPeriod = Math.max(1, Math.round(calcParams[1] ?? 26));
  const signalPeriod = Math.max(1, Math.round(calcParams[2] ?? 9));
  const closes = dataList.map((item) => item.close);
  const fastEma = emaSeries(closes, fastPeriod);
  const slowEma = emaSeries(closes, slowPeriod);
  const difSeries = closes.map((_, i) => {
    const f = fastEma[i];
    const s = slowEma[i];
    return f !== undefined && s !== undefined ? f - s : undefined;
  });
  const firstValid = difSeries.findIndex((item) => item !== undefined);
  const deaSeries: Array<number | undefined> = new Array(closes.length).fill(undefined);
  if (firstValid >= 0) {
    const validSlice = difSeries.slice(firstValid).filter((item): item is number => item !== undefined);
    const computedDea = emaSeries(validSlice, signalPeriod);
    for (let i = 0; i < computedDea.length; i += 1) {
      deaSeries[firstValid + i] = computedDea[i];
    }
  }
  return closes.map((_, i) => {
    const dif = difSeries[i];
    const dea = deaSeries[i];
    const macd = dif !== undefined && dea !== undefined ? dif - dea : undefined;
    return {
      ...(dif !== undefined ? { dif } : {}),
      ...(dea !== undefined ? { dea } : {}),
      ...(macd !== undefined ? { macd } : {}),
    };
  });
}

export function calcBoll(
  dataList: KLineData[],
  calcParams: number[],
): Array<{ up?: number; mid?: number; dn?: number }> {
  const period = Math.max(1, Math.round(calcParams[0] ?? 20));
  const multiplier = Math.max(0.1, calcParams[1] ?? 2);
  const closes = dataList.map((item) => item.close);
  return closes.map((_, i) => {
    if (i + 1 < period) return {};
    let sum = 0;
    for (let j = i + 1 - period; j <= i; j += 1) sum += closes[j]!;
    const mid = sum / period;
    let sqSum = 0;
    for (let j = i + 1 - period; j <= i; j += 1) {
      const diff = closes[j]! - mid;
      sqSum += diff * diff;
    }
    const std = Math.sqrt(sqSum / period);
    return {
      up: mid + multiplier * std,
      mid,
      dn: mid - multiplier * std,
    };
  });
}

export function calcAtr(dataList: KLineData[], calcParams: number[]): Array<{ atr?: number }> {
  const period = Math.max(1, Math.round(calcParams[0] ?? 14));
  if (dataList.length < period) return dataList.map(() => ({}));
  const tr: number[] = dataList.map((bar, i) => {
    if (i === 0) return bar.high - bar.low;
    const prevClose = dataList[i - 1]!.close;
    return Math.max(bar.high - bar.low, Math.abs(bar.high - prevClose), Math.abs(bar.low - prevClose));
  });
  const out: Array<{ atr?: number }> = new Array(dataList.length).fill(null).map(() => ({}));
  let sum = 0;
  for (let i = 0; i < period; i += 1) sum += tr[i]!;
  let value = sum / period;
  out[period - 1] = { atr: value };
  for (let i = period; i < dataList.length; i += 1) {
    value = (value * (period - 1) + tr[i]!) / period;
    out[i] = { atr: value };
  }
  return out;
}

function midpointAt(dataList: KLineData[], endIndex: number, period: number): number | undefined {
  if (endIndex + 1 < period) return undefined;
  let high = Number.NEGATIVE_INFINITY;
  let low = Number.POSITIVE_INFINITY;
  for (let j = endIndex + 1 - period; j <= endIndex; j += 1) {
    const bar = dataList[j]!;
    if (bar.high > high) high = bar.high;
    if (bar.low < low) low = bar.low;
  }
  return (high + low) / 2;
}

export function calcIchimoku(
  dataList: KLineData[],
  calcParams: number[],
): Array<{ tenkan?: number; kijun?: number; senkouA?: number; senkouB?: number }> {
  const tenkanPeriod = Math.max(1, Math.round(calcParams[0] ?? 9));
  const kijunPeriod = Math.max(1, Math.round(calcParams[1] ?? 26));
  const senkouBPeriod = Math.max(1, Math.round(calcParams[2] ?? 52));
  const displacement = kijunPeriod;

  const tenkan = dataList.map((_, i) => midpointAt(dataList, i, tenkanPeriod));
  const kijun = dataList.map((_, i) => midpointAt(dataList, i, kijunPeriod));
  const rawSenkouA = dataList.map((_, i) =>
    tenkan[i] !== undefined && kijun[i] !== undefined ? (tenkan[i]! + kijun[i]!) / 2 : undefined,
  );
  const rawSenkouB = dataList.map((_, i) => midpointAt(dataList, i, senkouBPeriod));

  return dataList.map((_, i) => {
    const t = tenkan[i];
    const k = kijun[i];
    const sa = i >= displacement ? rawSenkouA[i - displacement] : undefined;
    const sb = i >= displacement ? rawSenkouB[i - displacement] : undefined;
    return {
      ...(t !== undefined ? { tenkan: t } : {}),
      ...(k !== undefined ? { kijun: k } : {}),
      ...(sa !== undefined ? { senkouA: sa } : {}),
      ...(sb !== undefined ? { senkouB: sb } : {}),
    };
  });
}

export function calcMultiEma(dataList: KLineData[], calcParams: number[]): Array<Record<string, number>> {
  const periods = (calcParams.length > 0 ? calcParams : [20, 50, 144, 169, 200])
    .slice(0, 8)
    .map((p) => Math.max(1, Math.round(p)));
  const closes = dataList.map((bar) => bar.close);
  const seriesList = periods.map((period) => emaSeries(closes, period));
  return closes.map((_, i) => {
    const row: Record<string, number> = {};
    for (let idx = 0; idx < seriesList.length; idx += 1) {
      const val = seriesList[idx]![i];
      if (val !== undefined) row[`ema${idx + 1}`] = val;
    }
    return row;
  });
}

function emaFigures(params: number[]): Array<IndicatorFigure<Record<string, number>>> {
  const lineColors = chartPalette.indicatorLines;
  const vegas = chartPalette.bands.vegas;
  const periods = (params.length > 0 ? params : [20, 50, 144, 169, 200]).slice(0, 8);
  return periods.map((raw, idx) => {
    const period = Math.max(1, Math.round(raw));
    const isTunnel = period === 144 || period === 169;
    const isAnchor200 = period >= 200;
    const color = isAnchor200
      ? vegas.anchor200
      : isTunnel
        ? vegas.tunnelEdge
        : (lineColors[idx % lineColors.length] ?? lineColors[0]!);
    const size = isAnchor200 ? 1.85 : isTunnel ? 1.15 : period <= 25 ? 1.35 : 1.25;
    return {
      key: `ema${idx + 1}`,
      title: `EMA${period}: `,
      type: "line",
      styles: solidLineStyle(color, size),
    };
  });
}

let prophexIndicatorsRegistered = false;

export function registerProphexIndicators(): void {
  if (prophexIndicatorsRegistered) return;
  prophexIndicatorsRegistered = true;
  const bands = chartPalette.bands;

  registerIndicator({
    name: "prophexEma",
    shortName: "EMA",
    series: "price",
    calcParams: [20, 50, 144, 169, 200],
    precision: 4,
    shouldOhlc: true,
    figures: emaFigures([20, 50, 144, 169, 200]),
    regenerateFigures: (params) => emaFigures(params),
    draw: (drawParams) => {
      const periods = drawParams.indicator.calcParams.map((p) => Math.round(p));
      const idx144 = periods.indexOf(144);
      const idx169 = periods.indexOf(169);
      if (idx144 >= 0 && idx169 >= 0) {
        return createChannelBandDraw<Record<string, number>>(
          `ema${idx144 + 1}`,
          `ema${idx169 + 1}`,
          bands.vegas.tunnelFill,
        )(drawParams);
      }
      return false;
    },
    calc: (dataList, indicator) => calcMultiEma(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexSuperTrend",
    shortName: "SuperTrend",
    series: "price",
    calcParams: [10, 3],
    precision: 4,
    shouldOhlc: true,
    figures: [
      {
        key: "supertrendUp",
        title: "ST+: ",
        type: "line",
        styles: ({ defaultStyles }) => {
          const color = defaultStyles?.bars[0]?.upColor;
          return color ? { color, size: 1.75 } : { size: 1.75 };
        },
      },
      {
        key: "supertrendDown",
        title: "ST-: ",
        type: "line",
        styles: ({ defaultStyles }) => {
          const color = defaultStyles?.bars[0]?.downColor;
          return color ? { color, size: 1.75 } : { size: 1.75 };
        },
      },
    ],
    draw: createSuperTrendRibbonDraw(),
    calc: (dataList, indicator) => calcSuperTrend(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexBoll",
    shortName: "BOLL",
    series: "price",
    calcParams: [20, 2],
    precision: 4,
    shouldOhlc: true,
    figures: buildChannelFigures({ up: "UP: ", mid: "MID: ", dn: "DN: " }, bands.boll),
    draw: createChannelBandDraw("up", "dn", bands.boll.fill),
    calc: (dataList, indicator) => calcBoll(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexIchimoku",
    shortName: "Ichimoku",
    series: "price",
    calcParams: [9, 26, 52],
    precision: 4,
    shouldOhlc: true,
    figures: [
      { key: "tenkan", title: "Tenkan: ", type: "line", styles: solidLineStyle(bands.cloud.tenkan, 1.35) },
      { key: "kijun", title: "Kijun: ", type: "line", styles: solidLineStyle(bands.cloud.kijun, 1.5) },
      { key: "senkouA", title: "SenkouA: ", type: "line", styles: solidLineStyle(bands.cloud.senkouA, 1.0) },
      { key: "senkouB", title: "SenkouB: ", type: "line", styles: solidLineStyle(bands.cloud.senkouB, 1.0) },
    ],
    draw: createDualRegimeCloudDraw("senkouA", "senkouB", bands.cloud.bullFill, bands.cloud.bearFill),
    calc: (dataList, indicator) => calcIchimoku(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexMacd",
    shortName: "MACD",
    calcParams: [12, 26, 9],
    precision: 4,
    figures: [
      { key: "dif", title: "DIF: ", type: "line", styles: solidLineStyle(chartPalette.indicatorLines[1]!, 1.35) },
      { key: "dea", title: "DEA: ", type: "line", styles: solidLineStyle(chartPalette.indicatorLines[0]!, 1.25) },
      {
        key: "macd",
        title: "MACD: ",
        type: "bar",
        baseValue: 0,
        styles: ({ data, defaultStyles }) => {
          const value = (data.current as { macd?: number } | null | undefined)?.macd ?? 0;
          const prevValue = (data.prev as { macd?: number } | null | undefined)?.macd;
          const barColors = defaultStyles?.bars[0];
          const color = value > 0 ? barColors?.upColor : value < 0 ? barColors?.downColor : barColors?.noChangeColor;
          const contracting =
            prevValue !== undefined &&
            Math.sign(value) === Math.sign(prevValue) &&
            Math.abs(value) < Math.abs(prevValue);
          if (!color) return {};
          return contracting
            ? { style: "stroke", borderColor: color, color }
            : { style: "fill", borderColor: color, color };
        },
      },
    ],
    draw: createReferenceLinesDraw([0], true),
    calc: (dataList, indicator) => calcMacd(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexAtr",
    shortName: "ATR",
    series: "price",
    calcParams: [14],
    precision: 4,
    figures: [{ key: "atr", title: "ATR: ", type: "line", styles: solidLineStyle(bands.series.atr, 1.4) }],
    calc: (dataList, indicator) => calcAtr(dataList, indicator.calcParams),
  });

  registerProphexExtraIndicators();
  registerProphexModernIndicators();
}
