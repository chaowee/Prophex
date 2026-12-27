import { useEffect, useState } from "react";

import type { SettingsSectionId } from "@/ui/lib/settings-sections";
import { type ErrorFact } from "@/ui/lib/gateway-client";
import { useNotify } from "@/ui/notifications/notification-contract";
import { resolveModelCardPillAndProbeAt, type NumericField } from "./settings-draft-utils";
import { useSettingsDraftEditor } from "./use-settings-draft-editor";
import { useSettingsModelAction } from "./use-settings-model-action";
import { useSettingsPersistenceActions } from "./use-settings-persistence-actions";
import { useSettingsPageData } from "./use-settings-page-data";

interface UseSettingsPageControllerOptions {
  activeSection: SettingsSectionId;
  onRuntimeSync: (label: string) => void;
}

export function useSettingsPageController({ activeSection, onRuntimeSync }: UseSettingsPageControllerOptions) {
  const [loadError, setLoadError] = useState<ErrorFact | null>(null);
  const notify = useNotify();
  const data = useSettingsPageData({
    activeSection,
    onError: setLoadError,
    onRuntimeSync,
  });
  useEffect(() => {
    // 设置真的读回来了，上一条加载失败就不再成立。
    if (data.settings) setLoadError(null);
  }, [data.settings]);

  const editor = useSettingsDraftEditor({ data, notify, activeSection });
  const modelAction = useSettingsModelAction({ data, editor, notify, onRuntimeSync });
  const { save, reset, openLogs, exportDiagnostics } = useSettingsPersistenceActions({
    data,
    editor,
    notify,
    onRuntimeSync,
  });

  // 远端 `/models` 清单与「用户当前选了什么」是两个独立事实：不把当前模型混进清单，
  // 下拉控件各自负责把不在清单里的已选模型置顶展示，确保「未在 /models 返回」告警真实生效。
  const availableModels = data.settings?.model.available_models ?? [];

  const { pill, lastProbeAt } = resolveModelCardPillAndProbeAt({
    settings: data.settings,
    savedSettings: data.savedSettings,
    draftKey: editor.draftKey,
    candidateProbe: editor.candidateProbe,
    diagnostics: data.diagnostics,
    diagnosticsError: data.diagnosticsError,
  });

  return {
    ...data,
    activeTemplate: editor.activeTemplate,
    activeTemplateId: editor.activeTemplateId,
    availableModels,
    visionModels: data.settings?.capabilities?.chat_vision_models ?? [],
    busyAction: editor.busyAction,
    changeLanguage: editor.changeLanguage,
    commitDefaultRisk: editor.commitDefaultRisk,
    commitNumericDraft: editor.commitNumericDraft,
    confirmation: editor.confirmation,
    copy: editor.copy,
    correctionNotice: editor.correctionNotice,
    discardChanges: editor.discardChanges,
    draftKey: editor.draftKey,
    exportDiagnostics,
    hasUnsavedChanges: editor.hasUnsavedChanges,
    inspector: editor.inspector,
    loadError,
    modelAction,
    numericDrafts: editor.numericDrafts,
    openLogs,
    patchModel: editor.patchModel,
    updateChatModel: editor.updateChatModel,
    pill,
    lastProbeAt,
    reset,
    rulesOpen: editor.rulesOpen,
    save,
    setActiveTemplateId: editor.setActiveTemplateId,
    setConfirmation: editor.setConfirmation,
    setDefaultRisk: editor.setDefaultRisk,
    setDraftKey: editor.setDraftKey,
    setInspector: editor.setInspector,
    setNumericDrafts: editor.setNumericDrafts,
    setRulesOpen: editor.setRulesOpen,
    systemLogs: editor.systemLogs,
    templateLanguage: editor.templateLanguage,
    templates: editor.templates,
    updateNumericDraft: (field: NumericField, value: string) =>
      editor.setNumericDrafts((current) => ({ ...current, [field]: value })),
  };
}
