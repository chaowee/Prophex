import type { MarketDownloadScope } from "@/ui/lib/market-data-entry";
import {
  MARKET_DATA_BARS_MAX,
  MARKET_DATA_BARS_MIN,
  isMarketDownloadFinished,
  resolveCoreWarmupTimeframes,
  type MarketDataCoverageResponse,
  type MarketDataDepth,
  type MarketDataDepthPreset,
  type MarketDownloadJobResponse,
} from "@/ui/domains/settings/market-data-client";

/** 深度选择：三个预设 + 自定义根数。`null` = **没选**，不是"默认值"。 */
export type DepthSelection = MarketDataDepthPreset | "custom";

/** 周期档位：`core` = 常用大周期快速预热（1h/4h/1d/1w），`all` = 全部周期（含细分钟线）。 */
export type MarketDownloadTimeframeTier = "core" | "all";

export function resolveMarketDataDownloadSelection({
  coverage,
  focusSymbol,
  scope,
  timeframeTier,
  depthSelection,
  customBars,
  job,
  starting,
  cancelling,
  adoptedJobId,
}: {
  coverage: MarketDataCoverageResponse[] | null;
  focusSymbol: string | null;
  scope: MarketDownloadScope;
  timeframeTier: MarketDownloadTimeframeTier;
  depthSelection: DepthSelection | null;
  customBars: string;
  job: MarketDownloadJobResponse | null;
  starting: boolean;
  cancelling: boolean;
  adoptedJobId: string | null;
}) {
  const customBarsValue = Number(customBars.trim());
  const customBarsValid =
    customBars.trim() !== "" &&
    Number.isInteger(customBarsValue) &&
    customBarsValue >= MARKET_DATA_BARS_MIN &&
    customBarsValue <= MARKET_DATA_BARS_MAX;
  // 选择 → 请求体的深度：`null` 表示"没选"（不设默认值），自定义根数不合法时也返回 `null`，
  // 于是"开始下载"在语法上就发不出一个非法深度。
  const depth: MarketDataDepth | null =
    depthSelection === null
      ? null
      : depthSelection === "custom"
        ? customBarsValid
          ? { bars: customBarsValue }
          : null
        : { preset: depthSelection };

  const allSymbols = (coverage ?? []).map((item) => item.symbol);
  const canScopeFocus = Boolean(focusSymbol && allSymbols.length >= 2 && allSymbols.includes(focusSymbol));
  const effectiveScope: MarketDownloadScope = canScopeFocus ? scope : "all";
  const symbols = effectiveScope === "focus" && focusSymbol ? [focusSymbol] : allSymbols;
  const allTimeframes: string[] = [];
  const seenTimeframes = new Set<string>();
  const targetSet = new Set(symbols);
  for (const item of coverage ?? []) {
    if (targetSet.size > 0 && !targetSet.has(item.symbol)) continue;
    for (const entry of item.timeframes) {
      if (!seenTimeframes.has(entry.timeframe)) {
        seenTimeframes.add(entry.timeframe);
        allTimeframes.push(entry.timeframe);
      }
    }
  }
  const coreTimeframes = resolveCoreWarmupTimeframes(allTimeframes);
  const hasExtendedTimeframes = allTimeframes.length > coreTimeframes.length;
  const effectiveTimeframeTier: MarketDownloadTimeframeTier = hasExtendedTimeframes ? timeframeTier : "all";
  const timeframes = effectiveTimeframeTier === "core" ? coreTimeframes : allTimeframes;
  // 已有任务在跑时不再开新任务：同一时刻只让一个下载在跑，进度才有单一解释。
  // （这是前端的自律；真正的闸门在网关——直接调用方绕不过 409。）
  const jobRunning = job !== null && !isMarketDownloadFinished(job.status);
  const canStart =
    depth !== null && symbols.length > 0 && timeframes.length > 0 && !starting && !cancelling && !jobRunning;
  // 接管的是"另一个在跑的任务"这件事只在那个任务**真的还在跑**时成立：它到终态之后
  // "已有一个下载在跑"就成了一句假话，所以这里按当前进度推导，而不是给提示设一个过期时间。
  const adoptedRunningJob =
    adoptedJobId !== null && job !== null && job.job_id === adoptedJobId && !isMarketDownloadFinished(job.status);
  return {
    customBarsValue,
    customBarsValid,
    depth,
    allSymbols,
    canScopeFocus,
    effectiveScope,
    symbols,
    allTimeframes,
    coreTimeframes,
    hasExtendedTimeframes,
    effectiveTimeframeTier,
    timeframes,
    jobRunning,
    canStart,
    adoptedRunningJob,
  };
}
