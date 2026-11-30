import { useEffect, useMemo, useState } from "react";

import type { SettingsSectionId } from "@/app/app-mode";
import { TRADING_PROFILE_LIMITS } from "@/ui/domains/trading-profile/trading-profile-types";
import { zhKey } from "@/ui/lib/i18n/ui-language";
import { gatewayErrorFact, keyFact, type ErrorFact } from "@/ui/lib/gateway-client";
import { useNotify } from "@/ui/notifications/notification-contract";
import {
  SYSTEM_INTERVAL_LIMITS,
  WORKFLOW_TIMEOUT_LIMITS,
  type SystemIntervalField,
  type WorkflowTimeoutField,
} from "./constants";
import {
  clearModelKey,
  exportDiagnosticsBundle,
  loadSystemLogs,
  refreshModelModels,
  resetSettings,
  saveSettings,
  testModel,
  type DeepSeekModelResponse,
  type ModelProbePayload,
  type SettingsDataResponse,
} from "./settings-client";
import {
  buildSettingsPayload,
  candidateModelSignature,
  hasEditableSettingsChanges,
  hasModelDraftChanges,
  normalizeNumericDrafts,
  normalizeRiskProfile,
  resolveModelCardPillAndProbeAt,
  type CandidateProbeRecord,
  type CorrectionNotice,
  type NumericField,
} from "./settings-draft-utils";
import { type ConfirmationAction } from "./SettingsPageModals";
import { useSettingsPageData } from "./use-settings-page-data";
import { clampInput } from "@/ui/lib/clamp-input";
import {
  getTemplates,
  languageCopy,
  resolveTemplateLanguage,
  runtimeLabel,
  type InspectorContent,
  type PromptLanguage,
} from "./settings-page-utils";

type ModelActionKind = "test" | "models" | "clear";

interface UseSettingsPageControllerOptions {
  activeSection: SettingsSectionId;
  onRuntimeSync: (label: string) => void;
}

export function useSettingsPageController({ activeSection, onRuntimeSync }: UseSettingsPageControllerOptions) {
  const [draftKey, setDraftKey] = useState("");
  const [numericDrafts, setNumericDrafts] = useState<Partial<Record<NumericField, string>>>({});
  const [candidateProbe, setCandidateProbe] = useState<CandidateProbeRecord | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<ErrorFact | null>(null);
  const [correctionNotice, setCorrectionNotice] = useState<CorrectionNotice | null>(null);
  const [activeTemplateId, setActiveTemplateId] = useState("technical");
  const [rulesOpen, setRulesOpen] = useState(false);
  const [marketDataOpen, setMarketDataOpen] = useState(false);
  const [inspector, setInspector] = useState<InspectorContent | null>(null);
  const [systemLogs, setSystemLogs] = useState<Awaited<ReturnType<typeof loadSystemLogs>> | null>(null);
  const [confirmation, setConfirmation] = useState<ConfirmationAction | null>(null);
  const notify = useNotify();
  const data = useSettingsPageData({
    activeSection,
    onError: setLoadError,
    onRuntimeSync,
  });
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

  useEffect(() => {
    // 设置真的读回来了，上一条加载失败就不再成立。
    if (data.settings) setLoadError(null);
  }, [data.settings]);

  function emitSettingsUpdated(next: SettingsDataResponse) {
    window.dispatchEvent(new CustomEvent("prophex:settings-updated", { detail: { system: next.system } }));
  }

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

  async function persistSettings(current: SettingsDataResponse) {
    const next = await saveSettings(buildSettingsPayload(normalizeRiskProfile(current), draftKey));
    data.setSettings(next);
    data.setSavedSettings(next);
    setDraftKey("");
    setNumericDrafts({});
    setCandidateProbe(null);
    onRuntimeSync(runtimeLabel(next.model));
    emitSettingsUpdated(next);
    return next;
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

  async function save() {
    if (!data.settings) return;
    setBusyAction("save");
    setCorrectionNotice(null);
    try {
      const { next, corrections } = normalizeNumericDrafts(data.settings, numericDrafts);
      data.setSettings(next);
      await persistSettings(next);
      if (corrections.length) {
        setCorrectionNotice({ kind: "fields", items: corrections });
      }
      notify.dismissByScope("settings");
      // 传 zh 键本身：视口在渲染时组装，语言切换后回执跟着换面。
      notify.success(keyFact("设置已保存。"), { key: "settings.save" });
    } catch (error) {
      notify.error(gatewayErrorFact(error, "设置"), { key: "settings.save" });
    } finally {
      setBusyAction(null);
    }
  }

  async function modelAction(kind: ModelActionKind) {
    const settings = data.settings;
    const baseline = data.savedSettings;
    if (!settings || !baseline) return;
    if (kind === "test" && !draftKey && !settings.model.api_key_present) {
      notify.error(keyFact("请先输入 DeepSeek API 密钥，再测试连接。"), {
        key: "settings.model.test",
        scope: "settings",
      });
      return;
    }
    setBusyAction(kind);
    setCorrectionNotice(null);
    try {
      const hasModelDraft = hasModelDraftChanges(settings, baseline, draftKey);
      const draftSignature = candidateModelSignature(settings.model, draftKey);
      const probePayload: ModelProbePayload | undefined = hasModelDraft
        ? {
            base_url: settings.model.base_url,
            model: settings.model.model,
            thinking_level: settings.model.thinking_level,
            ...(draftKey.trim() ? { api_key: draftKey.trim() } : {}),
          }
        : undefined;
      const response =
        kind === "clear"
          ? await clearModelKey()
          : kind === "test"
            ? await testModel(probePayload)
            : await refreshModelModels(probePayload);
      const gatewayTruth = {
        runtime_status: response.runtime.runtime_status,
        api_key_present: response.runtime.api_key_present,
        available_models: response.runtime.available_models,
        error_message: response.runtime.error_message,
        last_checked_at: response.runtime.last_checked_at,
      };
      if (kind === "clear" || !hasModelDraft) {
        data.setSettings((current) =>
          current ? { ...current, model: { ...current.model, ...gatewayTruth } } : current,
        );
        data.setSavedSettings((current) =>
          current ? { ...current, model: { ...current.model, ...gatewayTruth } } : current,
        );
        setCandidateProbe(null);
        if (kind === "clear") {
          setDraftKey("");
          setConfirmation(null);
          void data.refreshDiagnostics(false, { probeModel: true });
        } else {
          void data.refreshDiagnostics(false);
        }
        onRuntimeSync(runtimeLabel(response.runtime));
        emitSettingsUpdated({ ...baseline, model: response.runtime });
      } else {
        if (kind === "test" || (response.ok === false && response.runtime.runtime_status === "failed")) {
          setCandidateProbe({
            signature: draftSignature,
            runtime_status: response.runtime.runtime_status,
            checked_at: response.runtime.last_checked_at,
          });
        }
        // 含未保存候选参数时，只更新草稿中的可用清单与最近探测结论，不偷跑落库、不清空密钥草稿、不广播未保存语言。
        data.setSettings((current) =>
          current
            ? {
                ...current,
                model: {
                  ...current.model,
                  available_models: response.runtime.available_models,
                  error_message: response.runtime.error_message,
                  last_checked_at: response.runtime.last_checked_at,
                },
              }
            : current,
        );
      }
      if (response.ok === false) {
        notify.error(response.message, { key: `settings.model.${kind}`, scope: "settings" });
      } else {
        notify.success(response.message, { key: `settings.model.${kind}`, scope: "settings" });
      }
    } catch (error) {
      notify.error(gatewayErrorFact(error, "DeepSeek"), { key: `settings.model.${kind}`, scope: "settings" });
    } finally {
      setBusyAction(null);
    }
  }

  async function reset() {
    setBusyAction("reset");
    setCorrectionNotice(null);
    try {
      const next = await resetSettings();
      data.setSettings(next);
      data.setSavedSettings(next);
      setDraftKey("");
      setNumericDrafts({});
      setCandidateProbe(null);
      // 重置不改语言，模板 id 集合不变，activeTemplateId 依旧有效，无需重指。
      // 与 persistSettings 同一条：重置后旧探测结论作废，推持久化状态词，心跳接管。
      onRuntimeSync(runtimeLabel(next.model));
      emitSettingsUpdated(next);
      notify.success(keyFact("已恢复默认设置（界面语言不变）。"), { key: "settings.reset" });
      // 有结果才关框：失败时框留着，错误由常驻 toast 说明，用户可以直接重试。
      setConfirmation(null);
    } catch (error) {
      notify.error(gatewayErrorFact(error, "设置"), { key: "settings.reset" });
    } finally {
      setBusyAction(null);
    }
  }

  async function openLogs() {
    setBusyAction("logs");
    setCorrectionNotice(null);
    try {
      setSystemLogs(await loadSystemLogs());
      setInspector({ kind: "logs", title: zhKey("应用日志"), rows: [] });
    } catch (error) {
      notify.error(gatewayErrorFact(error, "日志"), { key: "settings.logs" });
    } finally {
      setBusyAction(null);
    }
  }

  async function exportDiagnostics() {
    setBusyAction("export");
    setCorrectionNotice(null);
    try {
      const response = await exportDiagnosticsBundle();
      notify.success(
        {
          kind: "key",
          zh: "{message}：{path}",
          params: { message: response.message, path: response.file_path },
        },
        { key: "settings.export", dismissAfterMs: 8_000 },
      );
    } catch (error) {
      notify.error(gatewayErrorFact(error, "诊断导出"), { key: "settings.export" });
    } finally {
      setBusyAction(null);
    }
  }

  // 模型下拉的清单只有一处兜底：空清单回当前模型本身；当前模型不在清单里时前插——
  // 清单与「用户选了什么」是两个独立的事实，下拉必须能同时呈现两者。
  const availableModels = (() => {
    if (!data.settings) return [];
    const { model } = data.settings;
    const base = model.available_models.length ? model.available_models : [model.model];
    return base.includes(model.model) ? base : [model.model, ...base];
  })();

  const { pill, lastProbeAt } = resolveModelCardPillAndProbeAt({
    settings: data.settings,
    savedSettings: data.savedSettings,
    draftKey,
    candidateProbe,
    diagnostics: data.diagnostics,
    diagnosticsError: data.diagnosticsError,
  });

  return {
    ...data,
    activeTemplate,
    activeTemplateId,
    availableModels,
    visionModels: data.settings?.capabilities?.chat_vision_models ?? [],
    busyAction,
    changeLanguage,
    commitDefaultRisk,
    commitNumericDraft,
    confirmation,
    copy,
    correctionNotice,
    discardChanges,
    draftKey,
    exportDiagnostics,
    hasUnsavedChanges,
    inspector,
    loadError,
    marketDataOpen,
    modelAction,
    numericDrafts,
    openMarketData: () => setMarketDataOpen(true),
    openLogs,
    patchModel,
    updateChatModel,
    pill,
    lastProbeAt,
    reset,
    rulesOpen,
    save,
    setActiveTemplateId,
    setConfirmation,
    setDefaultRisk,
    setDraftKey,
    setInspector,
    setMarketDataOpen,
    setNumericDrafts,
    setRulesOpen,
    systemLogs,
    templateLanguage,
    templates,
    updateNumericDraft: (field: NumericField, value: string) =>
      setNumericDrafts((current) => ({ ...current, [field]: value })),
  };
}
