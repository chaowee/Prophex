import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MarketChartResponse } from "@/ui/domains/workspace/market-client";
import type { WindowCoverage } from "./chart-window-coverage";

const mocks = vi.hoisted(() => ({
  loadMarketChart: vi.fn(),
}));

vi.mock("@/ui/domains/workspace/market-client", () => ({
  loadMarketChart: mocks.loadMarketChart,
}));

import { useChartGapHeal } from "./use-chart-gap-heal";

const coverage: WindowCoverage = {
  holes: [
    {
      declaration: "declared",
      reason: "pending_fill",
      start: "2026-10-01T00:00:00.000Z",
      missing: 4,
      intervalMs: 3_600_000,
      segmentId: "2026-10-01T00:00:00.000Z",
    },
  ],
};

function response(): MarketChartResponse {
  return {
    symbol: "BTCUSDT",
    timeframe: "1h",
    points: [],
    data_source: "live",
    market_available: true,
    status_message: null,
    status_code: null,
    snapshot_at: null,
    refreshed_at: null,
    coverage: null,
  };
}

describe("useChartGapHeal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("does not abort an in-flight heal when the parent re-renders with a new callback", async () => {
    let resolveRequest: ((value: MarketChartResponse) => void) | undefined;
    mocks.loadMarketChart.mockImplementation(
      () =>
        new Promise<MarketChartResponse>((resolve) => {
          resolveRequest = resolve;
        }),
    );

    const first = vi.fn();
    const second = vi.fn();
    const { rerender } = renderHook(
      ({ apply, cov }) =>
        useChartGapHeal({
          symbol: "BTCUSDT",
          timeframe: "1h",
          coverage: cov,
          applySlice: apply,
        }),
      { initialProps: { apply: first, cov: coverage } },
    );

    await waitFor(() => expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1));
    const signal = mocks.loadMarketChart.mock.calls[0]?.[2]?.signal as AbortSignal;

    // 父组件普通重渲染：回调身份与 coverage 对象都换了，但缺口没变。
    rerender({ apply: second, cov: { holes: coverage.holes.map((hole) => ({ ...hole })) } });

    expect(signal.aborted).toBe(false);
    expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1);

    await act(async () => {
      resolveRequest?.(response());
      await Promise.resolve();
    });
    expect(second).toHaveBeenCalledTimes(1);
    expect(first).not.toHaveBeenCalled();
  });

  it("does not block a different symbol or narrowed gap on cooldown", async () => {
    mocks.loadMarketChart.mockResolvedValue(response());
    const apply = vi.fn();
    const { rerender } = renderHook(
      ({ sym, cov }) =>
        useChartGapHeal({
          symbol: sym,
          timeframe: "1h",
          coverage: cov,
          applySlice: apply,
        }),
      { initialProps: { sym: "BTCUSDT", cov: coverage } },
    );

    await waitFor(() => expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1));

    rerender({ sym: "ETHUSDT", cov: coverage });
    await waitFor(() => expect(mocks.loadMarketChart).toHaveBeenCalledTimes(2));

    rerender({
      sym: "ETHUSDT",
      cov: {
        holes: [
          {
            declaration: "declared",
            reason: "pending_fill",
            start: "2026-10-01T00:00:00.000Z",
            missing: 2,
            intervalMs: 3_600_000,
            segmentId: "2026-10-01T00:00:00.000Z",
          },
        ],
      },
    });
    await waitFor(() => expect(mocks.loadMarketChart).toHaveBeenCalledTimes(3));
  });

  it("does not request while the source is unavailable, then retries when it recovers", async () => {
    mocks.loadMarketChart.mockResolvedValue(response());
    const { rerender } = renderHook(
      ({ unavailable }) =>
        useChartGapHeal({
          symbol: "BTCUSDT",
          timeframe: "1h",
          coverage,
          sourceUnavailable: unavailable,
          applySlice: vi.fn(),
        }),
      { initialProps: { unavailable: true } },
    );

    expect(mocks.loadMarketChart).not.toHaveBeenCalled();

    rerender({ unavailable: false });
    await waitFor(() => expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1));
  });
});
