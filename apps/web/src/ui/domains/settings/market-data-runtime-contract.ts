import type { ErrorFact } from "@/ui/lib/gateway-client";
import type { MarketDataCoverageResponse, MarketDataDepth, MarketDownloadJobResponse } from "./market-data-client";

/** 一次批量重探上游起点的进度与结果计数：`missed` 是未问到的键数（不是“上游没有更旧的”）。 */
export interface EarliestProbeBatch {
  symbol: string | null;
  total: number;
  done: number;
  missed: number;
  running: boolean;
  abortedReason?: string | null;
}

export interface MarketDataStartRequest {
  symbols: string[];
  timeframes: string[];
  depth: MarketDataDepth;
}

export type MarketDataStartOutcome =
  | { kind: "started"; job: MarketDownloadJobResponse }
  | { kind: "adopted"; job: MarketDownloadJobResponse }
  | { kind: "failed"; error: unknown };

/**
 * 全站唯一行情数据下载与覆盖运行时契约。
 * 壳层实例化后透传给 `MarketDataModal` 与研究/侧栏消费者，消除壳层与弹窗的双份状态与双份轮询。
 */
export interface MarketDataRuntime {
  coverage: MarketDataCoverageResponse[] | null;
  coverageLoading: boolean;
  coverageError: ErrorFact | null;
  activeJob: MarketDownloadJobResponse | null;
  activeJobUnknown: boolean;
  starting: boolean;
  cancelling: boolean;
  cancelRequested: boolean;
  adoptedJobId: string | null;
  actionError: ErrorFact | null;
  syncError: ErrorFact | null;
  syncing: boolean;
  earliestProbe: EarliestProbeBatch;
  marketDataVersion: number;
  refreshCoverage: () => Promise<void>;
  askActiveJob: () => void;
  startDownload: (request: MarketDataStartRequest) => Promise<MarketDataStartOutcome>;
  cancelDownload: () => Promise<void>;
  syncNow: () => Promise<void>;
  clearAdopted: () => void;
  startEarliestProbe: (symbol: string, timeframes: string[]) => Promise<void>;
  cancelEarliestProbe: () => void;
  notifyStorageMutated: () => Promise<void>;
}
