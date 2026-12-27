import { writeUiPreference } from "@/ui/lib/ui-preferences";
import { useUiPreference } from "@/ui/lib/ui-preferences-store";
import {
  isMarketDownloadFinished,
  type MarketDataCoverageResponse,
  type MarketDownloadJobResponse,
} from "@/ui/domains/settings/market-data-client";

const DAY_MS = 86_400_000;
/** 1D 跨度低于 180 天（且尚未触达上游最早历史起点）即视为尚未完成长周期预热。 */
const WARMUP_MIN_DAILY_SPAN_MS = 180 * DAY_MS;

export interface MarketDataReadinessSummary {
  coldSymbols: string[];
  isColdWatchlist: boolean;
  hasUnwarmedSymbols: boolean;
  jobRunning: boolean;
  doneSegments: number;
  totalSegments: number;
  runningSegment: { symbol: string; timeframe: string } | null;
}

export function symbolNeedsWarmup(item: MarketDataCoverageResponse): boolean {
  if (item.file_bytes === null) return true;
  const daily = item.timeframes.find((entry) => entry.timeframe === "1d");
  if (!daily) return false;
  if (daily.covered_from === null || daily.covered_to === null) return true;
  // 上游起点已探明且本地已覆盖至上游最早（如新上线币种），不误报为未预热。
  if (daily.earliest_known_epoch !== null && daily.covered_from <= daily.earliest_known_epoch) {
    return false;
  }
  return daily.covered_to - daily.covered_from < WARMUP_MIN_DAILY_SPAN_MS;
}

export function summarizeMarketDataReadiness(
  coverage: readonly MarketDataCoverageResponse[] | null,
  activeJob: MarketDownloadJobResponse | null,
): MarketDataReadinessSummary {
  const coldSymbols = coverage ? coverage.filter(symbolNeedsWarmup).map((item) => item.symbol) : [];
  const isColdWatchlist = coverage !== null && coverage.length > 0 && coldSymbols.length === coverage.length;
  const hasUnwarmedSymbols = coverage !== null && coldSymbols.length > 0;
  const jobRunning = activeJob !== null && !isMarketDownloadFinished(activeJob.status);
  const entries = activeJob?.entries ?? [];
  const doneSegments = entries.filter((entry) => entry.status === "done").length;
  const runningEntry = jobRunning ? (entries.find((entry) => entry.status === "running") ?? null) : null;
  return {
    coldSymbols,
    isColdWatchlist,
    hasUnwarmedSymbols,
    jobRunning,
    doneSegments,
    totalSegments: entries.length,
    runningSegment: runningEntry ? { symbol: runningEntry.symbol, timeframe: runningEntry.timeframe } : null,
  };
}

function resolveOnboardingDismissed(raw: unknown): boolean {
  return Boolean(raw && typeof raw === "object" && (raw as { dismissed?: unknown }).dismissed === true);
}

export function useMarketDataOnboardingDismissed(): boolean {
  return useUiPreference("market_data_onboarding", resolveOnboardingDismissed);
}

export function writeMarketDataOnboardingDismissed(dismissed: boolean): void {
  writeUiPreference("market_data_onboarding", { dismissed }, { userInitiated: true });
}
