import { useCallback, useEffect, useRef, useState } from "react";

import { logger } from "@/ui/lib/logger";
import type { OutputLanguage } from "@/generated/gateway-contracts";
import { normalizeOutputLanguage } from "@/ui/lib/output-language";
import { loadSettings, type SettingsDataResponse } from "@/ui/domains/settings/settings-client";
import type { WorkspaceGatewayFailure } from "./workspace-controller-types";

interface UseGatewaySettingsOptions {
  /** 网关此刻够不够得着（`null` = 这一轮没有失败结论）：由「够不着」变可达时要重读设置。 */
  gatewayFailure: WorkspaceGatewayFailure | null;
}

/**
 * 设置里那几样**由网关决定、界面上改不了**的读数：输出语言、可用模型清单与能读图的模型清单。
 *
 * 在四个时刻读：挂载、网关恢复可达、**设置刚保存**、**模型检查状态跃迁**（网关每轮
 * 心跳都真探测模型；跃迁事件说明清单/连通性的权威答案变了——DeepSeek 侧上架/下架
 * 模型、密钥失效，抽屉里的清单不再停留在本页挂载那一刻）。除这四拍外不做定时轮询。
 */
export function useGatewaySettings({ gatewayFailure }: UseGatewaySettingsOptions) {
  const [outputLanguage, setOutputLanguage] = useState<OutputLanguage>("zh-CN");
  // Chat：可用模型清单随同一次设置读取带出，会话抽屉的模型下拉用它。
  const [availableModels, setAvailableModels] = useState<string[]>([]);
  // Chat：能读图的模型清单；与模型清单同一次读取，附件入口据此决定摆不摆。
  const [chatVisionModels, setChatVisionModels] = useState<string[]>([]);
  // Chat 全局模型：新会话默认使用它，附件门也按它判断能不能读图（不再取分析模型）。
  const [defaultModel, setDefaultModel] = useState<string>("");
  const [settingsLoadFailed, setSettingsLoadFailed] = useState(false);
  // 请求带 abort：卸载后不再写状态，重读时也会把上一次还在飞的请求掐掉（否则两份回答会互相覆盖）。
  const settingsRequestRef = useRef<AbortController | null>(null);

  /** `system` 块里界面要用的读数；读取路径与"设置页刚保存完"那条事件通道共用这一份。 */
  const applySystem = useCallback((system: SettingsDataResponse["system"]) => {
    setOutputLanguage(normalizeOutputLanguage(system.language));
  }, []);

  const hydrateSettings = useCallback(async () => {
    settingsRequestRef.current?.abort();
    const controller = new AbortController();
    settingsRequestRef.current = controller;
    try {
      const settings = await loadSettings({ signal: controller.signal });
      if (controller.signal.aborted) return;
      setSettingsLoadFailed(false);
      applySystem(settings.system);
      setAvailableModels(Array.isArray(settings.model?.available_models) ? settings.model.available_models : []);
      setDefaultModel(typeof settings.chat_model?.model === "string" ? settings.chat_model.model : "");
      setChatVisionModels(
        Array.isArray(settings.capabilities?.chat_vision_models) ? settings.capabilities.chat_vision_models : [],
      );
    } catch (error) {
      if (controller.signal.aborted) return;
      setSettingsLoadFailed(true);
      // 失败时这一格**不动**输出语言：首次加载失败时它仍是初始默认值，而已经成功读过
      // 一次之后再失败，屏幕上留的是**上一次读到的值**——那不是"回到默认"，是"没改"。
      logger.warn("loadSettings failed; keeping the previously held language", {
        error: String(error),
      });
    }
  }, [applySystem]);

  useEffect(() => {
    void hydrateSettings();
    return () => settingsRequestRef.current?.abort();
  }, [hydrateSettings]);

  // 在设置页保存过的东西**立刻**生效：这条事件通道是既有的（网关状态同步间隔一直在用），
  // 这里把输出语言也接上，改完不必刷新页面；同区块另一行（网关心跳）是即时的，两行行为一致。
  useEffect(() => {
    const onSettingsUpdated = (event: Event) => {
      const system = (event as CustomEvent<{ system?: SettingsDataResponse["system"] }>).detail?.system;
      if (system) applySystem(system);
      // 模型清单与输出语言都再问一次同一件事：事件只带 `system`，其余块以网关答案为准。
      void hydrateSettings();
    };
    window.addEventListener("prophex:settings-updated", onSettingsUpdated);
    return () => window.removeEventListener("prophex:settings-updated", onSettingsUpdated);
  }, [applySystem, hydrateSettings]);

  const gatewayFailureRef = useRef(gatewayFailure);
  useEffect(() => {
    const recovered = gatewayFailureRef.current !== null && gatewayFailure === null;
    gatewayFailureRef.current = gatewayFailure;
    if (recovered) void hydrateSettings();
  }, [gatewayFailure, hydrateSettings]);

  // 模型检查状态跃迁（由网关状态控制器在诊断轮落地时派发）：清单的权威变了，重读一次。
  useEffect(() => {
    const onModelStatusUpdated = () => {
      void hydrateSettings();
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
    retryLoadSettings: hydrateSettings,
  };
}
