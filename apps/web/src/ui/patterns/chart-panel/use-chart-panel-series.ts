import { useCallback, useMemo, useRef } from "react";

import { getPricePrecision, getVolumePrecision, toChartSeries } from "./chart-utils";
import type { ChartPanelProps, ChartPoint, ParsedChartPoint, ProphexKLineData } from "./chart-types";

type Options = {
  data: ChartPanelProps["data"];
  /** 载荷自报的周期：与 `timeframe` 不符时（切周期那一帧）按无数据渲染。 */
  dataTimeframe: string | null;
  timeframe: string;
  onLoadOlderBars?: ChartPanelProps["onLoadOlderBars"];
};

type SeriesCache = {
  input: ChartPoint[];
  parsed: ParsedChartPoint[];
  bars: ProphexKLineData[];
};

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
  if (count === 0) return true;
  if (previous[0] !== next[0]) return false;
  const lastPrefix = count - 1;
  if (previous[lastPrefix] !== next[lastPrefix]) return false;
  const middle = count >> 1;
  return previous[middle] === next[middle];
}

/**
 * 这一屏数据的三件事：载荷 → 引擎认的序列、价格精度、"往左取更早"那一层的类型转换。
 *
 * 实时 K 线推送每秒数次且只改最后一根（或追加一根新 K 线）：前缀引用未变时走 O(1) 增量尾根转换，
 * 避免对整窗数千根 K 线重复执行 `Date.parse` 与排序。
 */
export function useChartPanelSeries({ data, dataTimeframe, timeframe, onLoadOlderBars }: Options) {
  const dataIsStale = dataTimeframe !== null && dataTimeframe !== timeframe;
  const effectiveData = useMemo(() => (dataIsStale ? [] : data), [data, dataIsStale]);
  const cacheRef = useRef<SeriesCache | null>(null);
  const { parsed: parsedData, bars: klineData } = useMemo(() => {
    const cached = cacheRef.current;
    if (
      cached &&
      effectiveData.length > 0 &&
      cached.input.length === cached.parsed.length &&
      (effectiveData.length === cached.input.length || effectiveData.length === cached.input.length + 1)
    ) {
      const prefixCount = cached.input.length - (effectiveData.length === cached.input.length ? 1 : 0);
      if (samePrefix(cached.input, effectiveData, prefixCount)) {
        const tail = parseTailPoint(effectiveData[effectiveData.length - 1]!);
        const anchorTime = prefixCount > 0 ? cached.parsed[prefixCount - 1]!.time : Number.NEGATIVE_INFINITY;
        if (
          tail &&
          (effectiveData.length === cached.input.length
            ? tail.parsed.time === cached.parsed[cached.parsed.length - 1]!.time && tail.parsed.time > anchorTime
            : tail.parsed.time > anchorTime)
        ) {
          const nextParsed =
            effectiveData.length === cached.input.length
              ? [...cached.parsed.slice(0, -1), tail.parsed]
              : [...cached.parsed, tail.parsed];
          const nextBars =
            effectiveData.length === cached.input.length
              ? [...cached.bars.slice(0, -1), tail.bar]
              : [...cached.bars, tail.bar];
          cacheRef.current = { input: effectiveData, parsed: nextParsed, bars: nextBars };
          return { parsed: nextParsed, bars: nextBars };
        }
      }
    }
    const full = toChartSeries(effectiveData);
    cacheRef.current = { input: effectiveData, parsed: full.parsed, bars: full.bars };
    return full;
  }, [effectiveData]);
  const dataPricePrecision = useMemo(() => getPricePrecision(effectiveData), [effectiveData]);
  const dataVolumePrecision = useMemo(() => getVolumePrecision(effectiveData), [effectiveData]);
  const loadOlderBars = useCallback(async () => {
    const result = await onLoadOlderBars?.();
    if (!result) return { bars: [], hasMore: false };
    return { bars: toChartSeries(result.points).bars, hasMore: result.hasMore };
  }, [onLoadOlderBars]);
  return { dataIsStale, effectiveData, parsedData, klineData, dataPricePrecision, dataVolumePrecision, loadOlderBars };
}
