import { describe, expect, it } from "vitest";

import { resolveMarketDataDownloadSelection } from "./market-data-download-selection";
import type { MarketDataCoverageResponse, MarketDownloadJobResponse } from "@/ui/domains/settings/market-data-client";

function coverage(symbol: string, timeframes: string[]): MarketDataCoverageResponse {
  return {
    symbol,
    file_bytes: null,
    timeframes: timeframes.map((timeframe) => ({
      timeframe,
      covered_from: null,
      covered_to: null,
      missing_bars: null,
      upstream_empty_bars: null,
      earliest_known_epoch: null,
      window_depth: null,
    })),
  };
}

function baseInput(overrides: Partial<Parameters<typeof resolveMarketDataDownloadSelection>[0]> = {}) {
  return {
    coverage: [coverage("BTCUSDT", ["1h", "4h", "1d", "1w"]), coverage("ETHUSDT", ["1h", "15m"])],
    focusSymbol: "BTCUSDT",
    scope: "all" as const,
    timeframeTier: "core" as const,
    depthSelection: null,
    customBars: "",
    job: null,
    starting: false,
    cancelling: false,
    adoptedJobId: null,
    ...overrides,
  };
}

describe("resolveMarketDataDownloadSelection", () => {
  it("keeps depth unselected until the user picks a valid option", () => {
    expect(resolveMarketDataDownloadSelection(baseInput()).depth).toBeNull();
    expect(resolveMarketDataDownloadSelection(baseInput()).canStart).toBe(false);

    const preset = resolveMarketDataDownloadSelection(baseInput({ depthSelection: "3y" }));
    expect(preset.depth).toEqual({ preset: "3y" });
    expect(preset.canStart).toBe(true);

    const customInvalid = resolveMarketDataDownloadSelection(baseInput({ depthSelection: "custom", customBars: "1" }));
    expect(customInvalid.customBarsValid).toBe(false);
    expect(customInvalid.depth).toBeNull();

    const customValid = resolveMarketDataDownloadSelection(baseInput({ depthSelection: "custom", customBars: "500" }));
    expect(customValid.customBarsValid).toBe(true);
    expect(customValid.depth).toEqual({ bars: 500 });
  });

  it("limits focus scope to the focused symbol and derives core/all timeframes", () => {
    const focus = resolveMarketDataDownloadSelection(baseInput({ scope: "focus" }));
    expect(focus.canScopeFocus).toBe(true);
    expect(focus.effectiveScope).toBe("focus");
    expect(focus.symbols).toEqual(["BTCUSDT"]);
    expect(focus.allTimeframes).toEqual(["1h", "4h", "1d", "1w"]);
    expect(focus.hasExtendedTimeframes).toBe(false);
    expect(focus.effectiveTimeframeTier).toBe("all");

    const all = resolveMarketDataDownloadSelection(baseInput());
    expect(all.symbols).toEqual(["BTCUSDT", "ETHUSDT"]);
    expect(all.allTimeframes).toEqual(["1h", "4h", "1d", "1w", "15m"]);
    expect(all.hasExtendedTimeframes).toBe(true);
    expect(all.timeframes).toEqual(["1h", "4h", "1d", "1w"]);
  });

  it("blocks a new start while a job runs and marks adopted running jobs", () => {
    const running = {
      job_id: "job_1",
      status: "running",
      entries: [],
      created_at: "2026-07-19T00:00:00Z",
      updated_at: "2026-07-19T00:00:01Z",
    } as MarketDownloadJobResponse;
    const input = baseInput({ depthSelection: "1y", job: running, adoptedJobId: "job_1" });
    const result = resolveMarketDataDownloadSelection(input);
    expect(result.jobRunning).toBe(true);
    expect(result.canStart).toBe(false);
    expect(result.adoptedRunningJob).toBe(true);

    const done = resolveMarketDataDownloadSelection(
      baseInput({ depthSelection: "1y", job: { ...running, status: "done" }, adoptedJobId: "job_1" }),
    );
    expect(done.jobRunning).toBe(false);
    expect(done.adoptedRunningJob).toBe(false);
    expect(done.canStart).toBe(true);
  });
});
