import { fetchGatewayJson } from "@/ui/lib/gateway-client";

type NetworkReconnectResult = {
  proxy: string;
  proxy_generation: number;
  egress_changed: boolean;
  market_status: "ok" | "attention" | "fail";
  market_detail: string;
  market_retry_after_seconds: number | null;
  model_status: string;
  model_error: string | null;
};

/**
 * 让网关重读系统代理并重建所有上游连接。
 *
 * 它只负责"建立/重建"，不返回一份新的界面状态：行情与模型的最终结论仍由随后的
 * 诊断轮次给出，避免这里与诊断各说一套。
 */
export const NETWORK_RECONNECT_TIMEOUT_MS = 120_000;

export async function reconnectUpstreams(options?: { signal?: AbortSignal }): Promise<NetworkReconnectResult | null> {
  const response = await fetchGatewayJson<{ data: NetworkReconnectResult }>(
    "/api/v1/network/reconnect",
    // 后端会同步做行情与模型连通性探测；给足 120s 避免先于网关超时。
    { method: "POST", timeoutMs: NETWORK_RECONNECT_TIMEOUT_MS, signal: options?.signal },
  );
  return response.data ?? null;
}
