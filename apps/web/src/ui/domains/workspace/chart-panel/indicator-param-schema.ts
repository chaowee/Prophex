import { INDICATOR_CATALOG } from "@/generated/gateway-indicator-contracts";
import { MAX_INDICATOR_PARAM, type ChartIndicatorKey } from "./chart-types";

interface IndicatorParamSpec {
  minCount: number;
  maxCount: number;
  /** 允许小数参数的下标集合（其余槽位必须为 `>= 1` 的正整数周期）。 */
  floatSlots?: ReadonlySet<number>;
  maxFloat?: number;
}

export const INDICATOR_PARAM_SPECS: Record<ChartIndicatorKey, IndicatorParamSpec> = Object.fromEntries(
  INDICATOR_CATALOG.map((entry) => [
    entry.id,
    {
      minCount: entry.min_params,
      maxCount: entry.max_params,
      ...(entry.float_slots.length > 0 ? { floatSlots: new Set<number>(entry.float_slots) } : {}),
      ...(entry.max_float !== null ? { maxFloat: entry.max_float } : {}),
    } satisfies IndicatorParamSpec,
  ]),
) as Record<ChartIndicatorKey, IndicatorParamSpec>;

type IndicatorParamValidation =
  | { ok: true; params: number[] }
  | {
      ok: false;
      reason: "empty" | "not_finite" | "wrong_count" | "non_integer_period" | "out_of_range";
      expectedCount: IndicatorParamSpec;
    };

export function validateIndicatorParams(type: ChartIndicatorKey, values: number[]): IndicatorParamValidation {
  const spec = INDICATOR_PARAM_SPECS[type];
  if (!values.every((val) => typeof val === "number" && Number.isFinite(val))) {
    return { ok: false, reason: "not_finite", expectedCount: spec };
  }
  if (values.length === 0 && spec.minCount > 0) {
    return { ok: false, reason: "empty", expectedCount: spec };
  }
  if (values.length < spec.minCount || values.length > spec.maxCount) {
    return { ok: false, reason: "wrong_count", expectedCount: spec };
  }
  for (let index = 0; index < values.length; index += 1) {
    const value = values[index]!;
    if (spec.floatSlots?.has(index)) {
      const maxFloat = spec.maxFloat ?? MAX_INDICATOR_PARAM;
      if (value <= 0 || value > maxFloat) {
        return { ok: false, reason: "out_of_range", expectedCount: spec };
      }
    } else {
      if (value < 1 || value > MAX_INDICATOR_PARAM) {
        return { ok: false, reason: "out_of_range", expectedCount: spec };
      }
      if (!Number.isInteger(value)) {
        return { ok: false, reason: "non_integer_period", expectedCount: spec };
      }
    }
  }
  return { ok: true, params: [...values] };
}

/**
 * 根据品种价格小数位为非价格序列（`series: "normal"`）指标推导副图读数精度。
 *
 * `series: "price"` 指标（`MA/EMA/SMA/BOLL/Ichimoku/SAR/BBI/SuperTrend/ATR`）由 KLineCharts 自动跟随
 * `setSymbol({ pricePrecision })`，返回 `undefined` 不重复传参；差值/动量副图比现价多给 2 位（上限 10 位）。
 */
const UNDEFINED_PRECISION_INDICATORS: ReadonlySet<ChartIndicatorKey> = new Set([
  "ma",
  "ema",
  "sma",
  "vwap",
  "boll",
  "kc",
  "dc",
  "ichimoku",
  "sar",
  "bbi",
  "superTrend",
  "atr",
  "volume",
]);

const OFFSET_PRECISION_INDICATORS: ReadonlySet<ChartIndicatorKey> = new Set(["macd", "dma", "mtm", "ao", "trix"]);

const FIXED_PRECISION_INDICATORS: ReadonlySet<ChartIndicatorKey> = new Set([
  "rsi",
  "stochRsi",
  "mfi",
  "kdj",
  "cci",
  "wr",
  "dmi",
  "bias",
  "roc",
  "psy",
  "cr",
  "brar",
  "emv",
  "vr",
  "cvd",
  "obv",
  "pvt",
]);

export function resolveIndicatorPrecision(type: ChartIndicatorKey, pricePrecision: number): number | undefined {
  if (UNDEFINED_PRECISION_INDICATORS.has(type)) return undefined;
  if (OFFSET_PRECISION_INDICATORS.has(type)) return Math.min(10, Math.max(4, pricePrecision + 2));
  if (FIXED_PRECISION_INDICATORS.has(type)) return 2;
  return undefined;
}

/** 指标目录检索词（支持英文缩写、中文习惯名与子线别名如 `ADX` -> `DMI`）。 */
export const INDICATOR_SEARCH_LABELS: Record<ChartIndicatorKey, readonly string[]> = {
  ma: ["ma", "移动平均", "均线"],
  ema: ["ema", "指数均线", "vegas", "维加斯"],
  sma: ["sma", "加权移动平均"],
  vwap: ["vwap", "成交量加权均价", "加权均价"],
  boll: ["boll", "bollinger", "布林"],
  kc: ["kc", "keltner", "肯特纳", "挤压"],
  dc: ["dc", "donchian", "唐奇安", "海龟"],
  ichimoku: ["ichimoku", "一目", "云图"],
  sar: ["sar", "抛物线", "停损转向"],
  bbi: ["bbi", "多空均线"],
  superTrend: ["supertrend", "超级趋势"],
  atr: ["atr", "真实波幅", "波动率"],
  dmi: ["dmi", "adx", "pdi", "mdi", "趋向"],
  trix: ["trix", "三重指数"],
  dma: ["dma", "平行线差"],
  rsi: ["rsi", "相对强弱"],
  stochRsi: ["stochrsi", "随机相对强弱"],
  mfi: ["mfi", "资金流量"],
  kdj: ["kdj", "随机"],
  cci: ["cci", "顺势"],
  wr: ["wr", "williams", "威廉"],
  bias: ["bias", "乖离率"],
  roc: ["roc", "变动率"],
  mtm: ["mtm", "momentum", "动量"],
  psy: ["psy", "心理线"],
  cr: ["cr", "能量"],
  brar: ["brar", "情绪", "人气意愿"],
  emv: ["emv", "简易波动"],
  ao: ["ao", "awesome", "动量震荡"],
  macd: ["macd", "dif", "dea", "异同移动平均"],
  volume: ["vol", "volume", "成交量"],
  cvd: ["cvd", "delta", "累计成交量差", "主动买卖差"],
  obv: ["obv", "能量潮"],
  vr: ["vr", "容量比率"],
  pvt: ["pvt", "价量趋势"],
};
