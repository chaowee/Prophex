import { describe, expect, it } from "vitest";

import type { MarketDataCoverageResponse, MarketDownloadJobResponse } from "@/ui/domains/settings/market-data-client";

import { summarizeMarketDataReadiness, symbolNeedsWarmup } from "./market-data-readiness";

const DAY_MS = 86_400_000;
const BASE_END = 1_760_000_000_000;

function makeCoverage(overrides: Partial<MarketDataCoverageResponse> = {}): MarketDataCoverageResponse {
  return {
    symbol: "BTCUSDT",
    file_bytes: 1_048_576,
    timeframes: [
      {
        timeframe: "1d",
        covered_from: BASE_END - 365 * DAY_MS,
        covered_to: BASE_END,
        missing_bars: 0,
        upstream_empty_bars: 0,
        earliest_known_epoch: null,
        window_depth: null,
      },
    ],
    ...overrides,
  };
}

describe("market-data-readiness", () => {
  it("flags symbols with missing store file or <180d daily coverage as needing warmup", () => {
    expect(symbolNeedsWarmup(makeCoverage({ file_bytes: null }))).toBe(true);
    expect(
      symbolNeedsWarmup(
        makeCoverage({
          timeframes: [
            {
              timeframe: "1d",
              covered_from: BASE_END - 60 * DAY_MS,
              covered_to: BASE_END,
              missing_bars: 0,
              upstream_empty_bars: 0,
              earliest_known_epoch: null,
              window_depth: null,
            },
          ],
        }),
      ),
    ).toBe(true);
    expect(symbolNeedsWarmup(makeCoverage())).toBe(false);
  });

  it("does not misreport a newly listed symbol already covered to its earliest known upstream bar", () => {
    const start = BASE_END - 45 * DAY_MS;
    expect(
      symbolNeedsWarmup(
        makeCoverage({
          symbol: "NEWUSDT",
          timeframes: [
            {
              timeframe: "1d",
              covered_from: start,
              covered_to: BASE_END,
              missing_bars: 0,
              upstream_empty_bars: 0,
              earliest_known_epoch: start,
              window_depth: null,
            },
          ],
        }),
      ),
    ).toBe(false);
  });

  it("summarizes watchlist coldness and running download segment progress accurately", () => {
    const runningJob: MarketDownloadJobResponse = {
      job_id: "dl_1",
      status: "running",
      created_at: "2026-12-12T00:00:00Z",
      updated_at: "2026-12-12T00:00:02Z",
      entries: [
        {
          symbol: "BTCUSDT",
          timeframe: "1w",
          status: "done",
          start_epoch: BASE_END - 365 * DAY_MS,
          end_epoch: BASE_END,
          covered_from: BASE_END - 365 * DAY_MS,
          covered_to: BASE_END,
          missing_bars: 0,
          fetched_bars: 52,
          error: null,
        },
        {
          symbol: "BTCUSDT",
          timeframe: "1d",
          status: "running",
          start_epoch: BASE_END - 365 * DAY_MS,
          end_epoch: BASE_END,
          covered_from: null,
          covered_to: null,
          missing_bars: 365,
          fetched_bars: 0,
          error: null,
        },
      ],
    };

    const coldSummary = summarizeMarketDataReadiness(
      [makeCoverage({ symbol: "BTCUSDT", file_bytes: null }), makeCoverage({ symbol: "ETHUSDT", file_bytes: null })],
      runningJob,
    );
    expect(coldSummary.isColdWatchlist).toBe(true);
    expect(coldSummary.coldSymbols).toEqual(["BTCUSDT", "ETHUSDT"]);
    expect(coldSummary.jobRunning).toBe(true);
    expect(coldSummary.doneSegments).toBe(1);
    expect(coldSummary.totalSegments).toBe(2);
    expect(coldSummary.runningSegment).toEqual({ symbol: "BTCUSDT", timeframe: "1d" });

    const partialSummary = summarizeMarketDataReadiness(
      [makeCoverage({ symbol: "BTCUSDT" }), makeCoverage({ symbol: "ETHUSDT", file_bytes: null })],
      null,
    );
    expect(partialSummary.isColdWatchlist).toBe(false);
    expect(partialSummary.hasUnwarmedSymbols).toBe(true);
    expect(partialSummary.coldSymbols).toEqual(["ETHUSDT"]);
  });
});
