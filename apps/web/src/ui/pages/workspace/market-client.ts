import type { MarketDataSource, StatusCode, WindowGapReason } from "@/generated/gateway-contracts";
import { fetchGatewayJson } from "@/ui/lib/gateway-client";

export interface MarketSymbolsResponseItem {
  symbol: string;
  price: string;
  change_24h: string;
  analysis_status: "idle" | "running" | "ready";
  direction: "long" | "short" | "watch" | null;
  last_conclusion_at: string | null;
  data_source: MarketDataSource;
  market_available: boolean;
  status_message: string | null;
  status_code?: StatusCode | null;
}

export interface MarketSymbolDetailResponse {
  symbol: string;
  header: {
    title: string;
    meta: string;
  };
  market: {
    price: string;
    badges: Array<{ label: string; value: string }>;
    levels: Array<{ label: string; value: string }>;
  };
  data_source: MarketDataSource;
  market_available: boolean;
  status_message: string | null;
  status_code?: StatusCode | null;
  snapshot_at: string | null;
  /** 「这份数据是**何时读到的**」：界面上那两句钟点读数读它（与 `snapshot_at` 是两个意思）。 */
  refreshed_at?: string | null;
}

export interface MarketChartResponse {
  symbol: string;
  timeframe: string;
  points: Array<{
    ts: string;
    open: string;
    high: string;
    low: string;
    close: string;
    volume: string;
    taker_buy_base_volume?: string | null;
  }>;
  data_source: MarketDataSource;
  market_available: boolean;
  status_message: string | null;
  status_code?: StatusCode | null;
  snapshot_at: string | null;
  /** 「这份数据是**何时读到的**」：界面上那两句钟点读数读它（与 `snapshot_at` 是两个意思）。 */
  refreshed_at?: string | null;
  /** 完整性声明：`None` = 没有声明可判（直连上游没有台账），前端把实测缺口标成"未核实"。 */
  coverage?: MarketChartCoverage;
}

interface MarketChartGap {
  /** 首个缺的那一根的开盘时间（网关已贴回格点上的开盘时间）。 */
  start: string;
  /** 这一段缺几根；末根开盘时间由 `start + (missing - 1) * 周期` 派生。 */
  missing: number;
  reason: WindowGapReason;
}

interface MarketChartCoverage {
  /** 这一段缺在哪、为什么缺；理由是上游边界/自动补数上限/已核实空段/待补。 */
  missing: MarketChartGap[];
}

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

export const MARKET_DETAIL_TIMEOUT_MS = 45_000;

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
