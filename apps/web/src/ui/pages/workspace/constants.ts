import {
  ANALYSIS_TIMEFRAMES,
  TECHNICAL_INPUT_AUDIENCE,
  type AnalysisTimeframe,
  type TechnicalInputAudience,
  type TechnicalInputSection,
} from "@/generated/gateway-contracts";
import { currentUiLanguage } from "@/ui/lib/i18n/ui-language";
import { TIMEFRAME_LABELS } from "@/ui/lib/timeframe-labels";

const TIMEFRAME_MS_BY_ID: Record<AnalysisTimeframe, number> = {
  "15m": 15 * 60 * 1000,
  "30m": 30 * 60 * 1000,
  "1h": 60 * 60 * 1000,
  "2h": 2 * 60 * 60 * 1000,
  "4h": 4 * 60 * 60 * 1000,
  "6h": 6 * 60 * 60 * 1000,
  "8h": 8 * 60 * 60 * 1000,
  "12h": 12 * 60 * 60 * 1000,
  "1d": 24 * 60 * 60 * 1000,
  "3d": 3 * 24 * 60 * 60 * 1000,
  "1w": 7 * 24 * 60 * 60 * 1000,
};

/** 周期目录：顺序直接沿用跨端契约 `ANALYSIS_TIMEFRAMES`。 */
export const TIMEFRAME_OPTIONS: ReadonlyArray<{
  id: AnalysisTimeframe;
  label: string;
  ms: number;
}> = ANALYSIS_TIMEFRAMES.map((id) => ({
  id,
  ms: TIMEFRAME_MS_BY_ID[id],
  label: TIMEFRAME_LABELS["zh-CN"][id] ?? id,
}));

const PRIMARY_TIMEFRAME_IDS = ["15m", "30m", "1h", "4h", "1d", "1w"] as const;
const PRIMARY_TIMEFRAME_ID_SET = new Set<string>(PRIMARY_TIMEFRAME_IDS);
export const PRIMARY_TIMEFRAME_OPTIONS = TIMEFRAME_OPTIONS.filter((option) => PRIMARY_TIMEFRAME_ID_SET.has(option.id));

export function timeframeOptionLabel(id: string): string {
  return TIMEFRAME_LABELS[currentUiLanguage()][id] ?? id;
}

const TIMEFRAME_MS = new Map<string, number>(TIMEFRAME_OPTIONS.map((option) => [option.id, option.ms]));

export function timeframeMs(id: string): number {
  return TIMEFRAME_MS.get(id) ?? 0;
}

export type MarketTimeframe = AnalysisTimeframe;

type TechnicalInputFamily = "trend" | "momentum" | "volatility" | "structure" | "volume" | "pattern";

export const TECHNICAL_INPUT_ITEMS: ReadonlyArray<{
  key: string;
  section: TechnicalInputSection;
  family: TechnicalInputFamily;
  label: string;
  members: string;
}> = [
  {
    key: "price_structure",
    section: "technical_appendix",
    family: "structure",
    label: "价格与波动底座",
    members: "收盘基准价、止损标尺 ATR(14) 与 ATR%、结构状态、抗插针支撑区/阻力区",
  },
  {
    key: "multi_window_structure",
    section: "technical_appendix",
    family: "structure",
    label: "多窗口结构",
    members: "20/50/100/200 窗口区间、位置、突破状态与交替摆动链 HH/HL/LH/LL",
  },
  {
    key: "indicator_readings",
    section: "technical_appendix",
    family: "trend",
    label: "激活技术指标",
    members: "随「流派预设」四套组合或「自定义方案」自选指标与参数动态注入（支持 0 指标裸 K）",
  },
  {
    key: "divergence_readings",
    section: "technical_appendix",
    family: "momentum",
    label: "同源常规背离",
    members: "对本次激活且支持背离的振荡/量流序列按同源参数检测紧邻与就近匹配常规背离",
  },
  {
    key: "candle_signals",
    section: "market_facts",
    family: "pattern",
    label: "K 线形态",
    members: "内包/外包、长影、吞没、收近高低、十字星",
  },
];

const TECHNICAL_INPUT_FAMILY_LABELS: Record<TechnicalInputFamily, string> = {
  trend: "趋势与位置",
  momentum: "动量与背离",
  volatility: "波动与区间",
  structure: "结构与关键位",
  volume: "量价",
  pattern: "形态",
};

export const TECHNICAL_INPUT_AUDIENCE_LABELS: Record<TechnicalInputAudience, string> = {
  technical: "仅技术面",
  all: "全部角色",
};

type TechnicalInputItem = (typeof TECHNICAL_INPUT_ITEMS)[number];

export function technicalInputAudienceCounts(
  items: readonly TechnicalInputItem[] = TECHNICAL_INPUT_ITEMS,
): Record<TechnicalInputAudience, number> {
  const counts: Record<TechnicalInputAudience, number> = { technical: 0, all: 0 };
  for (const item of items) counts[TECHNICAL_INPUT_AUDIENCE[item.section]] += 1;
  return counts;
}

export function technicalInputGroupAudience(items: readonly TechnicalInputItem[]): TechnicalInputAudience | null {
  if (items.length === 0) return null;
  const counts = technicalInputAudienceCounts(items);
  if (counts.technical > 0 && counts.all > 0) return null;
  return counts.all > 0 ? "all" : "technical";
}

export function groupTechnicalInputs(
  items: readonly TechnicalInputItem[] = TECHNICAL_INPUT_ITEMS,
): Array<{ family: TechnicalInputFamily; label: string; items: TechnicalInputItem[] }> {
  const groups = new Map<TechnicalInputFamily, TechnicalInputItem[]>();
  for (const item of items) {
    groups.set(item.family, [...(groups.get(item.family) ?? []), item]);
  }
  return [...groups.entries()].map(([family, groupItems]) => ({
    family,
    label: TECHNICAL_INPUT_FAMILY_LABELS[family],
    items: groupItems,
  }));
}
