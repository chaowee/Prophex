import { useCallback, useState, type Dispatch, type SetStateAction } from "react";

import { logger } from "@/ui/lib/logger";
import { uiPreferencesLoadState } from "@/ui/lib/ui-preferences-store";
import { reconnectUpstreams } from "@/ui/lib/network-client";
import type { DiagnosticsSummaryResponse } from "@/ui/domains/settings/settings-client";
import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";

/**
 * 请求被拒时区分"鉴权失败"与"够不着"。
 *
 * 客户端在 401/403 上会抛 `kind: "auth"` 的 `GatewayRequestError`；本地 token 不匹配
 * （例如独立开发模式未配置与网关一致的 token）就属于这一类。两者混成"网关离线"
 * 一种显示，会把排查方向误导到网络上。
 */
function rejectionReasonOf(results: Array<PromiseSettledResult<unknown>>): "auth" | "unreachable" {
  return results.some(
    (result) =>
      result.status === "rejected" && (result.reason as { kind?: string } | null | undefined)?.kind === "auth",
  )
    ? "auth"
    : "unreachable";
}

export function useGatewaySyncLoop({
  requestGatewaySync,
  applyWatchlistItems,
  clearFeedback,
  applyDiagnosticsSummary,
  applyNoDiagnosticsRound,
  markGatewayAvailable,
  resetGatewayState,
  setGatewayFailureReason,
  setRuntimeAlert,
  setRuntimeAlertKind,
  gatewayFailureReason,
}: {
  requestGatewaySync: ReturnType<typeof import("./use-gateway-sync").useGatewaySyncRequests>;
  applyWatchlistItems: (items: MarketSymbolsResponseItem[], preferredSymbol?: string) => void;
  clearFeedback: () => void;
  applyDiagnosticsSummary: (summary: DiagnosticsSummaryResponse) => void;
  applyNoDiagnosticsRound: () => void;
  markGatewayAvailable: () => void;
  resetGatewayState: () => void;
  setGatewayFailureReason: Dispatch<SetStateAction<"auth" | "unreachable" | null>>;
  setRuntimeAlert: Dispatch<SetStateAction<string | null>>;
  setRuntimeAlertKind: Dispatch<SetStateAction<string | null>>;
  gatewayFailureReason: "auth" | "unreachable" | null;
}) {
  // 「重试连接」在飞：页面级卡与工作台卡读同一个值，两处按钮因此同步进入"正在重试"。
  const [retryInFlight, setRetryInFlight] = useState(false);

  /**
   * 一轮同步的落地：两路结果各自应用，诊断没答上来就回到"未知"，任一成功即视为网关可达。
   *
   * 强制路径与心跳路径的差别只在请求参数；结果落地必须同一套，否则两条路会各自漂移
   * （"两个都失败"的复位这类边角总会在其中一条路上漏掉）。
   */
  const applySyncResults = useCallback(
    (
      watchlistResult: PromiseSettledResult<MarketSymbolsResponseItem[]>,
      diagnosticsResult: PromiseSettledResult<DiagnosticsSummaryResponse>,
    ) => {
      // 自选列表在 `onWatchlist` 里一到就交付过了，这里不再重复落一次：诊断可能晚到几十秒，
      // 晚到那份自选会把用户在这段时间里做的增删/排序覆盖回旧状态。
      if (diagnosticsResult.status === "fulfilled") {
        applyDiagnosticsSummary(diagnosticsResult.value);
      } else {
        // 本轮没拿到诊断结论 ⇒ 行情可用性与模型标签一起回到未知，不能沿用上一轮的结论。
        applyNoDiagnosticsRound();
      }
      if (watchlistResult.status === "fulfilled" || diagnosticsResult.status === "fulfilled") {
        markGatewayAvailable();
      }
    },
    [applyDiagnosticsSummary, applyNoDiagnosticsRound, markGatewayAvailable],
  );

  const handleWatchlistArrived = useCallback(
    (items: MarketSymbolsResponseItem[]) => {
      applyWatchlistItems(items);
      // 列表请求已经成功穿过网关：网关可达这件事不必再等诊断（诊断可能卡在探测超时上）。
      markGatewayAvailable();
    },
    [applyWatchlistItems, markGatewayAvailable],
  );

  const syncGatewayState = useCallback(
    async ({
      strictFailure = false,
      replaceInFlight = false,
      probeModel = false,
    }: {
      strictFailure?: boolean;
      replaceInFlight?: boolean;
      probeModel?: boolean;
    } = {}) => {
      const result = await requestGatewaySync({
        refreshDiagnostics: strictFailure,
        replaceInFlight,
        probeModel,
        // 启动强制轮之外，degraded（本轮偏好读失败）期间心跳也要重读——
        // 读到服务器真值之前，一切偏好写都留在内存，不能让兜底值反写覆盖服务器。
        refreshPreferences: strictFailure || uiPreferencesLoadState() === "degraded",
        onWatchlist: handleWatchlistArrived,
      });
      if (!result) return;
      const { watchlistResult, diagnosticsResult } = result;

      if (watchlistResult.status === "rejected" && diagnosticsResult.status === "rejected") {
        // 两个请求都失败 ⇒ 网关不可达：如实标记并清掉模型结论。
        // 复位在两条路径上都要做：若只有强制路径重置、心跳路径直接 return，gatewayConnected
        // 会把上一次的 true 一直留着——侧栏显示"网关已连接"而网关其实已经断了。
        // 本地回环上的请求失败通常就意味着网关不在，因此与强制路径同样处理。
        resetGatewayState();
        setGatewayFailureReason(rejectionReasonOf([watchlistResult, diagnosticsResult]));
        return;
      }

      applySyncResults(watchlistResult, diagnosticsResult);
    },
    [applySyncResults, handleWatchlistArrived, requestGatewaySync, resetGatewayState, setGatewayFailureReason],
  );

  const handleRetryGatewayConnection = useCallback(async () => {
    clearFeedback();
    setRuntimeAlert(null);
    setRuntimeAlertKind(null);
    // 进行中的那面旗由**这一处**持有：只有工作台那张卡接了它，页面级那张
    // （无选中标的时）永远写着"重试连接"、永远可点——同一个动作两种反馈，点下去像没点。
    setRetryInFlight(true);
    try {
      // 用户点重试的常见原因是"启动时没开 Clash、之后才打开"：先把系统代理重读一遍并
      // 重建所有上游连接，再走常规诊断。鉴权失败与网络无关，重连只会白等。
      if (gatewayFailureReason !== "auth") {
        try {
          await reconnectUpstreams();
        } catch (error) {
          // 重连接口不可用不阻断后续诊断：诊断仍能如实说出网关/行情当前的状态。
          logger.warn("reconnect upstreams failed", { error: String(error) });
        }
      }
      await syncGatewayState({ strictFailure: true, replaceInFlight: true, probeModel: true });
    } finally {
      setRetryInFlight(false);
    }
  }, [clearFeedback, gatewayFailureReason, setRuntimeAlert, setRuntimeAlertKind, syncGatewayState]);

  return { retryInFlight, syncGatewayState, handleRetryGatewayConnection };
}
