import { useCallback, useEffect, useRef } from "react";

import { initializeUiPreferences } from "@/ui/lib/ui-preferences-bootstrap";
import { loadDiagnosticsSummary, type DiagnosticsSummaryResponse } from "@/ui/domains/settings/settings-client";
import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";
import { loadWatchlist } from "@/ui/domains/workspace/watchlist-client";

interface ActiveGatewaySync {
  controller: AbortController;
  sequence: number;
}

interface GatewaySyncResult {
  watchlistResult: PromiseSettledResult<MarketSymbolsResponseItem[]>;
  diagnosticsResult: PromiseSettledResult<DiagnosticsSummaryResponse>;
}

export function useGatewaySyncRequests() {
  const activeRequestRef = useRef<ActiveGatewaySync | null>(null);
  const sequenceRef = useRef(0);

  const sync = useCallback(
    async ({
      refreshDiagnostics = false,
      probeModel = false,
      replaceInFlight = false,
      refreshPreferences = false,
      onWatchlist,
    }: {
      refreshDiagnostics?: boolean;
      probeModel?: boolean;
      replaceInFlight?: boolean;
      refreshPreferences?: boolean;
      /** 自选列表一到就交付：它不等同一轮的诊断（诊断可能卡在行情探测超时上）。 */
      onWatchlist?: (items: MarketSymbolsResponseItem[]) => void;
    } = {}): Promise<GatewaySyncResult | null> => {
      const activeRequest = activeRequestRef.current;
      if (activeRequest) {
        if (!replaceInFlight) return null;
        activeRequest.controller.abort();
      }

      const controller = new AbortController();
      const sequence = ++sequenceRef.current;
      activeRequestRef.current = { controller, sequence };
      // 偏好与自选同轮读：`onWatchlist` 的消费者要能直接看到上次选中的交易对。
      // 它不跟随心跳（视图偏好没有轮询的必要），只在首次/强制同步时刷新。
      const preferencesPromise = refreshPreferences ? initializeUiPreferences() : null;
      // 自选是本地事实，诊断是远端结论；让前者等后者，界面会空等一次探测超时。
      // 但偏好必须先落地——首次选择要按上次的工作台交易对恢复。
      const watchlistPromise = loadWatchlist({ signal: controller.signal }).then(async (items) => {
        if (preferencesPromise !== null) await preferencesPromise;
        if (activeRequestRef.current?.sequence === sequence) onWatchlist?.(items);
        return items;
      });
      try {
        const [watchlistResult, diagnosticsResult] = await Promise.allSettled([
          watchlistPromise,
          loadDiagnosticsSummary(refreshDiagnostics, { signal: controller.signal, probeModel }),
        ]);
        if (preferencesPromise !== null) await preferencesPromise;
        if (activeRequestRef.current?.sequence !== sequence) {
          return null;
        }
        return { watchlistResult, diagnosticsResult };
      } finally {
        if (activeRequestRef.current?.sequence === sequence) {
          activeRequestRef.current = null;
        }
      }
    },
    [],
  );

  useEffect(
    () => () => {
      activeRequestRef.current?.controller.abort();
      activeRequestRef.current = null;
    },
    [],
  );

  return sync;
}
