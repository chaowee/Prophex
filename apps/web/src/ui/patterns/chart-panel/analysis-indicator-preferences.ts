import type { IndicatorMode, IndicatorPresetId } from "@/generated/gateway-contracts";
import { INDICATOR_PRESETS } from "@/generated/gateway-indicator-contracts";
import { writeUiPreference } from "@/ui/lib/ui-preferences";
import { readUiPreferenceRaw, useUiPreference } from "@/ui/lib/ui-preferences-store";

import { INDICATOR_CONFIG, type IndicatorSpecPayload } from "./chart-panel-runtime";
import type { ChartIndicatorKey } from "./chart-types";
import { validateIndicatorParams } from "./indicator-param-schema";

export const MAX_ANALYSIS_CUSTOM_INDICATORS = 16;

export interface AnalysisPresetOption {
  id: IndicatorPresetId;
  label: string;
  summary: string;
}

export const ANALYSIS_PRESET_OPTIONS: readonly AnalysisPresetOption[] = [
  {
    id: "balanced",
    label: "均衡全景",
    summary: "趋势 / VWAP / 挤压通道 / 动量 / 强度 / CVD（8 项正交组合）",
  },
  {
    id: "trend_breakout",
    label: "趋势突破",
    summary: "EMA / SuperTrend / 唐奇安 / ATR / DMI / MACD / OBV（7 项顺势组合）",
  },
  {
    id: "range_reversion",
    label: "区间回归",
    summary: "VWAP / 布林带 / RSI / StochRSI / MFI / CCI / CVD（7 项极值回归组合）",
  },
  {
    id: "orderflow_pa",
    label: "量价裸K",
    summary: "EMA(20,200) / VWAP / CVD / OBV（4 项订单流与价格行为组合）",
  },
];

export function formatAnalysisPresetLabel(preset: IndicatorPresetId | string | null | undefined): string {
  const found = ANALYSIS_PRESET_OPTIONS.find((item) => item.id === preset);
  return found?.label ?? ANALYSIS_PRESET_OPTIONS[0]!.label;
}

export function dedupeIndicatorSpecs(specs: readonly IndicatorSpecPayload[]): IndicatorSpecPayload[] {
  const seen = new Set<ChartIndicatorKey>();
  const out: IndicatorSpecPayload[] = [];
  for (const spec of specs) {
    if (seen.has(spec.type)) continue;
    seen.add(spec.type);
    out.push({ type: spec.type, params: [...spec.params] });
    if (out.length >= MAX_ANALYSIS_CUSTOM_INDICATORS) break;
  }
  return out;
}

function resolveAnalysisIndicatorMode(raw: unknown): IndicatorMode {
  return raw === "custom" ? "custom" : "preset";
}

export function readAnalysisIndicatorMode(): IndicatorMode {
  return resolveAnalysisIndicatorMode(readUiPreferenceRaw("analysis_indicator_mode"));
}

export function useAnalysisIndicatorMode(): IndicatorMode {
  return useUiPreference("analysis_indicator_mode", resolveAnalysisIndicatorMode);
}

export function writeAnalysisIndicatorMode(mode: IndicatorMode): void {
  writeUiPreference("analysis_indicator_mode", mode, { userInitiated: true });
}

function resolveAnalysisIndicatorPreset(raw: unknown): IndicatorPresetId {
  if (typeof raw === "string" && raw in INDICATOR_PRESETS) {
    return raw as IndicatorPresetId;
  }
  return "balanced";
}

export function readAnalysisIndicatorPreset(): IndicatorPresetId {
  return resolveAnalysisIndicatorPreset(readUiPreferenceRaw("analysis_indicator_preset"));
}

export function useAnalysisIndicatorPreset(): IndicatorPresetId {
  return useUiPreference("analysis_indicator_preset", resolveAnalysisIndicatorPreset);
}

export function writeAnalysisIndicatorPreset(preset: IndicatorPresetId): void {
  writeUiPreference("analysis_indicator_preset", preset, { userInitiated: true });
}

export const DEFAULT_ANALYSIS_CUSTOM_INDICATORS: readonly IndicatorSpecPayload[] = INDICATOR_PRESETS.balanced.map(
  (spec) => ({
    type: spec.type,
    params: [...spec.params],
  }),
);

function defaultAnalysisCustomIndicators(): IndicatorSpecPayload[] {
  return DEFAULT_ANALYSIS_CUSTOM_INDICATORS.map((spec) => ({
    type: spec.type,
    params: [...spec.params],
  }));
}

function parseAnalysisCustomIndicators(value: unknown): IndicatorSpecPayload[] | null {
  if (!Array.isArray(value)) return null;
  if (value.length === 0) return [];
  const parsed: IndicatorSpecPayload[] = [];
  for (const item of value) {
    if (typeof item !== "object" || item === null) continue;
    const record = item as { type?: unknown; params?: unknown };
    if (typeof record.type !== "string" || !(record.type in INDICATOR_CONFIG)) continue;
    if (!Array.isArray(record.params)) continue;
    const key = record.type as ChartIndicatorKey;
    const numbers = record.params.filter((entry): entry is number => typeof entry === "number");
    const check = validateIndicatorParams(key, numbers);
    if (!check.ok || check.params.length !== record.params.length) continue;
    parsed.push({ type: key, params: check.params });
  }
  return parsed.length > 0 ? dedupeIndicatorSpecs(parsed) : null;
}

function resolveAnalysisCustomIndicators(raw: unknown): IndicatorSpecPayload[] {
  return raw !== undefined
    ? (parseAnalysisCustomIndicators(raw) ?? defaultAnalysisCustomIndicators())
    : defaultAnalysisCustomIndicators();
}

export function readAnalysisCustomIndicators(): IndicatorSpecPayload[] {
  return resolveAnalysisCustomIndicators(readUiPreferenceRaw("analysis_custom_indicators"));
}

export function useAnalysisCustomIndicators(): IndicatorSpecPayload[] {
  return useUiPreference("analysis_custom_indicators", resolveAnalysisCustomIndicators);
}

export function writeAnalysisCustomIndicators(specs: readonly IndicatorSpecPayload[]): void {
  writeUiPreference("analysis_custom_indicators", dedupeIndicatorSpecs(specs), { userInitiated: true });
}

export function resolveEffectiveAnalysisIndicators(
  mode: IndicatorMode,
  preset: IndicatorPresetId,
  customSpecs: readonly IndicatorSpecPayload[],
): IndicatorSpecPayload[] {
  if (mode === "custom") {
    return dedupeIndicatorSpecs(customSpecs);
  }
  const presetList = INDICATOR_PRESETS[preset] ?? INDICATOR_PRESETS.balanced;
  return presetList.map((spec) => ({ type: spec.type, params: [...spec.params] }));
}
