import { useCallback, useRef, useState } from "react";

import type { MarketEgressSnapshot } from "@/ui/lib/market-diagnostics";
import type { MarketLiveStatus } from "@/ui/lib/market-source-state";
import type { DiagnosticsSummaryResponse } from "@/ui/domains/settings/settings-client";

import {
  PENDING_PROVIDER_RUNTIME_LABEL,
  UNKNOWN_PROVIDER_RUNTIME_LABEL,
  buildCriticalAlert,
  buildModelRuntimeLabel,
  findDiagnosticCheck,
  isMarketSourceFailure,
} from "./app-utils";

export function useGatewayStatusState() {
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
  const [providerRuntimeLabel, setProviderRuntimeLabel] = useState(PENDING_PROVIDER_RUNTIME_LABEL);
  const [runtimeAlert, setRuntimeAlert] = useState<string | null>(null);
  // 告警属于哪条诊断检查：工作台状态条展示市场诊断时，侧栏据此让位，不做字符串前缀猜测。
  const [runtimeAlertKind, setRuntimeAlertKind] = useState<string | null>(null);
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
   * 「模型状态可用」——那句已经没有任何一次探测在支持它了。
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

  return {
    gatewayConnected,
    gatewayFailureReason,
    setGatewayFailureReason,
    diagnosticsFailed,
    marketUnavailable,
    marketUnavailableDetail,
    marketLiveStatus,
    marketEgress,
    providerRuntimeLabel,
    setProviderRuntimeLabel,
    runtimeAlert,
    setRuntimeAlert,
    runtimeAlertKind,
    setRuntimeAlertKind,
    markGatewayAvailable,
    resetGatewayState,
    applyNoDiagnosticsRound,
    applyDiagnosticsSummary,
  };
}
