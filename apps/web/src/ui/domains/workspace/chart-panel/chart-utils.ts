import type { KLineData, Period } from "klinecharts";

import {
  ANALYSIS_TIMEFRAMES,
  TIMEFRAME_MS_BY_ID,
  type MarketDataSource,
  type OutputLanguage,
} from "@/generated/gateway-contracts";
import { currentUiLanguage, translate } from "@/ui/lib/i18n/ui-language";
import { KLINE_FETCH_FAILED_DETAIL, MARKET_UNAVAILABLE_NOTICE, PENDING_MARKET_NOTICE } from "@/ui/lib/market-notices";
import type { ChartPoint, ParsedChartPoint, ProphexKLineData } from "./chart-types";

const TIMEFRAME_TYPE_MAP: Record<string, Period["type"]> = {
  m: "minute",
  h: "hour",
  d: "day",
  w: "week",
};

export function normalizeChartPoints(points: ChartPoint[]): ParsedChartPoint[] {
  const byTimestamp = new Map<number, ParsedChartPoint>();
  for (const point of points) {
    const rawTakerBuy =
      point.taker_buy_base_volume !== undefined && point.taker_buy_base_volume !== null
        ? Number(point.taker_buy_base_volume)
        : Number.NaN;
    const takerBuyVolume = Number.isFinite(rawTakerBuy) ? rawTakerBuy : undefined;
    const normalized: ParsedChartPoint = {
      ts: point.ts,
      time: Date.parse(point.ts),
      open: Number(point.open),
      high: Number(point.high),
      low: Number(point.low),
      close: Number(point.close),
      volume: Number(point.volume),
      ...(takerBuyVolume !== undefined ? { takerBuyVolume } : {}),
    };
    const ohlc = [normalized.open, normalized.high, normalized.low, normalized.close];
    if (Number.isFinite(normalized.time) && ohlc.every(Number.isFinite)) {
      byTimestamp.set(normalized.time, normalized);
    }
  }
  return [...byTimestamp.values()].sort((left, right) => left.time - right.time);
}

/**
 * 一次规范化，产出两份：`parsed`（图表内部用）与 `bars`（klinecharts 用）。
 *
 * `ChartPanel` 每次数据变更都要这两份——分两次调用会把同一份数组的 Map + 全量 sort 算两遍，
 * 而"每次变更"包括每根实时 K 线。合成一个入口，重复的那一遍就没有地方发生。
 */
export function toChartSeries(points: ChartPoint[]): { parsed: ParsedChartPoint[]; bars: ProphexKLineData[] } {
  const parsed = normalizeChartPoints(points);
  return {
    parsed,
    bars: parsed.map((point) => ({
      timestamp: point.time,
      open: point.open,
      high: point.high,
      low: point.low,
      close: point.close,
      volume: point.volume,
      ...(point.takerBuyVolume !== undefined ? { takerBuyVolume: point.takerBuyVolume } : {}),
    })),
  };
}

/**
 * 价格精度只看**最后 200 根**：它是这个交易对的属性，不是这一屏的属性。
 * 全量扫（`flatMap` + 每根四次 `split`）在长窗口上是纯浪费，而最后 200 根足以定出精度。
 */
const PRICE_PRECISION_SAMPLE = 200;

/**
 * 一个价要印几位小数——**只有这一份实现**。
 *
 * 从前两处各写一遍，而且读的**类型**不同：价格轴读的是网关原样给的字符串（`"0.00000012"` → 8 位），
 * 图层标签读的是换算后的**数字**（`String(1.2e-7)` 是 `"1.2e-7"`，按小数点切不出小数位 ⇒ 回落成 2 位），
 * 于是同一屏上轴印 8 位、斐波那契标签印 `0.00`。所以入参是"字符串或数字"，而**两者都按同一把尺子量**：
 * 科学计数法按 `小数位数 + 指数绝对值` 还原（`1.2e-7` → 1 + 7 = 8 位，与字符串那条路逐位相）。
 * 上下限 2..10：低于 2 位会让常规合约的读数变粗，高于 10 位只会把浮点噪声印出来。
 */
export function priceDecimalsOf(value: number | string | undefined): number {
  if (value === undefined) return 2;
  const text = String(value).trim();
  // 不是数（空串、`"n/a"`）就按最保守的 2 位——读数不许因为一个坏值变成 `NaN`。
  if (!/^-?\d/.test(text)) return 2;
  const [mantissa = "", exponent] = text.split(/[eE]/);
  const fraction = mantissa.split(".")[1]?.length ?? 0;
  const expNumber = exponent === undefined ? 0 : Number(exponent);
  const decimals = Number.isFinite(expNumber) ? Math.max(0, fraction - expNumber) : fraction;
  return Math.min(Math.max(decimals, 2), 10);
}

export function getPricePrecision(points: ChartPoint[]): number {
  const start = Math.max(0, points.length - PRICE_PRECISION_SAMPLE);
  let maximum = 2;
  for (let i = start; i < points.length; i += 1) {
    const point = points[i]!;
    const d1 = priceDecimalsOf(point.open);
    if (d1 > maximum) maximum = d1;
    const d2 = priceDecimalsOf(point.high);
    if (d2 > maximum) maximum = d2;
    const d3 = priceDecimalsOf(point.low);
    if (d3 > maximum) maximum = d3;
    const d4 = priceDecimalsOf(point.close);
    if (d4 > maximum) maximum = d4;
    if (maximum === 10) return 10;
  }
  return maximum;
}

export function volumePrecisionFromMedian(median: number): number {
  if (median >= 1_000) return 0;
  if (median >= 10) return 2;
  if (median >= 1) return 3;
  return 4;
}

export function computeVolumeMedian(points: ChartPoint[]): number | null {
  if (points.length === 0) return null;
  const start = Math.max(0, points.length - PRICE_PRECISION_SAMPLE);
  const positives: number[] = [];
  for (let i = start; i < points.length; i += 1) {
    const volume = Number(points[i]!.volume);
    if (Number.isFinite(volume) && volume > 0) positives.push(volume);
  }
  if (positives.length === 0) return null;
  positives.sort((left, right) => left - right);
  return positives[positives.length >> 1]!;
}

/** 按近 200 根非零成交量中位数量级自适应成交量小数位（0..4），避免清淡分钟线截成 `0.00` 或大额币种带冗余尾数。 */
export function getVolumePrecision(points: ChartPoint[]): number {
  const median = computeVolumeMedian(points);
  return median === null ? 2 : volumePrecisionFromMedian(median);
}

interface BarPrecisionCacheEntry {
  length: number;
  firstTs: number;
  lastTs: number;
  lastOpen: number;
  lastHigh: number;
  lastLow: number;
  lastClose: number;
  precision: number;
}

const barPrecisionCache = new WeakMap<KLineData[], BarPrecisionCacheEntry>();

/**
 * 图层标签的档位价小数位：**品种精度**，不是锚点自己的小数位。
 *
 * 锚点价格是像素反算的全精度浮点，按它定小数位会把浮点噪声（`125875.1664423383`）原样印上画布。
 * 这里读画布当前数据（同一把尺：`priceDecimalsOf`）；数据拿不到时回落 2 位——
 * 回落只是"不知道就说不知道"，不猜一个精度出来。
 */
export function dataPricePrecision(bars: KLineData[] | undefined | null): number {
  if (!bars || bars.length === 0) return 2;
  const len = bars.length;
  const first = bars[0]!;
  const last = bars[len - 1]!;
  const cached = barPrecisionCache.get(bars);
  if (
    cached &&
    cached.length === len &&
    cached.firstTs === first.timestamp &&
    cached.lastTs === last.timestamp &&
    cached.lastOpen === last.open &&
    cached.lastHigh === last.high &&
    cached.lastLow === last.low &&
    cached.lastClose === last.close
  ) {
    return cached.precision;
  }
  const start = Math.max(0, len - PRICE_PRECISION_SAMPLE);
  let maximum = 2;
  for (let i = start; i < len; i += 1) {
    const bar = bars[i]!;
    if (Number.isFinite(bar.open)) {
      const d = priceDecimalsOf(bar.open);
      if (d > maximum) maximum = d;
    }
    if (Number.isFinite(bar.high)) {
      const d = priceDecimalsOf(bar.high);
      if (d > maximum) maximum = d;
    }
    if (Number.isFinite(bar.low)) {
      const d = priceDecimalsOf(bar.low);
      if (d > maximum) maximum = d;
    }
    if (Number.isFinite(bar.close)) {
      const d = priceDecimalsOf(bar.close);
      if (d > maximum) maximum = d;
    }
    if (maximum === 10) break;
  }
  barPrecisionCache.set(bars, {
    length: len,
    firstTs: first.timestamp,
    lastTs: last.timestamp,
    lastOpen: last.open,
    lastHigh: last.high,
    lastLow: last.low,
    lastClose: last.close,
    precision: maximum,
  });
  return maximum;
}

const groupedPriceFormatters = new Map<number, Intl.NumberFormat>();

/** 千分位 + 固定小数位的价格写法（与图例那侧同用 `en-US` 分组）。 */
export function formatGroupedPrice(value: number, decimals: number): string {
  let formatter = groupedPriceFormatters.get(decimals);
  if (!formatter) {
    formatter = new Intl.NumberFormat("en-US", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
    groupedPriceFormatters.set(decimals, formatter);
  }
  return formatter.format(value);
}

/**
 * 两根锚点之间的 K 线根数（与后端 `Bars.index_for` 同口径）：
 * - 落在已加载窗口 `[firstTs, lastTs]` 内时用 `bisect_right - 1` 定位包含它的那根 K 线，支持跨周期锚点；
 * - 晚于末根开盘时刻时按相邻周期步距线性外推未来根数；早于首根时返回 null（缺前置数据不猜）。
 */
export function countBarsBetween(bars: KLineData[], from: number, to: number): number | null {
  if (!bars.length || !Number.isFinite(from) || !Number.isFinite(to)) return null;
  const firstTs = bars[0]!.timestamp;
  const lastIdx = bars.length - 1;
  const lastTs = bars[lastIdx]!.timestamp;
  const inferredStep = bars.length >= 2 ? bars[lastIdx]!.timestamp - bars[lastIdx - 1]!.timestamp : 0;

  const indexOf = (timestamp: number): number | null => {
    if (timestamp < firstTs) return null;
    if (timestamp > lastTs) {
      if (!(inferredStep > 0)) return null;
      return lastIdx + Math.floor((timestamp - lastTs) / inferredStep);
    }
    let lo = 0;
    let hi = bars.length;
    while (lo < hi) {
      const mid = (lo + hi) >>> 1;
      if (bars[mid]!.timestamp <= timestamp) lo = mid + 1;
      else hi = mid;
    }
    return lo - 1;
  };
  const first = indexOf(from);
  const last = indexOf(to);
  return first === null || last === null ? null : Math.abs(last - first);
}

/** 时长的人话写法：落到能 ≥1 的最大单位，不写「0 天」。 */
export function formatDuration(milliseconds: number, language: OutputLanguage = currentUiLanguage()): string {
  const absolute = Math.abs(milliseconds);
  const minutes = Math.floor(absolute / 60_000);
  if (minutes < 1) {
    return translate("{seconds} 秒", language, { seconds: Math.round(absolute / 1000) });
  }
  if (minutes < 60) return translate("{minutes} 分", language, { minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return translate("{hours} 小时", language, { hours });
  return translate("{days} 天", language, { days: Math.floor(hours / 24) });
}

export function toKLinePeriod(timeframe: string): Period {
  const match = /^(\d+)(m|h|d|w)$/.exec(timeframe);
  // **认不出就当场抛**：从前这里兜底成"周"，于是加一档新周期（例如 `1M`）时界面按钮写着
  // 「1月」而图上画的是周线——没有任何地方说得出这件事。周期是类型化的一小撮，认不出说明映射表漏了。
  if (!match) throw new Error(`unsupported timeframe for the chart: ${timeframe}`);
  const span = Number(match[1]);
  const unit = match[2] as keyof typeof TIMEFRAME_TYPE_MAP;
  const type = TIMEFRAME_TYPE_MAP[unit];
  if (type === undefined) throw new Error(`unsupported timeframe unit: ${unit}`);
  return { type, span };
}

/**
 * 一个周期有多少毫秒；认不出回 `null`（调用方各自决定怎么办，见复制图层的偏移）。
 *
 * 与 `toKLinePeriod` 同一套后缀解析，但那一个失败要抛（周期不认识是编码错误），这一个失败可以
 * 退到"一格"的保守近似——**两份意图不同的失败策略，共用同一份语法**。
 */
export function parseTimeframeMs(timeframe: string): number | null {
  const known = (TIMEFRAME_MS_BY_ID as Record<string, number | undefined>)[timeframe];
  if (typeof known === "number" && known > 0) return known;
  const match = /^(\d+)(m|h|d|w)$/.exec(timeframe);
  if (!match) return null;
  const unitMs = { m: 60_000, h: 3_600_000, d: 86_400_000, w: 604_800_000 }[match[2] as "m" | "h" | "d" | "w"];
  const span = Number(match[1]);
  return span > 0 ? span * unitMs : null;
}

export type ChartStatusTone = "accent" | "muted" | "warning" | "error";

export function getStatusTone(
  source: MarketDataSource | undefined,
  available: boolean,
  populated: boolean,
): ChartStatusTone {
  // cached 必须先判：它的 market_available 是 false（live 源不可用），但快照本身
  // 是"降级仍可用"，应当是 warning 而不是 error。
  if (source === "cached") {
    return "warning";
  }
  if (!available || source === "unavailable") {
    return "error";
  }
  return populated ? "accent" : "muted";
}

type ChartEmptyState = { detail: string | null; title: string; tone: string };

/**
 * 画布右上角那颗状态徽章的**措辞与语气**，一起给。
 *
 * 判据是**载荷自报优先**——与 `market-freshness.ts` 那行常驻读数同一条：`cached` 说的是"这一屏
 * 是快照"，它压过任何连接状态；连接状态只在数据是 live 且流没陈旧时才轮到说话。两处必须同源，
 * 否则会出现"文字说实时、语气说警告"，或者"徽章说实时、同一屏顶部说最近快照"。
 */
export function resolveChartModeBadge(input: {
  /** 流状态那一档的措辞；只在数据是 live 且流没陈旧时才轮到它说话。 */
  streamStatusLabel: string | null;
  streamIsStale: boolean;
  streamDelaySeconds: number;
  isLoading: boolean;
  dataSource: MarketDataSource | undefined;
  marketAvailable: boolean | null;
  hasData: boolean;
  /** 外层已渲染常驻市场状态读数（如 `WorkspaceMarketToolbar`）时，画布内只保留实时流静默这一类瞬态感知。 */
  suppressPersistentSourceBadge?: boolean;
  language?: OutputLanguage;
}): { label: string; tone: ChartStatusTone } {
  const {
    streamStatusLabel,
    streamIsStale,
    streamDelaySeconds,
    isLoading,
    dataSource,
    marketAvailable,
    hasData,
    suppressPersistentSourceBadge = false,
    language = currentUiLanguage(),
  } = input;
  if (suppressPersistentSourceBadge) {
    if (dataSource !== "cached" && streamIsStale) {
      return {
        label: translate("已 {seconds}s 没收到新推送", language, { seconds: streamDelaySeconds }),
        tone: "warning",
      };
    }
    return { label: translate(streamStatusLabel ?? "实时流", language), tone: "accent" };
  }
  if (dataSource === "cached") return { label: translate("快照", language), tone: "warning" };
  if (streamIsStale) {
    // 这一句与"可不可用"无关，它是**量到的事实**（多久没收到本交易对本周期的推送）：冷门对子没人
    // 成交、或整段行情安静，都会得到同一个数，而流本身可能好着。所以它只报量到的事实、不替原因
    // 下结论（§2「布局不编码原因」），也排在上面那两档可用性**之前**——量到的事实不受可用性结论遮挡。
    return {
      label: translate("已 {seconds}s 没收到新推送", language, { seconds: streamDelaySeconds }),
      tone: "warning",
    };
  }
  if (marketAvailable === null) return { label: translate("连接中", language), tone: "muted" };
  if (!marketAvailable) return { label: translate("行情不可用", language), tone: "error" };
  return {
    label: translate(streamStatusLabel ?? "实时流", language),
    tone: isLoading ? "muted" : getStatusTone(dataSource, marketAvailable, hasData),
  };
}

/**
 * 空态四态构建：行情源待确认 / 加载中 / 无数据 / 行情不可用；有数据时返回 null。
 *
 * 顺序是有意的：`marketAvailable === null`（还没有任何结论）必须排在"加载中"之前。
 * 首次进入时诊断探测与图表请求都还在飞，此时说「正在加载图表」是在承诺一张图，
 * 而它们可能双双超时——实机上就是"先看到满屏骨架和刻度，几秒后整块被撤掉换成离线卡"。
 * 未知就如实说未知，等有结论再改口（`dataIsStale` 是周期切换的 1 帧错标，不是数据陈旧）。
 * 注意这条分支仍会命中：工作台在首帧用等待卡接管，但"诊断没结论 + 也没取到载荷 +
 * 请求已结束"时面板会渲染而可用性未知，那时这句话是准确的。
 */
export function buildEmptyState(options: {
  dataIsStale: boolean;
  dataSource?: MarketDataSource;
  isLoading: boolean;
  /** 这一次取 K 线的请求失败了（"没取到"与"该周期确实没有行情"是两件事，不许同形）。 */
  loadFailed?: boolean;
  marketAvailable: boolean | null;
  parsedCount: number;
  resolvedTimeframeLabel: string;
  statusMessage: string | null;
  language?: OutputLanguage;
}): ChartEmptyState | null {
  const language = options.language ?? currentUiLanguage();
  if (options.parsedCount > 0) return null;
  if (options.marketAvailable === null) {
    return {
      title: translate(PENDING_MARKET_NOTICE.title, language),
      detail: null,
      tone: "muted",
    };
  }
  if (options.isLoading || options.dataIsStale) {
    return {
      title: translate("正在加载图表", language),
      detail: translate("{timeframe} K 线。", language, {
        timeframe: options.resolvedTimeframeLabel,
      }),
      tone: "muted",
    };
  }
  // 有一条失败原因可说时，就别用"暂无数据"那句冒充结论：窗口是空的**因为这次没取到**，
  // 不是因为该周期没有行情。判据用独立旗标而不是"statusMessage 非空"——那句话也可能是后端随快照
  // 一起发来的正常状态串（例如"实时行情连接正常。"），拿它当失败就会把空图说成读不到。
  if (options.loadFailed) {
    return {
      title: translate("这次没读到 K 线", language),
      detail: translate(options.statusMessage ?? KLINE_FETCH_FAILED_DETAIL, language),
      tone: "error",
    };
  }
  return {
    title: translate(options.marketAvailable ? "暂无 K 线数据" : MARKET_UNAVAILABLE_NOTICE.title, language),
    detail:
      options.statusMessage !== null
        ? translate(options.statusMessage, language)
        : translate(
            options.marketAvailable ? "当前周期还没有可展示的行情。" : MARKET_UNAVAILABLE_NOTICE.detail,
            language,
          ),
    tone: getStatusTone(options.dataSource, options.marketAvailable, false),
  };
}

export function timeframesAtOrBelow(timeframe: string): string[] {
  const currentMs = parseTimeframeMs(timeframe);
  if (currentMs === null) return [timeframe];
  return ANALYSIS_TIMEFRAMES.filter((candidate) => {
    const ms = parseTimeframeMs(candidate);
    return ms !== null && ms <= currentMs;
  });
}
