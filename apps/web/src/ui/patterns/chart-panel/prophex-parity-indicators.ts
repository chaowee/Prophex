import { registerIndicator, type KLineData } from "klinecharts";

import {
  chartPalette,
  createOscillatorZoneDraw,
  createReferenceLinesDraw,
  dashedLineStyle,
  solidLineStyle,
} from "./prophex-indicator-bands";

/**
 * 经典振荡与趋向指标的前后端逐根同源接管：
 * - `prophexRsi`：支持 1..3 周期 + SMA 播种 Wilder 递推；
 * - `prophexKdj`：归一化指数加权平滑 `ewm(alpha=1/m, adjust=True)`；
 * - `prophexDmi`：pandas-ta 同源 `ADX / +DI / -DI / ADXR`（首根 TR 置空播种）。
 */

export function ewmFromFirstValid(values: Array<number | undefined>, alpha: number): Array<number | undefined> {
  const out = [...values];
  const start = values.findIndex((item) => item !== undefined);
  if (start < 0) return out;
  let value = values[start]!;
  out[start] = value;
  for (let i = start + 1; i < values.length; i += 1) {
    const raw = values[i];
    if (raw === undefined) continue;
    value = value * (1 - alpha) + alpha * raw;
    out[i] = value;
  }
  return out;
}

export function wilderSeeded(values: Array<number | undefined>, period: number): Array<number | undefined> {
  const out: Array<number | undefined> = new Array(values.length).fill(undefined);
  if (values.length < period) return out;
  const window = values.slice(0, period).filter((item): item is number => item !== undefined);
  if (window.length === 0) return out;
  let value = window.reduce((acc, item) => acc + item, 0) / window.length;
  out[period - 1] = value;
  const alpha = 1 / period;
  for (let i = period; i < values.length; i += 1) {
    const raw = values[i];
    if (raw === undefined) continue;
    value = value * (1 - alpha) + alpha * raw;
    out[i] = value;
  }
  return out;
}

function ewmAdjusted(values: Array<number | undefined>, alpha: number, minPeriods: number): Array<number | undefined> {
  const out: Array<number | undefined> = new Array(values.length).fill(undefined);
  let num = 0;
  let den = 0;
  let count = 0;
  for (let i = 0; i < values.length; i += 1) {
    const raw = values[i];
    if (raw === undefined) continue;
    num = num * (1 - alpha) + raw;
    den = den * (1 - alpha) + 1;
    count += 1;
    if (count >= minPeriods) out[i] = num / den;
  }
  return out;
}

export function calcRsiSeries(closes: number[], period: number): Array<number | undefined> {
  const n = Math.max(1, Math.round(period));
  const out: Array<number | undefined> = new Array(closes.length).fill(undefined);
  if (closes.length <= n) return out;
  const gains = [0];
  const losses = [0];
  for (let i = 1; i < closes.length; i += 1) {
    const change = closes[i]! - closes[i - 1]!;
    gains.push(Math.max(change, 0));
    losses.push(Math.max(-change, 0));
  }
  let avgGain = 0;
  let avgLoss = 0;
  for (let i = 1; i <= n; i += 1) {
    avgGain += gains[i]!;
    avgLoss += losses[i]!;
  }
  avgGain /= n;
  avgLoss /= n;
  const seedRs = avgLoss === 0 ? Number.POSITIVE_INFINITY : avgGain / avgLoss;
  out[n] = 100 - 100 / (1 + seedRs);
  for (let i = n + 1; i < closes.length; i += 1) {
    avgGain = (avgGain * (n - 1) + gains[i]!) / n;
    avgLoss = (avgLoss * (n - 1) + losses[i]!) / n;
    const rs = avgLoss === 0 ? Number.POSITIVE_INFINITY : avgGain / avgLoss;
    out[i] = 100 - 100 / (1 + rs);
  }
  return out;
}

export function calcRsi(dataList: KLineData[], calcParams: number[]): Array<Record<string, number>> {
  const periods = (calcParams.length > 0 ? calcParams : [14]).slice(0, 3).map((p) => Math.max(1, Math.round(p)));
  const closes = dataList.map((bar) => bar.close);
  const lines = periods.map((period) => calcRsiSeries(closes, period));
  return closes.map((_, i) => {
    const row: Record<string, number> = {};
    for (let idx = 0; idx < lines.length; idx += 1) {
      const val = lines[idx]![i];
      if (val !== undefined) row[`rsi${idx + 1}`] = val;
    }
    return row;
  });
}

export function calcKdj(dataList: KLineData[], calcParams: number[]): Array<{ k?: number; d?: number; j?: number }> {
  const period = Math.max(1, Math.round(calcParams[0] ?? 9));
  const m1 = Math.max(1, Math.round(calcParams[1] ?? 3));
  const m2 = Math.max(1, Math.round(calcParams[2] ?? m1));
  const rsv: Array<number | undefined> = dataList.map((bar, i) => {
    if (i + 1 < period) return undefined;
    let lowN = Number.POSITIVE_INFINITY;
    let highN = Number.NEGATIVE_INFINITY;
    for (let j = i + 1 - period; j <= i; j += 1) {
      const item = dataList[j]!;
      if (item.low < lowN) lowN = item.low;
      if (item.high > highN) highN = item.high;
    }
    return highN === lowN ? 0 : ((bar.close - lowN) / (highN - lowN)) * 100;
  });
  const kSeries = ewmAdjusted(rsv, 1 / m1, m1);
  const dSeries = ewmAdjusted(kSeries, 1 / m2, m2);
  return dataList.map((_, i) => {
    const k = kSeries[i];
    const d = dSeries[i];
    const j = k !== undefined && d !== undefined ? 3 * k - 2 * d : undefined;
    return {
      ...(k !== undefined ? { k } : {}),
      ...(d !== undefined ? { d } : {}),
      ...(j !== undefined ? { j } : {}),
    };
  });
}

export function calcDmi(
  dataList: KLineData[],
  calcParams: number[],
): Array<{ pdi?: number; mdi?: number; adx?: number; adxr?: number }> {
  if (dataList.length < 2) return dataList.map(() => ({}));
  const period = Math.max(1, Math.round(calcParams[0] ?? 14));
  const adxrPeriod = Math.max(1, Math.round(calcParams[1] ?? 6));
  const trPrenan: Array<number | undefined> = [undefined];
  const plusDm: Array<number | undefined> = [undefined];
  const minusDm: Array<number | undefined> = [undefined];
  for (let i = 1; i < dataList.length; i += 1) {
    const cur = dataList[i]!;
    const prev = dataList[i - 1]!;
    trPrenan.push(Math.max(cur.high - cur.low, Math.abs(cur.high - prev.close), Math.abs(cur.low - prev.close)));
    const upMove = cur.high - prev.high;
    const downMove = prev.low - cur.low;
    plusDm.push(upMove > downMove && upMove > 0 ? upMove : 0);
    minusDm.push(downMove > upMove && downMove > 0 ? downMove : 0);
  }
  const atrSeries = wilderSeeded(trPrenan, period);
  const plusSmoothed = ewmFromFirstValid(plusDm, 1 / period);
  const minusSmoothed = ewmFromFirstValid(minusDm, 1 / period);
  const pdiSeries: Array<number | undefined> = [];
  const mdiSeries: Array<number | undefined> = [];
  const dxSeries: Array<number | undefined> = [];
  for (let i = 0; i < dataList.length; i += 1) {
    const atr = atrSeries[i];
    const pRaw = plusSmoothed[i];
    const mRaw = minusSmoothed[i];
    if (atr === undefined || atr === 0 || pRaw === undefined || mRaw === undefined) {
      pdiSeries.push(undefined);
      mdiSeries.push(undefined);
      dxSeries.push(undefined);
      continue;
    }
    const pdi = (100 / atr) * pRaw;
    const mdi = (100 / atr) * mRaw;
    pdiSeries.push(pdi);
    mdiSeries.push(mdi);
    const den = pdi + mdi;
    dxSeries.push(den === 0 ? undefined : (Math.abs(pdi - mdi) / den) * 100);
  }
  const adxSeries = ewmFromFirstValid(dxSeries, 1 / period);
  return dataList.map((_, i) => {
    const pdi = pdiSeries[i];
    const mdi = mdiSeries[i];
    const adx = adxSeries[i];
    const priorAdx = i >= adxrPeriod ? adxSeries[i - adxrPeriod] : undefined;
    const adxr = adx !== undefined && priorAdx !== undefined ? (adx + priorAdx) / 2 : undefined;
    return {
      ...(pdi !== undefined ? { pdi } : {}),
      ...(mdi !== undefined ? { mdi } : {}),
      ...(adx !== undefined ? { adx } : {}),
      ...(adxr !== undefined ? { adxr } : {}),
    };
  });
}

export function registerProphexParityIndicators(): void {
  const seriesColors = chartPalette.bands.series;
  const lineColors = chartPalette.indicatorLines;

  registerIndicator({
    name: "prophexRsi",
    shortName: "RSI",
    calcParams: [14],
    precision: 2,
    figures: [{ key: "rsi1", title: "RSI14: ", type: "line", styles: solidLineStyle(seriesColors.rsi, 1.45) }],
    regenerateFigures: (params) =>
      params.slice(0, 3).map((period, index) => ({
        key: `rsi${index + 1}`,
        title: `RSI${Math.round(period)}: `,
        type: "line",
        styles: solidLineStyle(
          index === 0 ? seriesColors.rsi : lineColors[index % lineColors.length]!,
          index === 0 ? 1.45 : 1.15,
        ),
      })),
    draw: createOscillatorZoneDraw({ lower: 30, upper: 70, valueKey: "rsi1" }),
    calc: (dataList, indicator) => calcRsi(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexKdj",
    shortName: "KDJ",
    calcParams: [9, 3, 3],
    precision: 2,
    figures: [
      { key: "k", title: "K: ", type: "line", styles: solidLineStyle(seriesColors.kdjK, 1.35) },
      { key: "d", title: "D: ", type: "line", styles: dashedLineStyle(seriesColors.kdjD, 1.15) },
      { key: "j", title: "J: ", type: "line", styles: solidLineStyle(seriesColors.kdjJ, 1.1) },
    ],
    draw: createOscillatorZoneDraw({ lower: 20, upper: 80 }),
    calc: (dataList, indicator) => calcKdj(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexDmi",
    shortName: "DMI",
    calcParams: [14, 6],
    precision: 2,
    figures: [
      { key: "pdi", title: "PDI: ", type: "line", styles: solidLineStyle(chartPalette.up, 1.25) },
      { key: "mdi", title: "MDI: ", type: "line", styles: solidLineStyle(chartPalette.down, 1.25) },
      { key: "adx", title: "ADX: ", type: "line", styles: solidLineStyle(seriesColors.adx, 1.6) },
      { key: "adxr", title: "ADXR: ", type: "line", styles: dashedLineStyle(seriesColors.adxr, 1.1) },
    ],
    draw: createReferenceLinesDraw([25]),
    calc: (dataList, indicator) => calcDmi(dataList, indicator.calcParams),
  });
}
