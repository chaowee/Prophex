import { useCallback, useEffect, useRef, useState } from "react";

import type { SettingsSectionId } from "@/ui/lib/settings-sections";
import { gatewayErrorFact, type ErrorFact } from "@/ui/lib/gateway-client";
import {
  loadDiagnosticsSummary,
  loadRuntimeStatus,
  loadSettings,
  type DiagnosticsSummaryResponse,
  type RuntimeStatusResponse,
  type SettingsDataResponse,
} from "@/ui/domains/settings/settings-client";
import { runtimeLabelFromDiagnostics } from "./settings-page-utils";

interface UseSettingsPageDataOptions {
  activeSection: SettingsSectionId;
  onError: (fact: ErrorFact) => void;
  onRuntimeSync: (label: string) => void;
}

type RequestRecord = { controller: AbortController; sequence: number };

function isCurrentRequest(request: { sequence: number }, current: RequestRecord | null) {
  return current?.sequence === request.sequence;
}

function isAbortError(error: unknown) {
  return typeof error === "object" && error !== null && (error as { name?: unknown }).name === "AbortError";
}

function abortRequest(ref: { current: RequestRecord | null }) {
  ref.current?.controller.abort();
  ref.current = null;
}

export function useSettingsPageData({ activeSection, onError, onRuntimeSync }: UseSettingsPageDataOptions) {
  const [settings, setSettings] = useState<SettingsDataResponse | null>(null);
  const [savedSettings, setSavedSettings] = useState<SettingsDataResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [diagnostics, setDiagnostics] = useState<DiagnosticsSummaryResponse | null>(null);
  // 诊断读取失败必须与"尚未加载"分开记录：卡片据此判"失败"而非永远停在"加载中"。
  const [diagnosticsError, setDiagnosticsError] = useState<ErrorFact | null>(null);
  const [refreshingDiagnostics, setRefreshingDiagnostics] = useState(false);
  const [runtimeStatus, setRuntimeStatus] = useState<RuntimeStatusResponse | null>(null);
  const [runtimeStatusLoading, setRuntimeStatusLoading] = useState(false);
  const [runtimeStatusError, setRuntimeStatusError] = useState<ErrorFact | null>(null);
  const settingsRequestRef = useRef<RequestRecord | null>(null);
  const diagnosticsRequestRef = useRef<RequestRecord | null>(null);
  const runtimeStatusRequestRef = useRef<RequestRecord | null>(null);
  const settingsSequenceRef = useRef(0);
  const diagnosticsSequenceRef = useRef(0);
  const runtimeStatusSequenceRef = useRef(0);

  const refresh = useCallback(async () => {
    abortRequest(settingsRequestRef);
    const request = {
      controller: new AbortController(),
      sequence: ++settingsSequenceRef.current,
    };
    settingsRequestRef.current = request;
    try {
      const next = await loadSettings({ signal: request.controller.signal, force: true });
      if (!isCurrentRequest(request, settingsRequestRef.current)) return;
      setSettings(next);
      setSavedSettings(next);
      // 刻意不在这里 onRuntimeSync(runtimeLabel(next.model))：那是持久化标志位的
      // 结论，会在页面加载时把侧栏来自实时探测的标签覆盖回旧值。设置动作后的
      // 标签更新由 refreshDiagnostics（真实探测）承担；**改配置的两条路例外**
      //（persistSettings / reset 推持久化状态词，见 use-settings-page-controller）——
      // 配置刚变，旧探测结论已作废，与"加载时覆盖"不是同一种情况。
    } catch (error) {
      if (
        isAbortError(error) ||
        request.controller.signal.aborted ||
        !isCurrentRequest(request, settingsRequestRef.current)
      ) {
        return;
      }
      onError(gatewayErrorFact(error, "设置"));
    } finally {
      if (isCurrentRequest(request, settingsRequestRef.current)) {
        settingsRequestRef.current = null;
        setLoading(false);
      }
    }
  }, [onError]);

  const refreshDiagnostics = useCallback(
    async (force = false, options?: { probeModel?: boolean }) => {
      abortRequest(diagnosticsRequestRef);
      const request = {
        controller: new AbortController(),
        sequence: ++diagnosticsSequenceRef.current,
      };
      diagnosticsRequestRef.current = request;
      if (force) setRefreshingDiagnostics(true);
      try {
        const next = await loadDiagnosticsSummary(force, {
          signal: request.controller.signal,
          probeModel: options?.probeModel,
        });
        if (isCurrentRequest(request, diagnosticsRequestRef.current)) {
          setDiagnostics(next);
          setDiagnosticsError(null);
          // 诊断里带模型连通性检查（真实探测），用它刷新侧栏标签——
          // 侧栏标签必须来自实时探测：发持久化 runtime_status 的结论，
          // 会把实时探测的标签覆盖回陈旧值。摘要缺该检查时不推送。
          const label = runtimeLabelFromDiagnostics(next);
          if (label) onRuntimeSync(label);
        }
      } catch (error) {
        if (
          isAbortError(error) ||
          request.controller.signal.aborted ||
          !isCurrentRequest(request, diagnosticsRequestRef.current)
        ) {
          return;
        }
        // 诊断读取失败是卡片的持久状态，只交给 `diagnosticsError`；不再同时写页面消息，
        // 否则同一句失败会在页尾和诊断卡各说一遍。
        setDiagnosticsError(gatewayErrorFact(error, "诊断"));
      } finally {
        if (isCurrentRequest(request, diagnosticsRequestRef.current)) {
          diagnosticsRequestRef.current = null;
          setRefreshingDiagnostics(false);
        }
      }
    },
    [onRuntimeSync],
  );

  const refreshRuntimeStatus = useCallback(async () => {
    abortRequest(runtimeStatusRequestRef);
    const request = {
      controller: new AbortController(),
      sequence: ++runtimeStatusSequenceRef.current,
    };
    runtimeStatusRequestRef.current = request;
    setRuntimeStatusLoading(true);
    try {
      const next = await loadRuntimeStatus({ signal: request.controller.signal });
      if (isCurrentRequest(request, runtimeStatusRequestRef.current)) {
        setRuntimeStatus(next);
        setRuntimeStatusError(null);
      }
    } catch (error) {
      if (
        isAbortError(error) ||
        request.controller.signal.aborted ||
        !isCurrentRequest(request, runtimeStatusRequestRef.current)
      ) {
        return;
      }
      setRuntimeStatusError(gatewayErrorFact(error, "运行时状态"));
    } finally {
      if (isCurrentRequest(request, runtimeStatusRequestRef.current)) {
        runtimeStatusRequestRef.current = null;
        setRuntimeStatusLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (activeSection === "models") {
      abortRequest(runtimeStatusRequestRef);
      setRuntimeStatusLoading(false);
      void refreshDiagnostics(false, { probeModel: true });
    } else if (activeSection === "diagnostics") {
      abortRequest(runtimeStatusRequestRef);
      setRuntimeStatusLoading(false);
      void refreshDiagnostics();
    } else if (activeSection === "data") {
      void refreshRuntimeStatus();
      void refreshDiagnostics(false);
    } else if (activeSection === "guide") {
      abortRequest(runtimeStatusRequestRef);
      setRuntimeStatusLoading(false);
      void refreshDiagnostics(false);
    } else {
      abortRequest(diagnosticsRequestRef);
      abortRequest(runtimeStatusRequestRef);
      setRefreshingDiagnostics(false);
      setRuntimeStatusLoading(false);
    }
  }, [activeSection, refreshDiagnostics, refreshRuntimeStatus]);

  useEffect(
    () => () => {
      abortRequest(settingsRequestRef);
      abortRequest(diagnosticsRequestRef);
      abortRequest(runtimeStatusRequestRef);
    },
    [],
  );

  return {
    diagnostics,
    diagnosticsError,
    refreshingDiagnostics,
    runtimeStatus,
    runtimeStatusError,
    runtimeStatusLoading,
    loading,
    refresh,
    refreshDiagnostics,
    refreshRuntimeStatus,
    savedSettings,
    setSavedSettings,
    setLoading,
    setSettings,
    settings,
  };
}
