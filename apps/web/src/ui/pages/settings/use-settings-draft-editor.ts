import { useEffect, useMemo, useState } from "react";

import type { SettingsSectionId } from "@/ui/lib/settings-sections";
import { TRADING_PROFILE_LIMITS } from "@/ui/domains/trading-profile/trading-profile-types";
import type { NotificationApi } from "@/ui/notifications/notification-contract";
import type { DeepSeekModelResponse, SettingsDataResponse } from "@/ui/domains/settings/settings-client";
import { clampInput } from "@/ui/lib/clamp-input";
import {
  SYSTEM_INTERVAL_LIMITS,
  WORKFLOW_TIMEOUT_LIMITS,
  type SystemIntervalField,
  type WorkflowTimeoutField,
} from "./constants";
import {
  hasEditableSettingsChanges,
  type CandidateProbeRecord,
  type CorrectionNotice,
  type NumericField,
} from "./settings-draft-utils";
import type { ConfirmationAction } from "./SettingsPageModals";
import {
  getTemplates,
  languageCopy,
  resolveTemplateLanguage,
  type InspectorContent,
  type PromptLanguage,
} from "./settings-page-utils";
import type { useSettingsPageData } from "./use-settings-page-data";

type SettingsPageData = ReturnType<typeof useSettingsPageData>;
type SystemLogs = Awaited<ReturnType<typeof import("@/ui/domains/settings/settings-client").loadSystemLogs>>;

export function useSettingsDraftEditor({
  data,
  notify,
  activeSection,
}: {
  data: SettingsPageData;
  notify: NotificationApi;
  activeSection: SettingsSectionId;
}) {
  const [draftKey, setDraftKey] = useState("");
  const [numericDrafts, setNumericDrafts] = useState<Partial<Record<NumericField, string>>>({});
  const [candidateProbe, setCandidateProbe] = useState<CandidateProbeRecord | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [correctionNotice, setCorrectionNotice] = useState<CorrectionNotice | null>(null);
  const [activeTemplateId, setActiveTemplateId] = useState("technical");
  const [rulesOpen, setRulesOpen] = useState(false);
  const [inspector, setInspector] = useState<InspectorContent | null>(null);
  const [systemLogs, setSystemLogs] = useState<SystemLogs | null>(null);
  const [confirmation, setConfirmation] = useState<ConfirmationAction | null>(null);

  // 页内文案与提示词分组标签跟「已保存」的语言走：草稿里改语言只是待保存的意图，
  // 保存响应回来后整页（含模板正文）一起切换——草稿态里页内一半新一半旧才是自相矛盾。
  const templateLanguage = data.savedSettings ? resolveTemplateLanguage(data.savedSettings) : "zh-CN";
  const templates = useMemo(() => (data.savedSettings ? getTemplates(data.savedSettings) : []), [data.savedSettings]);
  const activeTemplate =
    templates.find((template) => template.template_id === activeTemplateId) ?? templates[0] ?? null;
  const copy = languageCopy(templateLanguage);
  const hasUnsavedChanges = hasEditableSettingsChanges(data.settings, data.savedSettings, draftKey, numericDrafts);

  useEffect(() => {
    if (activeTemplate && activeTemplate.template_id !== activeTemplateId)
      setActiveTemplateId(activeTemplate.template_id);
  }, [activeTemplate, activeTemplateId]);

  useEffect(() => {
    // 仅在没有待保存改动时切分栏清空数值修正提示：失焦夹取并立即切走时，保留提示解释未保存变更的来历。
    if (!hasUnsavedChanges) {
      setCorrectionNotice(null);
    }
  }, [activeSection, hasUnsavedChanges]);

  useEffect(
    () => () => {
      notify.dismissByScope("settings");
    },
    [notify],
  );

  function patchModel(patch: Partial<DeepSeekModelResponse>) {
    data.setSettings((current) =>
      current
        ? {
            ...current,
            model: { ...current.model, ...patch, provider_id: "deepseek", output_format: "json" },
          }
        : current,
    );
  }

  function changeLanguage(language: PromptLanguage) {
    if (!data.settings) return;
    // 只改输出语言。角色提示词由网关代码拥有，不随这次切换在草稿里被改写。
    data.setSettings({
      ...data.settings,
      system: { ...data.settings.system, language },
    });
  }

  function setDefaultRisk(value: string) {
    if (!data.settings) return;
    data.setSettings({
      ...data.settings,
      trading_profile: { risk_per_trade_percent: value.replace(/[^\d.]/g, "") },
    });
  }

  function commitDefaultRisk() {
    if (!data.settings) return;
    const raw = data.settings.trading_profile.risk_per_trade_percent;
    const normalized = String(clampInput(raw, TRADING_PROFILE_LIMITS.risk_per_trade_percent));
    if (normalized === raw) return;
    data.setSettings({ ...data.settings, trading_profile: { risk_per_trade_percent: normalized } });
    setCorrectionNotice({ kind: "risk", value: normalized });
  }

  function commitNumericDraft(field: NumericField) {
    if (!data.settings || numericDrafts[field] === undefined) return;
    const value = numericDrafts[field];
    const limit =
      field in WORKFLOW_TIMEOUT_LIMITS
        ? WORKFLOW_TIMEOUT_LIMITS[field as WorkflowTimeoutField]
        : SYSTEM_INTERVAL_LIMITS[field as SystemIntervalField];
    const normalized = Math.round(clampInput(value, limit));
    data.setSettings(
      field in WORKFLOW_TIMEOUT_LIMITS
        ? { ...data.settings, workflow_defaults: { ...data.settings.workflow_defaults, [field]: normalized } }
        : { ...data.settings, system: { ...data.settings.system, [field]: normalized } },
    );
    setNumericDrafts((current) => {
      const remaining = { ...current };
      delete remaining[field];
      return remaining;
    });
    if (Number(value) !== normalized) {
      setCorrectionNotice({ kind: "fields", items: [{ fieldKey: limit.title, value: String(normalized) }] });
    }
  }

  /** 会话模型段：就地改草稿，随「保存」一起 PUT（chat_model 在可编辑载荷里）。 */
  function updateChatModel(patch: Partial<SettingsDataResponse["chat_model"]>) {
    if (!data.settings) return;
    data.setSettings({
      ...data.settings,
      chat_model: { ...data.settings.chat_model, ...patch },
    });
  }

  function discardChanges() {
    if (!data.savedSettings) return;
    data.setSettings(data.savedSettings);
    setDraftKey("");
    setNumericDrafts({});
    setCandidateProbe(null);
    setCorrectionNotice(null);
    notify.dismissByScope("settings");
  }

  return {
    draftKey,
    setDraftKey,
    numericDrafts,
    setNumericDrafts,
    candidateProbe,
    setCandidateProbe,
    busyAction,
    setBusyAction,
    correctionNotice,
    setCorrectionNotice,
    activeTemplateId,
    setActiveTemplateId,
    rulesOpen,
    setRulesOpen,
    inspector,
    setInspector,
    systemLogs,
    setSystemLogs,
    confirmation,
    setConfirmation,
    templateLanguage,
    templates,
    activeTemplate,
    copy,
    hasUnsavedChanges,
    patchModel,
    changeLanguage,
    setDefaultRisk,
    commitDefaultRisk,
    commitNumericDraft,
    updateChatModel,
    discardChanges,
  };
}
