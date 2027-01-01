import { useEffect, useRef } from "react";

import { gatewayErrorFact, keyFact } from "@/ui/lib/gateway-client";
import { zhKey } from "@/ui/lib/i18n/ui-language";
import type { NotificationApi } from "@/ui/notifications/notification-contract";
import {
  exportDiagnosticsBundle,
  loadSystemLogs,
  resetSettings,
  saveSettings,
  type SettingsDataResponse,
} from "@/ui/domains/settings/settings-client";
import { buildSettingsPayload, normalizeNumericDrafts, normalizeRiskProfile } from "./settings-draft-utils";
import { runtimeLabel } from "./settings-page-utils";
import type { useSettingsPageData } from "./use-settings-page-data";
import type { useSettingsDraftEditor } from "./use-settings-draft-editor";

type SettingsPageData = ReturnType<typeof useSettingsPageData>;
type SettingsDraftEditor = ReturnType<typeof useSettingsDraftEditor>;

export function useSettingsPersistenceActions({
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
  const {
    draftKey,
    setDraftKey,
    numericDrafts,
    setNumericDrafts,
    setCandidateProbe,
    setBusyAction,
    setCorrectionNotice,
    setSystemLogs,
    setInspector,
    setConfirmation,
  } = editor;
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  async function persistSettings(current: SettingsDataResponse) {
    const next = await saveSettings(buildSettingsPayload(normalizeRiskProfile(current), draftKey));
    onRuntimeSync(runtimeLabel(next.model));
    if (mountedRef.current) {
      data.setSettings(next);
      data.setSavedSettings(next);
      setDraftKey("");
      setNumericDrafts({});
      setCandidateProbe(null);
    }
    return next;
  }

  async function save() {
    if (!data.settings) return;
    setBusyAction("save");
    setCorrectionNotice(null);
    try {
      const { next, corrections } = normalizeNumericDrafts(data.settings, numericDrafts);
      data.setSettings(next);
      await persistSettings(next);
      if (mountedRef.current && corrections.length) {
        setCorrectionNotice({ kind: "fields", items: corrections });
      }
      notify.dismissByScope("settings");
      // 传 zh 键本身：视口在渲染时组装，语言切换后回执跟着换面。
      notify.success(keyFact("设置已保存。"), { key: "settings.save" });
    } catch (error) {
      notify.error(gatewayErrorFact(error, "设置"), { key: "settings.save" });
    } finally {
      if (mountedRef.current) setBusyAction(null);
    }
  }

  async function reset() {
    setBusyAction("reset");
    setCorrectionNotice(null);
    try {
      const next = await resetSettings();
      // 重置不改语言，模板 id 集合不变，activeTemplateId 依旧有效，无需重指。
      // 与 persistSettings 同一条：重置后旧探测结论作废，推持久化状态词，心跳接管。
      onRuntimeSync(runtimeLabel(next.model));
      if (mountedRef.current) {
        data.setSettings(next);
        data.setSavedSettings(next);
        setDraftKey("");
        setNumericDrafts({});
        setCandidateProbe(null);
        // 有结果才关框：失败时框留着，错误由常驻 toast 说明，用户可以直接重试。
        setConfirmation(null);
      }
      notify.success(keyFact("已恢复默认设置（界面语言不变）。"), { key: "settings.reset" });
    } catch (error) {
      notify.error(gatewayErrorFact(error, "设置"), { key: "settings.reset" });
    } finally {
      if (mountedRef.current) setBusyAction(null);
    }
  }

  async function openLogs() {
    setBusyAction("logs");
    setCorrectionNotice(null);
    try {
      const logs = await loadSystemLogs();
      if (!mountedRef.current) return;
      setSystemLogs(logs);
      setInspector({ kind: "logs", title: zhKey("应用日志"), rows: [] });
    } catch (error) {
      notify.error(gatewayErrorFact(error, "日志"), { key: "settings.logs" });
    } finally {
      if (mountedRef.current) setBusyAction(null);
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
      if (mountedRef.current) setBusyAction(null);
    }
  }

  return { save, reset, openLogs, exportDiagnostics };
}
