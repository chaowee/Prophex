import type {
  MarketChartResponse,
  MarketSymbolDetail,
  MarketSymbolListItem,
} from "@/generated/gateway-response-contracts";
import { fetchGatewayJson } from "@/ui/lib/gateway-client";

export type MarketSymbolsResponseItem = MarketSymbolListItem;
export type MarketSymbolDetailResponse = MarketSymbolDetail;
export type { MarketChartResponse };

/**
 * 标的目录（可按片段搜索）。
 *
 * 带 `q` 时网关在缓存目录里做大小写不敏感的前缀优先匹配：输入 `doge` 能找到 `DOGEUSDT`，
 * 不必要求用户背出完整代码。不带 `q` 时是分页目录。
 */
export async function loadMarketSymbols(
  options: { q?: string; limit?: number; signal?: AbortSignal } = {},
): Promise<MarketSymbolsResponseItem[]> {
  const params = new URLSearchParams();
  if (options.q?.trim()) params.set("q", options.q.trim());
  if (options.limit) params.set("limit", String(options.limit));
  const query = params.toString();
  const response = await fetchGatewayJson<{ items: MarketSymbolsResponseItem[]; total: number }>(
    `/api/v1/market/symbols${query ? `?${query}` : ""}`,
    options.signal ? { signal: options.signal } : undefined,
  );
  return response.items;
}

const MARKET_DETAIL_TIMEOUT_MS = 45_000;

export async function loadMarketDetail(
  symbol: string,
  options: { signal?: AbortSignal } = {},
): Promise<MarketSymbolDetailResponse> {
  const response = await fetchGatewayJson<{ data: MarketSymbolDetailResponse }>(
    `/api/v1/market/symbol/${encodeURIComponent(symbol)}`,
    {
      signal: options.signal,
      timeoutMs: MARKET_DETAIL_TIMEOUT_MS,
    },
  );
  return response.data;
}

export interface LoadMarketChartOptions {
  limit?: number;
  endTime?: string | null;
  /** false = 只读网关本地首帧，不触发自动补数（图表切换周期用）。 */
  fill?: boolean;
  timeoutMs?: number;
  signal?: AbortSignal;
}

/**
 * 图表窗口请求的客户端预算。网关的一次图表读取会顺带做最多两页自动补数，而后端单页上游
 * 请求自身有 30s 超时与重试；全局 30s 客户端超时会先于它放弃，把一次本来能成功的补数
 * 变成"没取到"。这里给**所有**图表窗口请求（最新窗、历史、自愈、补洞）同一个放宽预算：
 * 浏览器先画本地首帧，等待的是后台补数，不是用户视线。
 */
export const CHART_REQUEST_TIMEOUT_MS = 90_000;

export async function loadMarketChart(
  symbol: string,
  timeframe = "1h",
  options: LoadMarketChartOptions = {},
): Promise<MarketChartResponse> {
  const params = new URLSearchParams({ timeframe });
  if (typeof options.limit === "number") {
    params.set("limit", String(options.limit));
  }
  if (options.endTime) {
    params.set("end_time", options.endTime);
  }
  if (options.fill !== undefined) {
    params.set("fill", String(options.fill));
  }
  const response = await fetchGatewayJson<{ data: MarketChartResponse }>(
    `/api/v1/market/symbol/${encodeURIComponent(symbol)}/chart?${params.toString()}`,
    {
      signal: options.signal,
      timeoutMs: options.timeoutMs ?? CHART_REQUEST_TIMEOUT_MS,
    },
  );
  return response.data;
}
