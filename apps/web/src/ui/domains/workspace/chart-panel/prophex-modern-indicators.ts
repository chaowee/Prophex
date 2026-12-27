import { registerIndicator, type IndicatorFigure, type KLineData } from "klinecharts";

import type { ProphexKLineData } from "./chart-types";
import { rollingSma } from "./prophex-extra-indicators";
import {
  buildChannelFigures,
  chartPalette,
  createChannelBandDraw,
  createOscillatorZoneDraw,
  createReferenceLinesDraw,
  dashedLineStyle,
  solidLineStyle,
} from "./prophex-indicator-bands";
import { calcRsiSeries, registerProphexParityIndicators, wilderSeeded } from "./prophex-parity-indicators";

/**
 * 现代合约盘口/波动/动量自研指标组（与后端 `indicator_spec_series.py` 逐根同源）：
 * `prophexVwap`、`prophexKc`、`prophexDc`、`prophexStochRsi`、`prophexMfi`、`prophexCvd`。
 */

function emaNumbers(values: number[], period: number): Array<number | undefined> {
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

export function calcVwap(
  dataList: KLineData[],
  calcParams: number[],
): Array<{ mid?: number; up?: number; dn?: number }> {
  const period = Math.max(1, Math.round(calcParams[0] ?? 20));
  const mult = Math.max(0.1, calcParams[1] ?? 2);
  const tps = dataList.map((bar) => (bar.high + bar.low + bar.close) / 3);
  return dataList.map((_, i) => {
    if (i + 1 < period) return {};
    let volSum = 0;
    let pvSum = 0;
    for (let j = i + 1 - period; j <= i; j += 1) {
      const vol = dataList[j]!.volume ?? 0;
      volSum += vol;
      pvSum += tps[j]! * vol;
    }
    let mean: number;
    let variance: number;
    if (volSum > 0) {
      mean = pvSum / volSum;
      let weightedSq = 0;
      for (let j = i + 1 - period; j <= i; j += 1) {
        const diff = tps[j]! - mean;
        weightedSq += (dataList[j]!.volume ?? 0) * diff * diff;
      }
      variance = weightedSq / volSum;
    } else {
      let tpSum = 0;
      for (let j = i + 1 - period; j <= i; j += 1) tpSum += tps[j]!;
      mean = tpSum / period;
      let sq = 0;
      for (let j = i + 1 - period; j <= i; j += 1) {
        const diff = tps[j]! - mean;
        sq += diff * diff;
      }
      variance = sq / period;
    }
    const std = Math.sqrt(Math.max(0, variance));
    return { mid: mean, up: mean + mult * std, dn: mean - mult * std };
  });
}

export function calcKc(dataList: KLineData[], calcParams: number[]): Array<{ up?: number; mid?: number; dn?: number }> {
  const period = Math.max(1, Math.round(calcParams[0] ?? 20));
  const mult = Math.max(0.1, calcParams[1] ?? 1.5);
  const closes = dataList.map((bar) => bar.close);
  const midSeries = emaNumbers(closes, period);
  const tr: Array<number | undefined> = dataList.map((bar, i) => {
    if (i === 0) return bar.high - bar.low;
    const prevClose = dataList[i - 1]!.close;
    return Math.max(bar.high - bar.low, Math.abs(bar.high - prevClose), Math.abs(bar.low - prevClose));
  });
  const atrSeries = wilderSeeded(tr, period);
  return dataList.map((_, i) => {
    const mid = midSeries[i];
    const atr = atrSeries[i];
    if (mid === undefined || atr === undefined) return {};
    return { up: mid + mult * atr, mid, dn: mid - mult * atr };
  });
}

export function calcDc(dataList: KLineData[], calcParams: number[]): Array<{ up?: number; mid?: number; dn?: number }> {
  const period = Math.max(1, Math.round(calcParams[0] ?? 20));
  return dataList.map((_, i) => {
    if (i + 1 < period) return {};
    let hh = Number.NEGATIVE_INFINITY;
    let ll = Number.POSITIVE_INFINITY;
    for (let j = i + 1 - period; j <= i; j += 1) {
      const bar = dataList[j]!;
      if (bar.high > hh) hh = bar.high;
      if (bar.low < ll) ll = bar.low;
    }
    return { up: hh, mid: (hh + ll) / 2, dn: ll };
  });
}

export function calcStochRsi(dataList: KLineData[], calcParams: number[]): Array<{ k?: number; d?: number }> {
  const rsiPeriod = Math.max(1, Math.round(calcParams[0] ?? 14));
  const stochPeriod = Math.max(1, Math.round(calcParams[1] ?? 14));
  const kSmooth = Math.max(1, Math.round(calcParams[2] ?? 3));
  const dSmooth = Math.max(1, Math.round(calcParams[3] ?? 3));
  const rsiSeries = calcRsiSeries(
    dataList.map((bar) => bar.close),
    rsiPeriod,
  );
  const stoch: Array<number | undefined> = dataList.map((_, i) => {
    if (i + 1 < stochPeriod) return undefined;
    let lowR = Number.POSITIVE_INFINITY;
    let highR = Number.NEGATIVE_INFINITY;
    for (let j = i + 1 - stochPeriod; j <= i; j += 1) {
      const val = rsiSeries[j];
      if (val === undefined) return undefined;
      if (val < lowR) lowR = val;
      if (val > highR) highR = val;
    }
    const cur = rsiSeries[i]!;
    return highR === lowR ? 0 : ((cur - lowR) / (highR - lowR)) * 100;
  });
  const kSeries = rollingSma(stoch, kSmooth);
  const dSeries = rollingSma(kSeries, dSmooth);
  return dataList.map((_, i) => ({
    ...(kSeries[i] !== undefined ? { k: kSeries[i] } : {}),
    ...(dSeries[i] !== undefined ? { d: dSeries[i] } : {}),
  }));
}

export function calcMfi(dataList: KLineData[], calcParams: number[]): Array<{ mfi?: number }> {
  const period = Math.max(1, Math.round(calcParams[0] ?? 14));
  if (dataList.length <= period) return dataList.map(() => ({}));
  const tps = dataList.map((bar) => (bar.high + bar.low + bar.close) / 3);
  const posFlow = new Array<number>(dataList.length).fill(0);
  const negFlow = new Array<number>(dataList.length).fill(0);
  for (let i = 1; i < dataList.length; i += 1) {
    const mf = tps[i]! * (dataList[i]!.volume ?? 0);
    if (tps[i]! > tps[i - 1]!) posFlow[i] = mf;
    else if (tps[i]! < tps[i - 1]!) negFlow[i] = mf;
  }
  return dataList.map((_, i) => {
    if (i < period) return {};
    let pSum = 0;
    let nSum = 0;
    for (let j = i + 1 - period; j <= i; j += 1) {
      pSum += posFlow[j]!;
      nSum += negFlow[j]!;
    }
    const mfi = nSum === 0 ? (pSum > 0 ? 100 : 50) : 100 - 100 / (1 + pSum / nSum);
    return { mfi };
  });
}

export function calcCvd(
  dataList: KLineData[],
  calcParams: number[],
): Array<{ delta?: number; cvd?: number; maCvd?: number }> {
  const cvdSeries: Array<number | undefined> = new Array(dataList.length).fill(undefined);
  const deltaSeries: Array<number | undefined> = new Array(dataList.length).fill(undefined);
  let cumulative = 0;
  let started = false;
  for (let i = 0; i < dataList.length; i += 1) {
    const bar = dataList[i] as ProphexKLineData;
    const tb = bar.takerBuyVolume;
    const vol = bar.volume;
    if (tb === undefined || !Number.isFinite(tb) || vol === undefined || !Number.isFinite(vol)) continue;
    const d = 2 * tb - vol;
    deltaSeries[i] = d;
    if (!started) {
      started = true;
      cumulative = d;
    } else {
      cumulative += d;
    }
    cvdSeries[i] = cumulative;
  }
  const hasMa = calcParams.length > 0 && Number.isFinite(calcParams[0]) && calcParams[0]! >= 1;
  const maSeries = hasMa ? rollingSma(cvdSeries, calcParams[0]!) : [];
  return dataList.map((_, i) => ({
    ...(deltaSeries[i] !== undefined ? { delta: deltaSeries[i] } : {}),
    ...(cvdSeries[i] !== undefined ? { cvd: cvdSeries[i] } : {}),
    ...(hasMa && maSeries[i] !== undefined ? { maCvd: maSeries[i] } : {}),
  }));
}

function cvdFigures(params: number[]): IndicatorFigure<{ delta?: number; cvd?: number; maCvd?: number }>[] {
  const seriesColors = chartPalette.bands.series;
  const figures: IndicatorFigure<{ delta?: number; cvd?: number; maCvd?: number }>[] = [
    {
      key: "delta",
      title: "Delta: ",
      type: "bar",
      baseValue: 0,
      styles: ({ data, defaultStyles }) => {
        const value = (data.current as { delta?: number } | null | undefined)?.delta ?? 0;
        const barColors = defaultStyles?.bars[0];
        const color = value > 0 ? barColors?.upColor : value < 0 ? barColors?.downColor : barColors?.noChangeColor;
        return color ? { style: "fill", borderColor: color, color } : {};
      },
    },
    { key: "cvd", title: "CVD: ", type: "line", styles: solidLineStyle(seriesColors.cvd, 1.45) },
  ];
  if (params.length > 0 && Number.isFinite(params[0]) && params[0]! >= 1) {
    figures.push({
      key: "maCvd",
      title: `MACVD(${Math.round(params[0]!)}): `,
      type: "line",
      styles: dashedLineStyle(seriesColors.cvdMa, 1.15),
    });
  }
  return figures;
}

export function registerProphexModernIndicators(): void {
  registerProphexParityIndicators();
  const bands = chartPalette.bands;

  registerIndicator({
    name: "prophexVwap",
    shortName: "VWAP",
    series: "price",
    calcParams: [20, 2],
    precision: 4,
    shouldOhlc: true,
    figures: buildChannelFigures({ up: "UP: ", mid: "VWAP: ", dn: "DN: " }, bands.vwap),
    draw: createChannelBandDraw("up", "dn", bands.vwap.fill),
    calc: (dataList, indicator) => calcVwap(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexKc",
    shortName: "KC",
    series: "price",
    calcParams: [20, 1.5],
    precision: 4,
    shouldOhlc: true,
    figures: buildChannelFigures({ up: "UP: ", mid: "MID: ", dn: "DN: " }, bands.kc),
    draw: createChannelBandDraw("up", "dn", bands.kc.fill),
    calc: (dataList, indicator) => calcKc(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexDc",
    shortName: "DC",
    series: "price",
    calcParams: [20],
    precision: 4,
    shouldOhlc: true,
    figures: buildChannelFigures({ up: "UP: ", mid: "MID: ", dn: "DN: " }, bands.dc, { midDashed: true }),
    draw: createChannelBandDraw("up", "dn", bands.dc.fill),
    calc: (dataList, indicator) => calcDc(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexStochRsi",
    shortName: "StochRSI",
    calcParams: [14, 14, 3, 3],
    precision: 2,
    figures: [
      { key: "k", title: "K: ", type: "line", styles: solidLineStyle(bands.series.stochK, 1.4) },
      { key: "d", title: "D: ", type: "line", styles: dashedLineStyle(bands.series.stochD, 1.15) },
    ],
    draw: createOscillatorZoneDraw({ lower: 20, upper: 80, valueKey: "k" }),
    calc: (dataList, indicator) => calcStochRsi(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexMfi",
    shortName: "MFI",
    calcParams: [14],
    precision: 2,
    figures: [{ key: "mfi", title: "MFI: ", type: "line", styles: solidLineStyle(bands.series.mfi, 1.45) }],
    draw: createOscillatorZoneDraw({ lower: 20, upper: 80, valueKey: "mfi" }),
    calc: (dataList, indicator) => calcMfi(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexCvd",
    shortName: "CVD",
    calcParams: [20],
    precision: 2,
    shouldFormatBigNumber: true,
    figures: cvdFigures([20]),
    regenerateFigures: (params) => cvdFigures(params),
    draw: createReferenceLinesDraw([0], true),
    calc: (dataList, indicator) => calcCvd(dataList, indicator.calcParams),
  });
}
