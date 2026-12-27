import type {
  MarketDataCoverage,
  MarketDataCoverageEntry,
  MarketDataEarliestKnownProbe,
  MarketDataWindowDepth,
  MarketDownloadEntry,
  MarketDownloadJob,
  MarketStorageReport,
  MarketStoreDeleteResult,
  MarketStoreEntry,
} from "@/generated/gateway-response-contracts";
import { GatewayRequestError, fetchGatewayJson } from "@/ui/lib/gateway-client";

/**
 * 行情数据（覆盖检查 + 显式下载）的客户端。形状与 `settings-client.ts` 一致：
 * token 由 `fetchGatewayJson` 统一注入，失败原样抛出交给 `describeGatewayError` 出文案。
 *
 * 字段名与网关 `models/market_data.py` 一一对应，**不做前端改名**——那三个"缺省"说的是
 * 三件不同的事，改名（例如 `file_bytes` → `size`）会把它们混成一个值：
 * `file_bytes = null` 是"还没有库文件"，`missing_bars = null` 是"无法判定"，`0` 才是结论。
 * `earliest_known_epoch = null` 是同一条规矩的第四种：**上游起点尚未探测**，不是"上游没有更旧的"。
 *
 * 任务状态只在网关内存里：网关重启后旧 `job_id` 一律未知（404），那是事实，不是服务坏了。
 */

/** 深度预设，与网关 `DOWNLOAD_DEPTH_PRESETS` 同一组取值（`all` = 能取多深取多深）。 */
export type MarketDataDepthPreset = "1y" | "3y" | "all";

/**
 * 常用大周期快速预热子集：覆盖研究态势舱（长周期筹码 / 历史基率 / MA200）与主力多周期分析，
 * 段数与 K 线体量远小于 15m/30m 分钟线，冷启动可在数十秒内就绪。
 */
export const CORE_WARMUP_TIMEFRAMES = ["1h", "4h", "1d", "1w"] as const;

export function resolveCoreWarmupTimeframes(available: readonly string[]): string[] {
  const matched = available.filter((tf) => (CORE_WARMUP_TIMEFRAMES as readonly string[]).includes(tf));
  return matched.length > 0 ? matched : [...available];
}

export type MarketDownloadJobStatus = MarketDownloadJob["status"];

/** 下载深度：三者恰有其一（网关 `MarketDataDepth` 的校验器，不设默认值）。 */
export type MarketDataDepth = { preset: MarketDataDepthPreset } | { bars: number };

/** 自定义根数的允许区间，与网关 `MarketDataDepth.bars` 的 `ge=2 le=1_000_000` 成对存在。 */
export const MARKET_DATA_BARS_MIN = 2;
export const MARKET_DATA_BARS_MAX = 1_000_000;

export type MarketDataWindowDepthResponse = MarketDataWindowDepth;
export type MarketDataCoverageEntryResponse = MarketDataCoverageEntry;
export type MarketDataCoverageResponse = MarketDataCoverage;
export type MarketDownloadEntryResponse = MarketDownloadEntry;
export type MarketDownloadJobResponse = MarketDownloadJob;

export function isMarketDownloadFinished(status: MarketDownloadJobStatus): boolean {
  return status === "done" || status === "failed" || status === "cancelled";
}

/** 自选逐条覆盖与库文件占用（顺序即自选顺序）。 */
export async function loadMarketDataCoverage(options?: { signal?: AbortSignal }) {
  return (
    await fetchGatewayJson<{ items: MarketDataCoverageResponse[]; total: number }>(
      "/api/v1/market-data/coverage",
      options,
    )
  ).items;
}

type MarketDataEarliestKnownProbeResponse = MarketDataEarliestKnownProbe;

/**
 * 重探一个 `(交易对, 周期)` 的上游起点：一次 `limit=1` 的上游请求。
 *
 * 它**不占下载闸门**（那个闸门只包住长任务），也不改台账里更早的值；`probed=false` 是
 * "这次没问到"这一个事实，调用方照原样显示即可，别把它翻译成"上游没有更旧的"。
 */
/**
 * 一次上游探测（`limit=1`）的客户端预算：网关那侧单次上游请求自带 30s 读超时与至多三次重试，
 * 全局 30s 超时会先把"上游正慢"说成"这次没问到"。这一条只在一个显式动作里被调用（重探起点），
 * 用户按下的就是"去问一次"，值得多等一会儿。
 */
const MARKET_DATA_PROBE_TIMEOUT_MS = 120_000;

export async function probeMarketDataEarliestKnown(
  payload: { symbol: string; timeframe: string },
  options?: { signal?: AbortSignal },
) {
  return (
    await fetchGatewayJson<{ data: MarketDataEarliestKnownProbeResponse }>("/api/v1/market-data/earliest-known", {
      method: "POST",
      body: JSON.stringify(payload),
      timeoutMs: MARKET_DATA_PROBE_TIMEOUT_MS,
      ...options,
    })
  ).data;
}

/** 建任务并返回初始进度；真正的干活在网关后台线程里，进度靠 `loadMarketDataDownload` 轮询。 */
export async function startMarketDataDownload(
  payload: { symbols: string[]; timeframes: string[]; depth: MarketDataDepth },
  options?: { signal?: AbortSignal },
) {
  return (
    await fetchGatewayJson<{ data: MarketDownloadJobResponse }>("/api/v1/market-data/downloads", {
      method: "POST",
      body: JSON.stringify(payload),
      ...options,
    })
  ).data;
}

/**
 * 从一次失败的启动里读出"网关说已经有下载在跑"（409 + `detail.job_id`）。
 *
 * 网关同一时刻只允许一个下载：409 不是失败，它点名了**在跑**的那个任务，调用方应当**接管**它
 * （把轮询切过去、显示它的进度），而不是报错。只有 409 且确实带着 id 才算接管；其余失败
 * ——以及 409 但 detail 不成形——一律返回 `null`，交给 `describeGatewayError` 照服务端的原话说。
 */
export function downloadConflictJobId(error: unknown): string | null {
  if (!(error instanceof GatewayRequestError) || error.status !== 409) return null;
  const detail = error.detail;
  if (typeof detail !== "object" || detail === null) return null;
  const jobId = (detail as { job_id?: unknown }).job_id;
  return typeof jobId === "string" && jobId.length > 0 ? jobId : null;
}

export async function loadMarketDataDownload(jobId: string, options?: { signal?: AbortSignal }) {
  return (
    await fetchGatewayJson<{ data: MarketDownloadJobResponse }>(
      `/api/v1/market-data/downloads/${encodeURIComponent(jobId)}`,
      options,
    )
  ).data;
}

/**
 * 此刻在跑的那一个下载；没有就是 `null`（`null` 是"没有任务"这个结论，不是"问不到"）。
 *
 * `active` 是一条真实存在的路径（网关把它声明在 `/downloads/{job_id}` **之前**），拼错了不会被
 * 路由层挡住——它会去查一个叫 `active` 的 job id，然后回 404。所以路径只能照抄，不能自己改写。
 */
export async function loadActiveMarketDataDownload(options?: {
  signal?: AbortSignal;
}): Promise<MarketDownloadJobResponse | null> {
  return (
    await fetchGatewayJson<{ data: MarketDownloadJobResponse | null }>("/api/v1/market-data/downloads/active", options)
  ).data;
}

/** 取消是**请求**：返回的是此刻进度，正在飞的那一批数据取完才停（网关按页检查旗标），之后状态才会变 cancelled。 */
export async function cancelMarketDataDownload(jobId: string) {
  return (
    await fetchGatewayJson<{ data: MarketDownloadJobResponse }>(
      `/api/v1/market-data/downloads/${encodeURIComponent(jobId)}/cancel`,
      { method: "POST" },
    )
  ).data;
}

export type MarketStoreEntryResponse = MarketStoreEntry;
export type MarketStorageReportResponse = MarketStorageReport;
type MarketStoreDeleteResultResponse = MarketStoreDeleteResult;

/** 本机全部行情库的总量、所在卷剩余空间与逐库占用（含已移出自选的孤儿库）。 */
export async function loadMarketStorage(options?: { signal?: AbortSignal }) {
  return (await fetchGatewayJson<{ data: MarketStorageReportResponse }>("/api/v1/market-data/storage", options)).data;
}

/** 删除一个交易对的行情库：不可撤销；失败原因由 `describeGatewayError` 照服务端原话说。 */
export async function deleteMarketStore(symbol: string, options?: { signal?: AbortSignal }) {
  return (
    await fetchGatewayJson<{ data: MarketStoreDeleteResultResponse }>(
      `/api/v1/market-data/stores/${encodeURIComponent(symbol)}`,
      { method: "DELETE", signal: options?.signal },
    )
  ).data;
}
