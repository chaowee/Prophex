import { useCallback, useEffect, useRef, useState } from "react";

import { logger } from "@/ui/lib/logger";
import type { MarketEgressSnapshot } from "@/ui/lib/market-diagnostics";
import { uiPreferencesLoadState } from "@/ui/lib/ui-preferences-store";
import type { MarketLiveStatus } from "@/ui/lib/market-source-state";
import { reconnectUpstreams } from "@/ui/lib/network-client";
import { SYSTEM_INTERVAL_LIMITS } from "@/ui/pages/settings/constants";
import type { DiagnosticsSummaryResponse } from "@/ui/pages/settings/settings-client";
import { loadSettings } from "@/ui/pages/settings/settings-client";
import type { MarketSymbolsResponseItem } from "@/ui/pages/workspace/market-client";

import {
  PENDING_PROVIDER_RUNTIME_LABEL,
  UNKNOWN_PROVIDER_RUNTIME_LABEL,
  buildCriticalAlert,
  buildModelRuntimeLabel,
  findDiagnosticCheck,
  isMarketSourceFailure,
} from "./app-utils";
import type { useGatewaySyncRequests } from "./use-gateway-sync";

type SettingsSyncDetail = {
  system?: {
    gateway_sync_interval_seconds?: number;
  };
} | null;

const SYNC_INTERVAL_LIMITS = SYSTEM_INTERVAL_LIMITS.gateway_sync_interval_seconds;
const MS_PER_SECOND = 1000;

/**
 * 请求被拒时区分"鉴权失败"与"够不着"。
 *
 * 客户端在 401/403 上会抛 `kind: "auth"` 的 `GatewayRequestError`；本地 token 不匹配
 * （例如前端不是由 `local:start` 拉起、构建时没注入 token）就属于这一类。两者混成"网关离线"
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
  // null = 尚未拿到任何数据（不能说"离线"，那只是未水合的默认值）
  const [gatewayConnected, setGatewayConnected] = useState<boolean | null>(null);
  // 同样是三态：null = 本轮没有可用的诊断结论。若写成只在诊断请求成功时写入的 boolean，
  // 诊断请求失败/滞后会把上一次的 true 一直留着；而网关与自选列表可能已经恢复，
  // 表现为"左栏有实时价格、主区域却一直挂着行情不可用"。
  const [marketUnavailable, setMarketUnavailable] = useState<boolean | null>(null);
  // 结论与它的原文必须同步写入/清空：只清布尔会把上一轮的原因留在离线卡上。
  const [marketUnavailableDetail, setMarketUnavailableDetail] = useState<string | null>(null);
  // `market_live` 的完整结论：中栏的严格 live 门要区分 ok / attention(cached) / fail。
  const [marketLiveStatus, setMarketLiveStatus] = useState<MarketLiveStatus>(null);
  // 网关实测的系统代理出口快照：与诊断轮次同步落地与清空，不残留过期代理结论。
  const [marketEgress, setMarketEgress] = useState<MarketEgressSnapshot | null>(null);
  // "这一轮诊断没答上来"：与"还没问"分开——前者要说出路，后者本来就在等。
  const [diagnosticsFailed, setDiagnosticsFailed] = useState(false);
  const [gatewaySyncIntervalMs, setGatewaySyncIntervalMs] = useState(SYNC_INTERVAL_LIMITS.fallback * 1000);
  const [providerRuntimeLabel, setProviderRuntimeLabel] = useState(PENDING_PROVIDER_RUNTIME_LABEL);
  const [runtimeAlert, setRuntimeAlert] = useState<string | null>(null);
  // 告警属于哪条诊断检查：工作台状态条展示市场诊断时，侧栏据此让位，不做字符串前缀猜测。
  const [runtimeAlertKind, setRuntimeAlertKind] = useState<string | null>(null);
  // 「重试连接」在飞：页面级卡与工作台卡读同一个值，两处按钮因此同步进入"正在重试"。
  const [retryInFlight, setRetryInFlight] = useState(false);
  // 不可达的原因：`auth` = 本地 token 不被接受（网关活着，只是请求被拒）。
  // 两种情况若都显示成"网关离线"，排查方向会被带到网络上——实际上一个是网络、
  // 一个是配置，处置完全不同。
  const [gatewayFailureReason, setGatewayFailureReason] = useState<"auth" | "unreachable" | null>(null);

  /**
   * 同时写入"行情源是否可用"与它的诊断原文；`null` 表示本轮没有结论（两者一起清空）。
   * 原文只在诊断**确实判定行情源失败**时挂上：该交易对请求失败那一档与它无关，
   * 否则卡片上会冒出一句与本档无关的「market_live: fresh live」。
   */
  const applyMarketAvailability = useCallback((summary: DiagnosticsSummaryResponse | null) => {
    const marketLive = summary === null ? null : findDiagnosticCheck(summary, "market_live");
    const failed = summary !== null && isMarketSourceFailure(summary);
    const notLive = marketLive !== null && marketLive.status !== "ok";
    setMarketUnavailable(summary === null ? null : failed);
    setMarketUnavailableDetail(notLive ? (marketLive?.detail ?? null) : null);
    setMarketLiveStatus(marketLive?.status ?? null);
    setMarketEgress(summary === null ? null : (summary.market_egress ?? null));
    // 答上来了（不管结论是哪一档）就不再是"没答上来"。
    setDiagnosticsFailed(false);
  }, []);

  /**
   * 本轮没拿到诊断结论 ⇒ 行情可用性与模型连通性**一起**回到"未知"。
   *
   * 行情那一格与模型标签必须一起清：不清的话，诊断连续失败期间侧栏可以一直挂着
   * 「DeepSeek 可用」——那句已经没有任何一次探测在支持它了。
   */
  const applyNoDiagnosticsRound = useCallback(() => {
    applyMarketAvailability(null);
    setDiagnosticsFailed(true);
    setProviderRuntimeLabel(UNKNOWN_PROVIDER_RUNTIME_LABEL);
    // 同一轮的结论一起退场：上一轮那句「市场数据：…」已经没有任何一次探测在支持它，
    // 而同一刻卡片与读数说的是"这一轮没答上来"——两处不该各说各的（与模型标签同一条规则）。
    setRuntimeAlert(null);
    setRuntimeAlertKind(null);
  }, [applyMarketAvailability]);

  const markGatewayAvailable = useCallback(() => {
    setGatewayConnected(true);
    setGatewayFailureReason(null);
  }, []);

  const resetGatewayState = useCallback(() => {
    setGatewayConnected(false);
    applyMarketAvailability(null);
    // 网关不可达 ⇒ 模型连通性无从得知，而不是"待配置"。
    setProviderRuntimeLabel(UNKNOWN_PROVIDER_RUNTIME_LABEL);
    setRuntimeAlert(null);
    setRuntimeAlertKind(null);
  }, [applyMarketAvailability]);

  /**
   * 模型检查的 status/detail **变了**才对外喊一声：聊天抽屉的模型清单不随心跳拉取
   * （旧口径"一次读取能给结论"对清单不成立——清单的权威在网关侧，探测是每轮真实
   * 发生的），跃迁事件让清单消费者重读一次 /settings。没有结论的轮次（诊断失败）
   * 不是跃迁，不喊。
   */
  const modelCheckSignatureRef = useRef<string | null>(null);
  const announceModelCheckTransition = useCallback((diagnosticsSummary: DiagnosticsSummaryResponse) => {
    const modelCheck = diagnosticsSummary.checks.find((check) => check.check_id === "deepseek_model");
    if (!modelCheck) return;
    const signature = `${modelCheck.status}|${modelCheck.detail ?? ""}`;
    if (signature === modelCheckSignatureRef.current) return;
    modelCheckSignatureRef.current = signature;
    window.dispatchEvent(new CustomEvent("prophex:model-status-updated"));
  }, []);

  const applyDiagnosticsSummary = useCallback(
    (diagnosticsSummary: DiagnosticsSummaryResponse) => {
      setProviderRuntimeLabel(buildModelRuntimeLabel(diagnosticsSummary));
      // 告警由诊断轮次独占写入：非 null 的唯一写点在这里，随每轮诊断重算——
      // 任何成功动作（加自选等）不得顺手清它，那会把仍成立的失败静默一个心跳周期。
      const alert = buildCriticalAlert(diagnosticsSummary);
      setRuntimeAlert(alert?.detail ?? null);
      setRuntimeAlertKind(alert?.kind ?? null);
      applyMarketAvailability(diagnosticsSummary);
      announceModelCheckTransition(diagnosticsSummary);
    },
    [announceModelCheckTransition, applyMarketAvailability],
  );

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
    [applySyncResults, handleWatchlistArrived, requestGatewaySync, resetGatewayState],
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
  }, [clearFeedback, gatewayFailureReason, syncGatewayState]);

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
      await syncGatewayState({ strictFailure: true, replaceInFlight: true, probeModel: true });
      if (disposed) return;
    }

    void hydrate();
    return () => {
      disposed = true;
    };
  }, [syncGatewayState]);

  useEffect(() => {
    const intervalId = window.setInterval(() => {
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      void syncGatewayState({ probeModel: true });
    }, gatewaySyncIntervalMs);
    const onVisible = () => {
      if (document.visibilityState === "visible") {
        void syncGatewayState({ probeModel: true });
      }
    };
    document.addEventListener("visibilitychange", onVisible);

    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      window.clearInterval(intervalId);
    };
  }, [gatewaySyncIntervalMs, syncGatewayState]);

  return {
    gatewayConnected,
    gatewayFailureReason,
    diagnosticsFailed,
    marketUnavailable,
    marketUnavailableDetail,
    marketLiveStatus,
    marketEgress,
    gatewaySyncIntervalMs,
    providerRuntimeLabel,
    setProviderRuntimeLabel,
    runtimeAlert,
    runtimeAlertKind,
    retryInFlight,
    markGatewayAvailable,
    resetGatewayState,
    applyDiagnosticsSummary,
    syncGatewayState,
    handleRetryGatewayConnection,
  };
}
