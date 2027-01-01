import { registerIndicator, type KLineData } from "klinecharts";

import {
  chartPalette,
  createOscillatorZoneDraw,
  createReferenceLinesDraw,
  dashedLineStyle,
  solidLineStyle,
} from "./prophex-indicator-bands";

/**
 * 自研标准公式指标组（接管上游 KLineCharts v10 存在公式缺陷或大数溢出问题的内置指标）：
 * - `prophexPvt`：标准价量趋势 `PVT_t = PVT_{t-1} + V_t * (C_t - C_{t-1}) / C_{t-1}` + 大数缩写；
 * - `prophexObv`：能量潮 `OBV` + 均线 + 大数缩写（避免千亿级成交量撑宽主图右侧价格轴）；
 * - `prophexCr`：真正按 `params[0]` 窗口滚动求和的能量指标 `CR` + 4 条前移均线；
 * - `prophexEmv`：按窗口均量归一化的简易波动指标 `EMV`，同时激活 `params[0]` 与 `params[1]` 信号线；
 * - `prophexSar`：按初始趋势播种且多空双向对称重置加速因子的抛物线转向 `SAR`。
 */

/** 标准 SMA 播种的指数移动平均（EMA），供 MACD、EMA 与 KC 共享同一算法实现。 */
export function emaSeries(values: number[], period: number): Array<number | undefined> {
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

export function rollingSma(values: Array<number | undefined>, period: number): Array<number | undefined> {
  const n = Math.max(1, Math.round(period));
  const out: Array<number | undefined> = new Array(values.length).fill(undefined);
  const ring = new Float64Array(n);
  let head = 0;
  let count = 0;
  let sum = 0;
  for (let i = 0; i < values.length; i += 1) {
    const val = values[i];
    if (val === undefined || !Number.isFinite(val)) continue;
    if (count < n) {
      ring[count] = val;
      count += 1;
      sum += val;
    } else {
      sum += val - ring[head]!;
      ring[head] = val;
      head += 1;
      if (head === n) head = 0;
    }
    if (count === n) {
      out[i] = sum / n;
    }
  }
  return out;
}

export function calcPvt(dataList: KLineData[]): Array<{ pvt?: number }> {
  let cumulative = 0;
  return dataList.map((bar, index) => {
    if (index === 0) return { pvt: 0 };
    const prevClose = dataList[index - 1]!.close;
    const volume = bar.volume ?? 0;
    if (prevClose > 0 && Number.isFinite(prevClose)) {
      cumulative += volume * ((bar.close - prevClose) / prevClose);
    }
    return { pvt: cumulative };
  });
}

export function calcObv(dataList: KLineData[], calcParams: number[]): Array<{ obv?: number; maObv?: number }> {
  const obvSeries: Array<number | undefined> = [];
  let cumulative = 0;
  for (let i = 0; i < dataList.length; i += 1) {
    if (i > 0) {
      const close = dataList[i]!.close;
      const prevClose = dataList[i - 1]!.close;
      const volume = dataList[i]!.volume ?? 0;
      if (close > prevClose) cumulative += volume;
      else if (close < prevClose) cumulative -= volume;
    }
    obvSeries.push(cumulative);
  }
  const hasMa = calcParams.length > 0 && Number.isFinite(calcParams[0]) && calcParams[0]! >= 1;
  const maSeries = hasMa ? rollingSma(obvSeries, calcParams[0]!) : [];
  return obvSeries.map((obv, i) => ({
    ...(obv !== undefined ? { obv } : {}),
    ...(hasMa && maSeries[i] !== undefined ? { maObv: maSeries[i] } : {}),
  }));
}

export function calcCr(
  dataList: KLineData[],
  calcParams: number[],
): Array<{ cr?: number; ma1?: number; ma2?: number; ma3?: number; ma4?: number }> {
  const period = Math.max(1, Math.round(calcParams[0] ?? 26));
  const maPeriods = [
    Math.max(1, Math.round(calcParams[1] ?? 10)),
    Math.max(1, Math.round(calcParams[2] ?? 20)),
    Math.max(1, Math.round(calcParams[3] ?? 40)),
    Math.max(1, Math.round(calcParams[4] ?? 60)),
  ] as const;

  const upRing = new Float64Array(period);
  const downRing = new Float64Array(period);
  let head = 0;
  let count = 0;
  let sumUp = 0;
  let sumDown = 0;
  const crSeries: Array<number | undefined> = new Array(dataList.length).fill(undefined);

  for (let i = 1; i < dataList.length; i += 1) {
    const prev = dataList[i - 1]!;
    const cur = dataList[i]!;
    const mid = (prev.high + prev.low + prev.open + prev.close) / 4;
    const up = Math.max(0, cur.high - mid);
    const down = Math.max(0, mid - cur.low);
    if (count < period) {
      upRing[count] = up;
      downRing[count] = down;
      count += 1;
      sumUp += up;
      sumDown += down;
    } else {
      sumUp += up - upRing[head]!;
      sumDown += down - downRing[head]!;
      upRing[head] = up;
      downRing[head] = down;
      head += 1;
      if (head === period) head = 0;
    }
    if (count === period) {
      crSeries[i] = sumDown === 0 ? 100 : (sumUp / sumDown) * 100;
    }
  }

  const shiftedMas = maPeriods.map((maPeriod) => {
    const rawMa = rollingSma(crSeries, maPeriod);
    const shift = Math.floor(maPeriod / 2.5 + 1);
    return rawMa.map((_, idx) => (idx >= shift ? rawMa[idx - shift] : undefined));
  });

  return dataList.map((_, i) => ({
    ...(crSeries[i] !== undefined ? { cr: crSeries[i] } : {}),
    ...(shiftedMas[0]![i] !== undefined ? { ma1: shiftedMas[0]![i] } : {}),
    ...(shiftedMas[1]![i] !== undefined ? { ma2: shiftedMas[1]![i] } : {}),
    ...(shiftedMas[2]![i] !== undefined ? { ma3: shiftedMas[2]![i] } : {}),
    ...(shiftedMas[3]![i] !== undefined ? { ma4: shiftedMas[3]![i] } : {}),
  }));
}

export function calcEmv(dataList: KLineData[], calcParams: number[]): Array<{ emv?: number; maEmv?: number }> {
  const period = Math.max(1, Math.round(calcParams[0] ?? 14));
  const signalPeriod = Math.max(1, Math.round(calcParams[1] ?? 9));
  const avgVol = rollingSma(
    dataList.map((bar) => bar.volume),
    period,
  );
  const rawEmv: Array<number | undefined> = new Array(dataList.length).fill(undefined);
  for (let i = 1; i < dataList.length; i += 1) {
    const cur = dataList[i]!;
    const prev = dataList[i - 1]!;
    const range = cur.high - cur.low;
    const curVol = cur.volume ?? 0;
    const baseVol = avgVol[i] ?? curVol;
    const prevMid = (prev.high + prev.low) / 2;
    if (range > 0 && curVol > 0 && baseVol > 0 && prevMid > 0) {
      const distancePct = (((cur.high + cur.low) / 2 - prevMid) / prevMid) * 100;
      const relVolume = curVol / baseVol;
      const rangePct = (range / prevMid) * 100;
      rawEmv[i] = (distancePct * rangePct) / relVolume;
    } else {
      rawEmv[i] = 0;
    }
  }
  const emvSeries = rollingSma(rawEmv, period);
  const maEmvSeries = rollingSma(emvSeries, signalPeriod);
  return dataList.map((_, i) => ({
    ...(emvSeries[i] !== undefined ? { emv: emvSeries[i] } : {}),
    ...(maEmvSeries[i] !== undefined ? { maEmv: maEmvSeries[i] } : {}),
  }));
}

export function calcSar(dataList: KLineData[], calcParams: number[]): Array<{ sar?: number; bull?: number }> {
  if (dataList.length < 2) return dataList.map(() => ({}));
  const startAf = Math.max(0.001, (calcParams[0] ?? 2) / 100);
  const stepAf = Math.max(0.001, (calcParams[1] ?? 2) / 100);
  const maxAf = Math.max(startAf, (calcParams[2] ?? 20) / 100);

  const out: Array<{ sar?: number; bull?: number }> = [{}];
  const bar0 = dataList[0]!;
  const bar1 = dataList[1]!;
  let isBull = bar1.high + bar1.low >= bar0.high + bar0.low;
  let sar = isBull ? Math.min(bar0.low, bar1.low) : Math.max(bar0.high, bar1.high);
  let ep = isBull ? Math.max(bar0.high, bar1.high) : Math.min(bar0.low, bar1.low);
  let af = startAf;
  out.push({ sar, bull: isBull ? 1 : -1 });

  for (let i = 2; i < dataList.length; i += 1) {
    const bar = dataList[i]!;
    const prev1 = dataList[i - 1]!;
    const prev2 = dataList[i - 2]!;
    let nextSar = sar + af * (ep - sar);
    if (isBull) {
      nextSar = Math.min(nextSar, prev1.low, prev2.low);
      if (bar.low < nextSar) {
        isBull = false;
        nextSar = Math.max(ep, bar.high);
        ep = bar.low;
        af = startAf;
      } else if (bar.high > ep) {
        ep = bar.high;
        af = Math.min(maxAf, af + stepAf);
      }
    } else {
      nextSar = Math.max(nextSar, prev1.high, prev2.high);
      if (bar.high > nextSar) {
        isBull = true;
        nextSar = Math.min(ep, bar.low);
        ep = bar.high;
        af = startAf;
      } else if (bar.low < ep) {
        ep = bar.low;
        af = Math.min(maxAf, af + stepAf);
      }
    }
    sar = nextSar;
    out.push({ sar, bull: isBull ? 1 : -1 });
  }
  return out;
}

export function calcSmaCn(dataList: KLineData[], calcParams: number[]): Array<{ sma?: number }> {
  const n = Math.max(1, Math.round(calcParams[0] ?? 12));
  const m = Math.max(1, Math.min(Math.round(calcParams[1] ?? 2), n));
  if (dataList.length < n) return dataList.map(() => ({}));
  const out: Array<{ sma?: number }> = new Array(dataList.length).fill(null).map(() => ({}));
  let sum = 0;
  for (let i = 0; i < n; i += 1) sum += dataList[i]!.close;
  let prev = sum / n;
  out[n - 1] = { sma: prev };
  for (let i = n; i < dataList.length; i += 1) {
    prev = (m * dataList[i]!.close + (n - m) * prev) / n;
    out[i] = { sma: prev };
  }
  return out;
}

export function calcBrar(dataList: KLineData[], calcParams: number[]): Array<{ br?: number; ar?: number }> {
  const n = Math.max(1, Math.round(calcParams[0] ?? 26));
  const hoRing = new Float64Array(n);
  const olRing = new Float64Array(n);
  const hcyRing = new Float64Array(n);
  const cylRing = new Float64Array(n);
  let head = 0;
  let count = 0;
  let sumHo = 0;
  let sumOl = 0;
  let sumHcy = 0;
  let sumCyl = 0;
  return dataList.map((bar, i) => {
    const prevClose = i > 0 ? dataList[i - 1]!.close : bar.close;
    const ho = Math.max(0, bar.high - bar.open);
    const ol = Math.max(0, bar.open - bar.low);
    const hcy = Math.max(0, bar.high - prevClose);
    const cyl = Math.max(0, prevClose - bar.low);
    if (count < n) {
      hoRing[count] = ho;
      olRing[count] = ol;
      hcyRing[count] = hcy;
      cylRing[count] = cyl;
      count += 1;
      sumHo += ho;
      sumOl += ol;
      sumHcy += hcy;
      sumCyl += cyl;
    } else {
      sumHo += ho - hoRing[head]!;
      sumOl += ol - olRing[head]!;
      sumHcy += hcy - hcyRing[head]!;
      sumCyl += cyl - cylRing[head]!;
      hoRing[head] = ho;
      olRing[head] = ol;
      hcyRing[head] = hcy;
      cylRing[head] = cyl;
      head += 1;
      if (head === n) head = 0;
    }
    if (count < n) return {};
    return {
      br: sumCyl === 0 ? 0 : (sumHcy / sumCyl) * 100,
      ar: sumOl === 0 ? 0 : (sumHo / sumOl) * 100,
    };
  });
}

export function calcAo(dataList: KLineData[], calcParams: number[]): Array<{ ao?: number }> {
  const fast = Math.max(1, Math.round(calcParams[0] ?? 5));
  const slow = Math.max(1, Math.round(calcParams[1] ?? 34));
  const midpoints = dataList.map((bar) => (bar.high + bar.low) / 2);
  const fastMa = rollingSma(midpoints, fast);
  const slowMa = rollingSma(midpoints, slow);
  return dataList.map((_, i) => {
    const f = fastMa[i];
    const s = slowMa[i];
    return f !== undefined && s !== undefined ? { ao: f - s } : {};
  });
}

export function calcCci(dataList: KLineData[], calcParams: number[]): Array<{ cci?: number }> {
  const period = Math.max(1, Math.round(calcParams[0] ?? 20));
  const tps = new Float64Array(dataList.length);
  const out: Array<{ cci?: number }> = new Array(dataList.length);
  for (let i = 0; i < dataList.length; i += 1) {
    const bar = dataList[i]!;
    const tp = (bar.high + bar.low + bar.close) / 3;
    tps[i] = tp;
    if (i + 1 < period) {
      out[i] = {};
      continue;
    }
    const start = i + 1 - period;
    let sum = 0;
    for (let j = start; j <= i; j += 1) sum += tps[j]!;
    const mean = sum / period;
    let devSum = 0;
    for (let j = start; j <= i; j += 1) devSum += Math.abs(tps[j]! - mean);
    const meanDev = devSum / period;
    out[i] = { cci: meanDev === 0 ? 0 : (tp - mean) / (0.015 * meanDev) };
  }
  return out;
}

export function registerProphexExtraIndicators(): void {
  const seriesColors = chartPalette.bands.series;
  const lines = chartPalette.indicatorLines;

  registerIndicator({
    name: "prophexPvt",
    shortName: "PVT",
    calcParams: [],
    precision: 2,
    shouldFormatBigNumber: true,
    figures: [{ key: "pvt", title: "PVT: ", type: "line", styles: solidLineStyle(seriesColors.pvt, 1.4) }],
    calc: (dataList) => calcPvt(dataList),
  });

  registerIndicator({
    name: "prophexObv",
    shortName: "OBV",
    calcParams: [30],
    precision: 2,
    shouldFormatBigNumber: true,
    figures: [
      { key: "obv", title: "OBV: ", type: "line", styles: solidLineStyle(seriesColors.obv, 1.45) },
      { key: "maObv", title: "MAOBV: ", type: "line", styles: dashedLineStyle(seriesColors.obvMa, 1.15) },
    ],
    calc: (dataList, indicator) => calcObv(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexCr",
    shortName: "CR",
    calcParams: [26, 10, 20, 40, 60],
    precision: 2,
    figures: [
      { key: "cr", title: "CR: ", type: "line", styles: solidLineStyle(lines[1]!, 1.45) },
      { key: "ma1", title: "MA1: ", type: "line", styles: dashedLineStyle(lines[0]!, 1.05) },
      { key: "ma2", title: "MA2: ", type: "line", styles: dashedLineStyle(lines[2]!, 1.05) },
      { key: "ma3", title: "MA3: ", type: "line", styles: dashedLineStyle(lines[3]!, 1.05) },
      { key: "ma4", title: "MA4: ", type: "line", styles: dashedLineStyle(lines[4]!, 1.05) },
    ],
    draw: createReferenceLinesDraw([100]),
    calc: (dataList, indicator) => calcCr(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexEmv",
    shortName: "EMV",
    calcParams: [14, 9],
    precision: 2,
    figures: [
      { key: "emv", title: "EMV: ", type: "line", styles: solidLineStyle(seriesColors.emv, 1.4) },
      { key: "maEmv", title: "MAEMV: ", type: "line", styles: dashedLineStyle(seriesColors.emvMa, 1.15) },
    ],
    draw: createReferenceLinesDraw([0], true),
    calc: (dataList, indicator) => calcEmv(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexSar",
    shortName: "SAR",
    series: "price",
    calcParams: [2, 2, 20],
    precision: 4,
    shouldOhlc: true,
    figures: [
      {
        key: "sar",
        title: "SAR: ",
        type: "circle",
        styles: ({ data, defaultStyles }) => {
          const bull = (data.current as { bull?: number } | null | undefined)?.bull ?? 1;
          const barColors = defaultStyles?.bars[0];
          const color = bull >= 0 ? barColors?.upColor : barColors?.downColor;
          return color ? { color } : {};
        },
      },
    ],
    calc: (dataList, indicator) => calcSar(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexSma",
    shortName: "SMA",
    series: "price",
    calcParams: [12, 2],
    precision: 4,
    shouldOhlc: true,
    figures: [{ key: "sma", title: "SMA: ", type: "line", styles: solidLineStyle(seriesColors.sma, 1.4) }],
    calc: (dataList, indicator) => calcSmaCn(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexBrar",
    shortName: "BRAR",
    calcParams: [26],
    precision: 2,
    figures: [
      { key: "br", title: "BR: ", type: "line", styles: solidLineStyle(seriesColors.br, 1.35) },
      { key: "ar", title: "AR: ", type: "line", styles: dashedLineStyle(seriesColors.ar, 1.2) },
    ],
    draw: createReferenceLinesDraw([100]),
    calc: (dataList, indicator) => calcBrar(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexCci",
    shortName: "CCI",
    calcParams: [20],
    precision: 2,
    figures: [{ key: "cci", title: "CCI: ", type: "line", styles: solidLineStyle(seriesColors.cci, 1.4) }],
    draw: createOscillatorZoneDraw({ lower: -100, upper: 100, valueKey: "cci", zeroLine: true }),
    calc: (dataList, indicator) => calcCci(dataList, indicator.calcParams),
  });

  registerIndicator({
    name: "prophexAo",
    shortName: "AO",
    calcParams: [5, 34],
    precision: 4,
    figures: [
      {
        key: "ao",
        title: "AO: ",
        type: "bar",
        baseValue: 0,
        styles: ({ data, defaultStyles }) => {
          const cur = (data.current as { ao?: number } | null | undefined)?.ao ?? 0;
          const prev = (data.prev as { ao?: number } | null | undefined)?.ao;
          const barColors = defaultStyles?.bars[0];
          const rising = prev === undefined ? cur >= 0 : cur >= prev;
          const color = rising ? barColors?.upColor : barColors?.downColor;
          const contracting =
            prev !== undefined && Math.sign(cur) === Math.sign(prev) && Math.abs(cur) < Math.abs(prev);
          if (!color) return {};
          return contracting
            ? { style: "stroke", borderColor: color, color }
            : { style: "fill", borderColor: color, color };
        },
      },
    ],
    draw: createReferenceLinesDraw([0], true),
    calc: (dataList, indicator) => calcAo(dataList, indicator.calcParams),
  });
}
