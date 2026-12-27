import {
  ANALYSIS_TIMEFRAMES,
  TECHNICAL_INPUT_AUDIENCE,
  TECHNICAL_INPUT_SPECS,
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

interface TechnicalInputItem {
  key: string;
  section: TechnicalInputSection;
  family: TechnicalInputFamily;
  label: string;
  members: string;
}

export const TECHNICAL_INPUT_ITEMS: ReadonlyArray<TechnicalInputItem> = TECHNICAL_INPUT_SPECS;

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
