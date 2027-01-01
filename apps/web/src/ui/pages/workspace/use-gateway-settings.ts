import { useCallback, useEffect, useRef, useState } from "react";

import { logger } from "@/ui/lib/logger";
import type { OutputLanguage } from "@/generated/gateway-contracts";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";
import { loadSettings, type SettingsDataResponse } from "@/ui/domains/settings/settings-client";
import { useSettingsSnapshot } from "@/ui/domains/settings/settings-store";
import type { WorkspaceGatewayFailure } from "./workspace-controller-types";

interface UseGatewaySettingsOptions {
  /** 网关此刻够不够得着（`null` = 这一轮没有失败结论）：由「够不着」变可达时要重读设置。 */
  gatewayFailure: WorkspaceGatewayFailure | null;
}

/**
 * 设置里那几样**由网关决定、界面上改不了**的读数：输出语言、可用模型清单与能读图的模型清单。
 *
 * 订阅响应式 `settings-store`：设置页保存/重置直接推送完整快照，零重复 GET；
 * 仅在挂载首读、网关恢复可达或模型健康跃迁（`prophex:model-status-updated`）时按需拉取。
 */
export function useGatewaySettings({ gatewayFailure }: UseGatewaySettingsOptions) {
  const snapshot = useSettingsSnapshot();
  const [outputLanguage, setOutputLanguage] = useState<OutputLanguage>("zh-CN");
  const [availableModels, setAvailableModels] = useState<string[]>([]);
  const [chatVisionModels, setChatVisionModels] = useState<string[]>([]);
  const [defaultModel, setDefaultModel] = useState<string>("");
  const [settingsLoadFailed, setSettingsLoadFailed] = useState(false);
  const settingsRequestRef = useRef<AbortController | null>(null);

  const applySettings = useCallback((settings: SettingsDataResponse) => {
    setSettingsLoadFailed(false);
    setOutputLanguage(normalizeOutputLanguage(settings.system.language));
    setAvailableModels(Array.isArray(settings.model?.available_models) ? settings.model.available_models : []);
    setDefaultModel(typeof settings.chat_model?.model === "string" ? settings.chat_model.model : "");
    setChatVisionModels(
      Array.isArray(settings.capabilities?.chat_vision_models) ? settings.capabilities.chat_vision_models : [],
    );
  }, []);

  useEffect(() => {
    if (snapshot) applySettings(snapshot);
  }, [applySettings, snapshot]);

  const hydrateSettings = useCallback(
    async (force = false) => {
      settingsRequestRef.current?.abort();
      const controller = new AbortController();
      settingsRequestRef.current = controller;
      try {
        const settings = await loadSettings({ signal: controller.signal, force });
        if (controller.signal.aborted) return;
        applySettings(settings);
      } catch (error) {
        if (controller.signal.aborted) return;
        setSettingsLoadFailed(true);
        logger.warn("loadSettings failed; keeping the previously held language", {
          error: String(error),
        });
      }
    },
    [applySettings],
  );

  useEffect(() => {
    void hydrateSettings();
    return () => settingsRequestRef.current?.abort();
  }, [hydrateSettings]);

  // 兼容仅派发 `{ system }` 片段的测试或旧事件：若已携带完整快照则由 store 同步，无需重拉。
  useEffect(() => {
    const onSettingsUpdated = (event: Event) => {
      const detail = (event as CustomEvent<{ system?: SettingsDataResponse["system"]; model?: unknown } | null>).detail;
      if (detail?.system && !("model" in detail)) {
        setOutputLanguage(normalizeOutputLanguage(detail.system.language));
        void hydrateSettings(true);
      }
    };
    window.addEventListener("prophex:settings-updated", onSettingsUpdated);
    return () => window.removeEventListener("prophex:settings-updated", onSettingsUpdated);
  }, [hydrateSettings]);

  const gatewayFailureRef = useRef(gatewayFailure);
  useEffect(() => {
    const recovered = gatewayFailureRef.current !== null && gatewayFailure === null;
    gatewayFailureRef.current = gatewayFailure;
    if (recovered) void hydrateSettings(true);
  }, [gatewayFailure, hydrateSettings]);

  useEffect(() => {
    const onModelStatusUpdated = () => {
      void hydrateSettings(true);
    };
    window.addEventListener("prophex:model-status-updated", onModelStatusUpdated);
    return () => window.removeEventListener("prophex:model-status-updated", onModelStatusUpdated);
  }, [hydrateSettings]);

  return {
    outputLanguage,
    availableModels,
    chatVisionModels,
    defaultModel,
    settingsLoadFailed,
    retryLoadSettings: () => hydrateSettings(true),
  };
}
