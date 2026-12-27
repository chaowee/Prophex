import { useCallback, useMemo, useRef } from "react";

import {
  computeVolumeMedian,
  getPricePrecision,
  priceDecimalsOf,
  toChartSeries,
  volumePrecisionFromMedian,
} from "./chart-utils";
import type {
  ChartPanelDataProps,
  ChartPanelInteractionProps,
  ChartPoint,
  ParsedChartPoint,
  ProphexKLineData,
} from "./chart-types";

type Options = {
  data: ChartPanelDataProps["points"];
  /** 载荷自报的交易对：与 `symbol` 不符时（换标的过渡帧）按无数据渲染，防止旧标的精度污染新标的。 */
  dataSymbol?: string | null;
  /** 载荷自报的周期：与 `timeframe` 不符时（切周期那一帧）按无数据渲染。 */
  dataTimeframe: string | null;
  symbol?: string;
  timeframe: string;
  onLoadOlderBars?: ChartPanelInteractionProps["onLoadOlderBars"];
};

const PRICE_PRECISION_WINDOW = 200;

type SeriesCache = {
  input: ChartPoint[];
  parsed: ParsedChartPoint[];
  bars: ProphexKLineData[];
  /** 最近 200 根中除最末根之外的价格最大小数位：尾根跳动时可 O(1) 精确合成精度。 */
  prefixPricePrecision: number;
  pricePrecision: number;
  volumeMedian: number | null;
  volumePrecision: number;
  lastVolume: number;
};

function pointPriceDecimals(point: ChartPoint): number {
  return Math.max(
    priceDecimalsOf(point.open),
    priceDecimalsOf(point.high),
    priceDecimalsOf(point.low),
    priceDecimalsOf(point.close),
  );
}

function prefixPricePrecisionOf(points: ChartPoint[]): number {
  if (points.length <= 1) return 2;
  const start = Math.max(0, points.length - PRICE_PRECISION_WINDOW);
  let maximum = 2;
  for (let i = start; i < points.length - 1; i += 1) {
    const d = pointPriceDecimals(points[i]!);
    if (d > maximum) maximum = d;
    if (maximum === 10) return 10;
  }
  return maximum;
}

function parseTailPoint(point: ChartPoint): { parsed: ParsedChartPoint; bar: ProphexKLineData } | null {
  const time = Date.parse(point.ts);
  const open = Number(point.open);
  const high = Number(point.high);
  const low = Number(point.low);
  const close = Number(point.close);
  const volume = Number(point.volume);
  if (!Number.isFinite(time) || ![open, high, low, close].every(Number.isFinite)) return null;
  const rawTakerBuy =
    point.taker_buy_base_volume !== undefined && point.taker_buy_base_volume !== null
      ? Number(point.taker_buy_base_volume)
      : Number.NaN;
  const takerBuyVolume = Number.isFinite(rawTakerBuy) ? rawTakerBuy : undefined;
  return {
    parsed: {
      ts: point.ts,
      time,
      open,
      high,
      low,
      close,
      volume,
      ...(takerBuyVolume !== undefined ? { takerBuyVolume } : {}),
    },
    bar: {
      timestamp: time,
      open,
      high,
      low,
      close,
      volume,
      ...(takerBuyVolume !== undefined ? { takerBuyVolume } : {}),
    },
  };
}

function samePrefix(previous: ChartPoint[], next: ChartPoint[], count: number): boolean {
  for (let i = 0; i < count; i += 1) {
    if (previous[i] !== next[i]) return false;
  }
  return true;
}

function isSameSideOfMedian(oldVol: number, newVol: number, median: number | null): boolean {
  if (oldVol === newVol) return true;
  if (median === null) return !(Number.isFinite(newVol) && newVol > 0);
  if (!Number.isFinite(oldVol) || oldVol <= 0 || !Number.isFinite(newVol) || newVol <= 0) return false;
  return (oldVol > median && newVol > median) || (oldVol < median && newVol < median);
}

/**
 * 这一屏数据的三件事：载荷 → 引擎认的序列、价格精度、"往左取更早"那一层的类型转换。
 *
 * 实时 K 线推送每秒数次且只改最后一根（或追加一根新 K 线）：前缀引用未变时走 O(1) 增量尾根转换
 * 与 O(1) 精度推导，避免对整窗 K 线重复执行 `Date.parse`、排序与 200 根小数位扫描。
 */
export function useChartPanelSeries({
  data,
  dataSymbol = null,
  dataTimeframe,
  symbol,
  timeframe,
  onLoadOlderBars,
}: Options) {
  const dataIsStale =
    (dataTimeframe !== null && dataTimeframe !== timeframe) ||
    (dataSymbol !== null && symbol !== undefined && dataSymbol !== symbol);
  const effectiveData = useMemo(() => (dataIsStale ? [] : data), [data, dataIsStale]);
  const cacheRef = useRef<SeriesCache | null>(null);
  const computed = useMemo(() => {
    const cached = cacheRef.current;
    if (
      cached &&
      effectiveData.length > 0 &&
      cached.input.length === cached.parsed.length &&
      (effectiveData.length === cached.input.length || effectiveData.length === cached.input.length + 1)
    ) {
      const sameLength = effectiveData.length === cached.input.length;
      const prefixCount = cached.input.length - (sameLength ? 1 : 0);
      if (samePrefix(cached.input, effectiveData, prefixCount)) {
        const tailPoint = effectiveData[effectiveData.length - 1]!;
        const tail = parseTailPoint(tailPoint);
        const anchorTime = prefixCount > 0 ? cached.parsed[prefixCount - 1]!.time : Number.NEGATIVE_INFINITY;
        if (
          tail &&
          (sameLength
            ? tail.parsed.time === cached.parsed[cached.parsed.length - 1]!.time && tail.parsed.time > anchorTime
            : tail.parsed.time > anchorTime)
        ) {
          const nextParsed = sameLength
            ? [...cached.parsed.slice(0, -1), tail.parsed]
            : [...cached.parsed, tail.parsed];
          const nextBars = sameLength ? [...cached.bars.slice(0, -1), tail.bar] : [...cached.bars, tail.bar];
          const prefixPricePrecision = sameLength ? cached.prefixPricePrecision : prefixPricePrecisionOf(effectiveData);
          const pricePrecision = Math.max(prefixPricePrecision, pointPriceDecimals(tailPoint));
          const tailVolume = tail.parsed.volume;
          let volumeMedian = cached.volumeMedian;
          let volumePrecision = cached.volumePrecision;
          if (!sameLength || !isSameSideOfMedian(cached.lastVolume, tailVolume, cached.volumeMedian)) {
            volumeMedian = computeVolumeMedian(effectiveData);
            volumePrecision = volumeMedian === null ? 2 : volumePrecisionFromMedian(volumeMedian);
          }
          const nextCache: SeriesCache = {
            input: effectiveData,
            parsed: nextParsed,
            bars: nextBars,
            prefixPricePrecision,
            pricePrecision,
            volumeMedian,
            volumePrecision,
            lastVolume: tailVolume,
          };
          cacheRef.current = nextCache;
          return nextCache;
        }
      }
    }
    const full = toChartSeries(effectiveData);
    const prefixPricePrecision = prefixPricePrecisionOf(effectiveData);
    const pricePrecision =
      effectiveData.length > 0
        ? Math.max(prefixPricePrecision, pointPriceDecimals(effectiveData[effectiveData.length - 1]!))
        : getPricePrecision(effectiveData);
    const volumeMedian = computeVolumeMedian(effectiveData);
    const volumePrecision = volumeMedian === null ? 2 : volumePrecisionFromMedian(volumeMedian);
    const lastVolume = full.parsed.length > 0 ? full.parsed[full.parsed.length - 1]!.volume : Number.NaN;
    const nextCache: SeriesCache = {
      input: effectiveData,
      parsed: full.parsed,
      bars: full.bars,
      prefixPricePrecision,
      pricePrecision,
      volumeMedian,
      volumePrecision,
      lastVolume,
    };
    cacheRef.current = nextCache;
    return nextCache;
  }, [effectiveData]);
  const loadOlderBars = useCallback(async () => {
    const result = await onLoadOlderBars?.();
    if (!result) return { bars: [], hasMore: false };
    return { bars: toChartSeries(result.points).bars, hasMore: result.hasMore };
  }, [onLoadOlderBars]);
  return {
    dataIsStale,
    effectiveData,
    parsedData: computed.parsed,
    klineData: computed.bars,
    dataPricePrecision: computed.pricePrecision,
    dataVolumePrecision: computed.volumePrecision,
    loadOlderBars,
  };
}
