import { useEffect, useRef } from "react";

import { gatewayErrorFact, keyFact } from "@/ui/lib/gateway-client";
import type { NotificationApi } from "@/ui/notifications/notification-contract";
import {
  clearModelKey,
  refreshModelModels,
  testModel,
  type ModelProbePayload,
} from "@/ui/domains/settings/settings-client";
import { candidateModelSignature, hasModelDraftChanges } from "./settings-draft-utils";
import { runtimeLabel } from "./settings-page-utils";
import type { useSettingsPageData } from "./use-settings-page-data";
import type { useSettingsDraftEditor } from "./use-settings-draft-editor";
import { emitSettingsUpdated } from "./settings-controller-utils";

type ModelActionKind = "test" | "models" | "clear";
type SettingsPageData = ReturnType<typeof useSettingsPageData>;
type SettingsDraftEditor = ReturnType<typeof useSettingsDraftEditor>;

export function useSettingsModelAction({
  data,
  editor,
  notify,
  onRuntimeSync,
}: {
  data: SettingsPageData;
  editor: SettingsDraftEditor;
  notify: NotificationApi;
  onRuntimeSync: (label: string) => void;
}) {
  const { draftKey, setDraftKey, setCandidateProbe, setBusyAction, setCorrectionNotice, setConfirmation } = editor;
  const mountedRef = useRef(true);
  const probeControllerRef = useRef<AbortController | null>(null);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      probeControllerRef.current?.abort();
      probeControllerRef.current = null;
    };
  }, []);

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
    let probeController: AbortController | null = null;
    if (kind === "test" || kind === "models") {
      probeControllerRef.current?.abort();
      probeController = new AbortController();
      probeControllerRef.current = probeController;
    }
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
            ? await testModel(probePayload, { signal: probeController?.signal })
            : await refreshModelModels(probePayload, { signal: probeController?.signal });
      if (probeController?.signal.aborted) return;
      const gatewayTruth = {
        runtime_status: response.runtime.runtime_status,
        api_key_present: response.runtime.api_key_present,
        available_models: response.runtime.available_models,
        error_message: response.runtime.error_message,
        last_checked_at: response.runtime.last_checked_at,
      };
      if (mountedRef.current) {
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
      } else if (kind === "clear") {
        onRuntimeSync(runtimeLabel(response.runtime));
        emitSettingsUpdated({ ...baseline, model: response.runtime });
      }
      if (!mountedRef.current && (kind === "test" || kind === "models")) return;
      if (response.ok === false) {
        notify.error(response.message, { key: `settings.model.${kind}`, scope: "settings" });
      } else {
        notify.success(response.message, { key: `settings.model.${kind}`, scope: "settings" });
      }
    } catch (error) {
      if (probeController?.signal.aborted || (!mountedRef.current && (kind === "test" || kind === "models"))) {
        return;
      }
      notify.error(gatewayErrorFact(error, "DeepSeek"), { key: `settings.model.${kind}`, scope: "settings" });
    } finally {
      if (probeController && probeControllerRef.current === probeController) {
        probeControllerRef.current = null;
      }
      if (mountedRef.current) setBusyAction(null);
    }
  }

  return modelAction;
}
