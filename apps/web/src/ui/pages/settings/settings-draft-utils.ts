import { TRADING_PROFILE_LIMITS } from "@/ui/domains/trading-profile/trading-profile-types";
import { clampInput } from "@/ui/lib/clamp-input";
import { currentUiLanguage, joinList } from "@/ui/lib/i18n/ui-language";

import {
  SYSTEM_INTERVAL_LIMITS,
  WORKFLOW_TIMEOUT_LIMITS,
  type SystemIntervalField,
  type WorkflowTimeoutField,
} from "./constants";
import type {
  DeepSeekModelResponse,
  DiagnosticsSummaryResponse,
  SettingsDataResponse,
  SettingsUpdatePayload,
} from "@/ui/domains/settings/settings-client";
import { diagnosticsModelCheck, modelPillFromCheck, modelProbeTimestamp, runtimePill } from "./settings-page-utils";

export type NumericField = WorkflowTimeoutField | SystemIntervalField;

export interface CandidateProbeRecord {
  signature: string;
  runtime_status: DeepSeekModelResponse["runtime_status"];
  checked_at: string | null;
}

/** 数值纠正通知存事实（哪个字段、修成了什么），句子在渲染时按当前界面语言组装。 */
export type CorrectionNotice =
  | { kind: "risk"; value: string }
  | { kind: "fields"; items: Array<{ fieldKey: string; value: string }> };

export function formatCorrectionNotice(
  notice: CorrectionNotice,
  translate: (zh: string, params?: Record<string, string | number>) => string,
): string {
  if (notice.kind === "risk") {
    return translate("默认单笔风险已修正到 {value}%。", { value: notice.value });
  }
  const items = notice.items.map((item) =>
    translate("{field}已修正到 {value}", { field: translate(item.fieldKey), value: item.value }),
  );
  return translate("{list}。", { list: joinList(currentUiLanguage(), items) });
}

export function normalizeRiskProfile(current: SettingsDataResponse): SettingsDataResponse {
  const raw = current.trading_profile.risk_per_trade_percent;
  const normalized = String(clampInput(raw, TRADING_PROFILE_LIMITS.risk_per_trade_percent));
  return normalized === raw ? current : { ...current, trading_profile: { risk_per_trade_percent: normalized } };
}

export function normalizeNumericDrafts(
  current: SettingsDataResponse,
  numericDrafts: Partial<Record<NumericField, string>>,
) {
  let next = current;
  const corrections: Array<{ fieldKey: string; value: string }> = [];
  for (const [field, value] of Object.entries(numericDrafts) as Array<[NumericField, string]>) {
    const limit =
      field in WORKFLOW_TIMEOUT_LIMITS
        ? WORKFLOW_TIMEOUT_LIMITS[field as WorkflowTimeoutField]
        : SYSTEM_INTERVAL_LIMITS[field as SystemIntervalField];
    const normalized = Math.round(clampInput(value, limit));
    if (Number(value) !== normalized) {
      corrections.push({ fieldKey: limit.title, value: String(normalized) });
    }
    next =
      field in WORKFLOW_TIMEOUT_LIMITS
        ? { ...next, workflow_defaults: { ...next.workflow_defaults, [field]: normalized } }
        : { ...next, system: { ...next.system, [field]: normalized } };
  }
  return { next, corrections };
}

export function buildSettingsPayload(current: SettingsDataResponse, draftKey: string): SettingsUpdatePayload {
  const { prompt_templates: _ignoredTemplates, capabilities: _ignoredCapabilities, ...editable } = current;
  void _ignoredTemplates;
  void _ignoredCapabilities;
  return {
    ...editable,
    model: {
      ...current.model,
      api_key: draftKey || current.model.api_key,
      api_key_present: Boolean(draftKey || current.model.api_key_present),
      provider_id: "deepseek",
      output_format: "json",
    },
  };
}

function editablePayloadComparable(payload: SettingsUpdatePayload) {
  return {
    model: {
      model: payload.model.model,
      base_url: payload.model.base_url,
      thinking_level: payload.model.thinking_level,
    },
    chat_model: payload.chat_model,
    system: payload.system,
    workflow_defaults: payload.workflow_defaults,
    trading_profile: payload.trading_profile,
  };
}

export function hasEditableSettingsChanges(
  settings: SettingsDataResponse | null,
  savedSettings: SettingsDataResponse | null,
  draftKey: string,
  numericDrafts: Partial<Record<NumericField, string>>,
): boolean {
  if (draftKey.trim()) return true;
  if (!settings || !savedSettings) return false;
  for (const [field, raw] of Object.entries(numericDrafts) as Array<[NumericField, string | undefined]>) {
    if (raw === undefined) continue;
    const savedValue =
      field in WORKFLOW_TIMEOUT_LIMITS
        ? savedSettings.workflow_defaults[field as WorkflowTimeoutField]
        : savedSettings.system[field as SystemIntervalField];
    if (raw.trim() !== String(savedValue)) return true;
  }
  return (
    JSON.stringify(editablePayloadComparable(buildSettingsPayload(settings, ""))) !==
    JSON.stringify(editablePayloadComparable(buildSettingsPayload(savedSettings, "")))
  );
}

export function candidateModelSignature(
  model: Pick<DeepSeekModelResponse, "base_url" | "model" | "thinking_level">,
  draftKey: string,
): string {
  return JSON.stringify([
    model.base_url.trim().replace(/\/+$/, ""),
    model.model,
    model.thinking_level,
    draftKey.trim(),
  ]);
}

export function hasModelDraftChanges(
  settings: SettingsDataResponse | null,
  savedSettings: SettingsDataResponse | null,
  draftKey: string,
): boolean {
  if (!settings || !savedSettings) return false;
  return (
    Boolean(draftKey.trim()) ||
    settings.model.base_url !== savedSettings.model.base_url ||
    settings.model.model !== savedSettings.model.model ||
    settings.model.thinking_level !== savedSettings.model.thinking_level
  );
}

export function resolveModelCardPillAndProbeAt({
  settings,
  savedSettings,
  draftKey,
  candidateProbe,
  diagnostics,
  diagnosticsError,
}: {
  settings: SettingsDataResponse | null;
  savedSettings: SettingsDataResponse | null;
  draftKey: string;
  candidateProbe: CandidateProbeRecord | null;
  diagnostics: DiagnosticsSummaryResponse | null;
  diagnosticsError: unknown;
}) {
  if (!settings) {
    return { pill: null, lastProbeAt: null };
  }
  if (hasModelDraftChanges(settings, savedSettings, draftKey)) {
    const signature = candidateModelSignature(settings.model, draftKey);
    const baseUrlChanged =
      savedSettings !== null &&
      settings.model.base_url.trim().replace(/\/+$/, "") !== savedSettings.model.base_url.trim().replace(/\/+$/, "");
    const candidateHasKey = Boolean(draftKey.trim()) || (!baseUrlChanged && settings.model.api_key_present);
    if (candidateProbe && candidateProbe.signature === signature) {
      return {
        pill: runtimePill({
          ...settings.model,
          runtime_status: candidateProbe.runtime_status,
          api_key_present: candidateHasKey,
        }),
        lastProbeAt: candidateProbe.checked_at,
      };
    }
    return {
      pill: runtimePill({
        ...settings.model,
        runtime_status: "pending",
        api_key_present: candidateHasKey,
      }),
      lastProbeAt: null,
    };
  }
  return {
    pill:
      modelPillFromCheck(diagnosticsError ? null : diagnosticsModelCheck(diagnostics)) ?? runtimePill(settings.model),
    lastProbeAt: modelProbeTimestamp(diagnostics, settings.model.last_checked_at),
  };
}
