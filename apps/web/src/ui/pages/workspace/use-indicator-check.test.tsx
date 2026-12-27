import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/ui/domains/workspace/debug-client", () => ({
  loadDebugIndicators: vi.fn(),
}));

import { loadDebugIndicators, type DebugIndicatorsResult } from "@/ui/domains/workspace/debug-client";
import type { DebugIndicatorsResponse } from "@/generated/gateway-response-contracts";
import { CHECK_NOT_ENABLED_COPY, useIndicatorCheck } from "./use-indicator-check";

function okResult(overrides: Partial<DebugIndicatorsResponse> = {}): DebugIndicatorsResult {
  return {
    kind: "ok",
    data: {
      symbol: "BTCUSDT",
      timeframe: "1h",
      indicator_mode: "preset",
      candle_count: 600,
      last_bar_ts: "2026-07-19T04:00:00Z",
      ready_count: 26,
      warming_up_count: 0,
      indicators: {},
      coverage: [],
      ...overrides,
    },
  };
}

describe("useIndicatorCheck", () => {
  it("says the route is absent when this gateway does not have it at all", async () => {
    vi.mocked(loadDebugIndicators).mockResolvedValue({ kind: "missing" });

    const { result } = renderHook(() => useIndicatorCheck("BTCUSDT", "1h"));

    await waitFor(() => expect(result.current.error).toBe(CHECK_NOT_ENABLED_COPY));
    expect(result.current.errorRetryable).toBe(false);
    expect(result.current.data).toBeNull();
  });

  it("repeats the gateway's own Chinese message and offers a retry", async () => {
    vi.mocked(loadDebugIndicators).mockResolvedValue({
      kind: "unavailable",
      message: "本地行情库还没有 BTCUSDT 1h 的 K 线。",
    });

    const { result } = renderHook(() => useIndicatorCheck("BTCUSDT", "1h"));

    await waitFor(() => expect(result.current.error).toContain("本地行情库还没有 BTCUSDT 1h 的 K 线"));
    expect(result.current.errorRetryable).toBe(true);

    const before = vi.mocked(loadDebugIndicators).mock.calls.length;
    act(() => result.current.retry());
    await waitFor(() => expect(vi.mocked(loadDebugIndicators).mock.calls.length).toBeGreaterThan(before));
  });

  it("drops the previous audit reading while the new symbol is still loading", async () => {
    vi.mocked(loadDebugIndicators).mockResolvedValue(okResult({ candle_count: 600 }));
    const { result, rerender } = renderHook(({ symbol }: { symbol: string }) => useIndicatorCheck(symbol, "1h"), {
      initialProps: { symbol: "BTCUSDT" },
    });
    await waitFor(() => expect(result.current.data?.candle_count).toBe(600));

    vi.mocked(loadDebugIndicators).mockResolvedValue(okResult({ candle_count: 150 }));
    rerender({ symbol: "ETHUSDT" });

    expect(result.current.data).toBeNull();
    await waitFor(() => expect(result.current.data?.candle_count).toBe(150));
  });

  it("does not ask at all when the tab is inactive", async () => {
    vi.mocked(loadDebugIndicators).mockClear();
    vi.mocked(loadDebugIndicators).mockResolvedValue(okResult());

    const { result } = renderHook(() => useIndicatorCheck("BTCUSDT", "1h", false));

    expect(vi.mocked(loadDebugIndicators)).not.toHaveBeenCalled();
    expect(result.current.data).toBeNull();
    expect(result.current.error).toBeNull();
    expect(result.current.isLoading).toBe(false);
  });
});
