import { act, screen } from "@testing-library/react";
import { vi } from "vitest";

import type {
  MarketDataCoverageEntryResponse,
  MarketDataCoverageResponse,
  MarketDataWindowDepthResponse,
  MarketDownloadEntryResponse,
  MarketDownloadJobResponse,
  MarketDownloadJobStatus,
  MarketStorageReportResponse,
  MarketStoreEntryResponse,
} from "@/ui/domains/settings/market-data-client";

/**
 * MarketDataModal 测试的共享装置（同族：主测试文件顶到 500 行预算后，把与断言无关的
 * mock 与夹具搬出来）。
 *
 * 本模块**刻意不 import 组件**（同 `settings-page-test-harness`）：测试文件里那个
 * `vi.mock("@/ui/domains/settings/market-data-client", ...)` 的工厂要动态 import 这里的包，而组件也会 import
 * `market-data-client`——两边一起出现就是一条循环，vitest 会卡在收集阶段（试过）。
 * 因此 `renderModal`（它需要组件）留在各自测试文件里，这里只放包与夹具。
 */
export const marketDataModalActions = {
  loadActiveMarketDataDownload: vi.fn(),
  loadMarketDataCoverage: vi.fn(),
  loadMarketStorage: vi.fn(),
  deleteMarketStore: vi.fn(),
  startMarketDataDownload: vi.fn(),
  loadMarketDataDownload: vi.fn(),
  cancelMarketDataDownload: vi.fn(),
  probeMarketDataEarliestKnown: vi.fn(),
};

/** 每个用例前的默认答复（"网关说没有下载在跑"等）：只有专门测那一问的用例才改它们。 */
export function stubMarketDataModalActions(): void {
  marketDataModalActions.loadActiveMarketDataDownload.mockResolvedValue(null);
  marketDataModalActions.loadMarketDataCoverage.mockResolvedValue([]);
  marketDataModalActions.loadMarketStorage.mockResolvedValue(storageReport());
  marketDataModalActions.deleteMarketStore.mockResolvedValue({
    symbol: "BTCUSDT",
    reclaimed_bytes: 1024,
  });
  marketDataModalActions.startMarketDataDownload.mockResolvedValue(job("running", []));
  // 轮询用的 mock 必须有落点：没有实现时 `.then` 会抛在 interval 里，报错与被测行为无关。
  marketDataModalActions.loadMarketDataDownload.mockResolvedValue(job("running", []));
  marketDataModalActions.cancelMarketDataDownload.mockResolvedValue(job("cancelled", []));
  // 重探的默认答复是"问到了"：只有专门测"没问到"的用例才改成 `probed: false`。
  marketDataModalActions.probeMarketDataEarliestKnown.mockResolvedValue({
    symbol: "BTCUSDT",
    timeframe: "1h",
    probed: true,
    probed_earliest_epoch: 1_567_382_400_000,
    earliest_known_epoch: 1_567_382_400_000,
  });
}

const COVERAGE_TIMEFRAMES = ["1h", "4h"];

/** 分析窗口口径的三个数：默认"窗口够用"（不可及为 0），只有窗口用例才改它。 */
export function windowDepth(overrides: Partial<MarketDataWindowDepthResponse> = {}): MarketDataWindowDepthResponse {
  return {
    requested_bars: 600,
    available_bars: 600,
    unreachable_bars: 0,
    upstream_empty_bars: 0,
    ...overrides,
  };
}

/** 覆盖明细里一行（三态齐备）：`window_depth = null` = 没有台账，与 `missing_bars = null` 同一约定。 */
export function coverageEntry(
  overrides: Partial<MarketDataCoverageEntryResponse> = {},
): MarketDataCoverageEntryResponse {
  return {
    timeframe: "1h",
    covered_from: null,
    covered_to: null,
    missing_bars: null,
    upstream_empty_bars: null,
    earliest_known_epoch: null,
    window_depth: null,
    ...overrides,
  };
}

export function coverage(overrides: Partial<MarketDataCoverageResponse> = {}): MarketDataCoverageResponse {
  return {
    symbol: "BTCUSDT",
    file_bytes: null,
    timeframes: COVERAGE_TIMEFRAMES.map((timeframe) => coverageEntry({ timeframe })),
    ...overrides,
  };
}

/** 一个行情库的占用行：默认在自选里，只有孤儿库用例才把 `in_watchlist` 改成 false。 */
export function storeEntry(overrides: Partial<MarketStoreEntryResponse> = {}): MarketStoreEntryResponse {
  return { symbol: "BTCUSDT", bytes: 1024 ** 3, in_watchlist: true, ...overrides };
}

/** 容量读数：默认"剩余 10 GiB、不告警、没有任何库"，只有专门的用例才改。 */
export function storageReport(overrides: Partial<MarketStorageReportResponse> = {}): MarketStorageReportResponse {
  return {
    total_bytes: 0,
    free_bytes: 10 * 1024 ** 3,
    threshold_bytes: 2 * 1024 ** 3,
    low_space: false,
    stores: [],
    ...overrides,
  };
}

export function entry(overrides: Partial<MarketDownloadEntryResponse> = {}): MarketDownloadEntryResponse {
  return {
    symbol: "BTCUSDT",
    timeframe: "1h",
    status: "running",
    start_epoch: 1_700_000_000_000,
    end_epoch: 1_756_000_000_000,
    covered_from: null,
    covered_to: null,
    missing_bars: 0,
    fetched_bars: 0,
    error: null,
    ...overrides,
  };
}

export function job(
  status: MarketDownloadJobStatus,
  entries: MarketDownloadEntryResponse[],
  jobId = "dl_1",
): MarketDownloadJobResponse {
  return {
    job_id: jobId,
    status,
    entries,
    created_at: "2026-09-15T00:00:00Z",
    updated_at: "2026-09-15T00:00:00Z",
  };
}

export async function flush() {
  await act(async () => undefined);
}

export function startButton(): HTMLButtonElement {
  return screen.getByRole("button", { name: "开始下载" }) as HTMLButtonElement;
}
