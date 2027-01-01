import { useEffect, useState } from "react";

import { logger } from "@/ui/lib/logger";
import { GATEWAY_STATUS_EVENT, usePollScheduler } from "@/ui/lib/use-polling";
import { SYSTEM_INTERVAL_LIMITS } from "@/ui/pages/settings/constants";
import { loadSettings } from "@/ui/domains/settings/settings-client";
import { useSettingsSnapshot } from "@/ui/domains/settings/settings-store";
import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";

import type { useGatewaySyncRequests } from "./use-gateway-sync";
import { useGatewayStatusState } from "./use-gateway-status-state";
import { useGatewaySyncLoop } from "./use-gateway-sync-loop";

type SettingsSyncDetail = {
  system?: {
    gateway_sync_interval_seconds?: number;
  };
} | null;

const SYNC_INTERVAL_LIMITS = SYSTEM_INTERVAL_LIMITS.gateway_sync_interval_seconds;
const MS_PER_SECOND = 1000;

interface UseGatewayStatusControllerOptions {
  requestGatewaySync: ReturnType<typeof useGatewaySyncRequests>;
  applyWatchlistItems: (items: MarketSymbolsResponseItem[], preferredSymbol?: string) => void;
  clearFeedback: () => void;
}

export function useGatewayStatusController({
  requestGatewaySync,
  applyWatchlistItems,
  clearFeedback,
}: UseGatewayStatusControllerOptions) {
  const scheduler = usePollScheduler();
  const state = useGatewayStatusState();
  const { syncGatewayState, handleRetryGatewayConnection, retryInFlight } = useGatewaySyncLoop({
    requestGatewaySync,
    applyWatchlistItems,
    clearFeedback,
    applyDiagnosticsSummary: state.applyDiagnosticsSummary,
    applyNoDiagnosticsRound: state.applyNoDiagnosticsRound,
    markGatewayAvailable: state.markGatewayAvailable,
    resetGatewayState: state.resetGatewayState,
    setGatewayFailureReason: state.setGatewayFailureReason,
    setRuntimeAlert: state.setRuntimeAlert,
    setRuntimeAlertKind: state.setRuntimeAlertKind,
    gatewayFailureReason: state.gatewayFailureReason,
  });
  const settingsSnapshot = useSettingsSnapshot();
  const [gatewaySyncIntervalMs, setGatewaySyncIntervalMs] = useState(SYNC_INTERVAL_LIMITS.fallback * 1000);

  useEffect(() => {
    const nextIntervalSeconds = settingsSnapshot?.system?.gateway_sync_interval_seconds;
    if (typeof nextIntervalSeconds === "number") {
      setGatewaySyncIntervalMs(Math.max(SYNC_INTERVAL_LIMITS.min, nextIntervalSeconds) * MS_PER_SECOND);
    }
  }, [settingsSnapshot]);

  useEffect(() => {
    const handleSettingsUpdated = (event: Event) => {
      const detail = (event as CustomEvent<SettingsSyncDetail>).detail;
      const nextIntervalSeconds = detail?.system?.gateway_sync_interval_seconds;
      if (typeof nextIntervalSeconds === "number") {
        setGatewaySyncIntervalMs(Math.max(SYNC_INTERVAL_LIMITS.min, nextIntervalSeconds) * MS_PER_SECOND);
      }
    };

    window.addEventListener("prophex:settings-updated", handleSettingsUpdated);
    return () => {
      window.removeEventListener("prophex:settings-updated", handleSettingsUpdated);
    };
  }, []);

  useEffect(() => {
    let disposed = false;

    async function hydrate() {
      try {
        const settings = await loadSettings();
        if (!disposed) {
          const nextIntervalSeconds = settings.system.gateway_sync_interval_seconds ?? SYNC_INTERVAL_LIMITS.fallback;
          setGatewaySyncIntervalMs(Math.max(SYNC_INTERVAL_LIMITS.min, nextIntervalSeconds) * MS_PER_SECOND);
        }
      } catch (error) {
        logger.warn("load settings interval failed, using default", { error: String(error) });
        // Keep the default interval when settings are unavailable.
      }
      if (disposed) return;
      await syncGatewayState({ strictFailure: true, replaceInFlight: true, probeModel: true });
    }

    void hydrate();
    return () => {
      disposed = true;
    };
  }, [syncGatewayState]);

  useEffect(() => {
    return scheduler.scheduleInterval(
      () => {
        void syncGatewayState({ probeModel: true });
      },
      gatewaySyncIntervalMs,
      // 心跳本身是网关在线态的探测来源：离线时也必须继续，否则恢复永远等不到下一拍。
      { pauseWhenHidden: true, pauseWhenGatewayOffline: false, runOnResume: true },
    );
  }, [gatewaySyncIntervalMs, scheduler, syncGatewayState]);

  useEffect(() => {
    window.dispatchEvent(new CustomEvent(GATEWAY_STATUS_EVENT, { detail: state.gatewayConnected }));
  }, [state.gatewayConnected]);

  return {
    gatewayConnected: state.gatewayConnected,
    gatewayFailureReason: state.gatewayFailureReason,
    diagnosticsFailed: state.diagnosticsFailed,
    marketUnavailable: state.marketUnavailable,
    marketUnavailableDetail: state.marketUnavailableDetail,
    marketLiveStatus: state.marketLiveStatus,
    marketEgress: state.marketEgress,
    gatewaySyncIntervalMs,
    providerRuntimeLabel: state.providerRuntimeLabel,
    setProviderRuntimeLabel: state.setProviderRuntimeLabel,
    runtimeAlert: state.runtimeAlert,
    runtimeAlertKind: state.runtimeAlertKind,
    retryInFlight,
    markGatewayAvailable: state.markGatewayAvailable,
    resetGatewayState: state.resetGatewayState,
    applyDiagnosticsSummary: state.applyDiagnosticsSummary,
    syncGatewayState,
    handleRetryGatewayConnection,
  };
}
