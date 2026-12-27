import type { IndicatorId, IndicatorMode, IndicatorPresetId } from "@/generated/gateway-contracts";
import type { DebugIndicatorsResponse } from "@/generated/gateway-response-contracts";
import { fetchGatewayJson, GatewayRequestError, isLocalizedDisplayMessage } from "@/ui/lib/gateway-client";
import { currentUiLanguage, tWarn } from "@/ui/lib/i18n/ui-language";
import { logger } from "@/ui/lib/logger";

/**
 * 三种结果各自对应明确结论：
 * - `missing`：网关未挂载该路由（裸 404）；
 * - `unavailable`：网关已解释当前无法完成核对的原因（交易对不存在、本地库缺该周期或根数不足等）；
 * - `ok`：返回本地指标核对载荷。
 */
export type DebugIndicatorsResult =
  | { kind: "ok"; data: DebugIndicatorsResponse }
  | { kind: "missing" }
  | { kind: "unavailable"; message: string };

const DEBUG_UNAVAILABLE_FALLBACK = "指标检查数据暂不可用。";

const BARE_HTTP_REASONS = new Set([
  "Not Found",
  "Internal Server Error",
  "Bad Gateway",
  "Service Unavailable",
  "Gateway Timeout",
]);

function serverRefusal(error: unknown): string | null {
  if (error instanceof GatewayRequestError) {
    const language = currentUiLanguage();
    for (const candidate of [error.message, error.detail]) {
      if (typeof candidate !== "string" || BARE_HTTP_REASONS.has(candidate)) continue;
      if (isLocalizedDisplayMessage(candidate, language)) return candidate;
    }
  }
  return null;
}

/**
 * 读取本地行情库窗口上的指标核对读数；所有异常收敛为结果分支，不向上抛出。
 * 默认不传 `limit`，由网关按标准分析窗口根数计算。
 */
export async function loadDebugIndicators(
  symbol: string,
  timeframe = "1h",
  limit?: number,
  options?: {
    signal?: AbortSignal;
    mode?: IndicatorMode;
    preset?: IndicatorPresetId;
    specs?: ReadonlyArray<{ type: IndicatorId; params: readonly number[] }>;
  },
): Promise<DebugIndicatorsResult> {
  try {
    const params = new URLSearchParams({ timeframe });
    if (limit !== undefined) params.set("limit", String(limit));
    if (options?.mode && options.mode !== "preset") {
      params.set("mode", options.mode);
    }
    if ((!options?.mode || options.mode === "preset") && options?.preset && options.preset !== "balanced") {
      params.set("preset", options.preset);
    }
    if (options?.mode === "custom" && options.specs !== undefined) {
      params.set("specs", JSON.stringify(options.specs));
    }
    const response = await fetchGatewayJson<{ data: DebugIndicatorsResponse }>(
      `/api/v1/debug/indicators/${encodeURIComponent(symbol)}?${params.toString()}`,
      options?.signal ? { signal: options.signal } : undefined,
    );
    return { kind: "ok", data: response.data };
  } catch (error) {
    if (options?.signal?.aborted) return { kind: "unavailable", message: tWarn(DEBUG_UNAVAILABLE_FALLBACK) };
    logger.warn("Failed to load debug indicators", { error: String(error) });
    const refusal = serverRefusal(error);
    if (refusal) return { kind: "unavailable", message: refusal };
    if (error instanceof GatewayRequestError && error.status === 404) return { kind: "missing" };
    return { kind: "unavailable", message: tWarn(DEBUG_UNAVAILABLE_FALLBACK) };
  }
}
