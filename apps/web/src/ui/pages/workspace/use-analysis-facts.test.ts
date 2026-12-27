import { renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { formatErrorFact } from "@/ui/lib/gateway-client";

vi.mock("@/ui/domains/workspace/facts-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/domains/workspace/facts-client")>()),
  loadLaneFacts: vi.fn(),
}));

import { loadLaneFacts, type LaneFacts, type LaneFactsResult } from "@/ui/domains/workspace/facts-client";
import { useLaneFacts } from "./use-lane-facts";

function lane(timeframe: string): LaneFacts {
  return {
    timeframe,
    asOf: "2026-10-20T00:00:00Z",
    dataSource: "live",
    levels: [],
    unavailableLevels: [],
    signals: [],
  };
}

function result(timeframes: readonly string[], unavailable: string[] = []): LaneFactsResult {
  return {
    lanes: new Map(timeframes.map((timeframe) => [timeframe, lane(timeframe)])),
    unavailable,
  };
}

describe("useLaneFacts", () => {
  it("does not ask while the facts tab is closed", () => {
    vi.mocked(loadLaneFacts).mockClear();

    const { result: state } = renderHook(() =>
      useLaneFacts({ symbol: "BTCUSDT", timeframes: ["1h", "4h"], enabled: false }),
    );

    expect(vi.mocked(loadLaneFacts)).not.toHaveBeenCalled();
    expect(state.current.lanes.size).toBe(0);
    expect(state.current.loading).toBe(false);
    expect(state.current.error).toBeNull();
  });

  it("reads the analysis main and reference timeframes in the given order", async () => {
    vi.mocked(loadLaneFacts).mockResolvedValue(result(["4h", "1h"], ["1d"]));

    const { result: state } = renderHook(() =>
      useLaneFacts({ symbol: "BTCUSDT", timeframes: ["4h", "1h", "1d"], enabled: true }),
    );

    await waitFor(() => expect(state.current.loading).toBe(false));
    expect(vi.mocked(loadLaneFacts)).toHaveBeenCalledWith(
      expect.objectContaining({ symbol: "BTCUSDT", timeframes: ["4h", "1h", "1d"] }),
    );
    expect([...state.current.lanes.keys()]).toEqual(["4h", "1h"]);
    expect(state.current.unavailable).toEqual(["1d"]);
  });

  it("clears the previous read when the tab closes again", async () => {
    vi.mocked(loadLaneFacts).mockResolvedValue(result(["1h"]));
    const { result: state, rerender } = renderHook(
      ({ enabled }: { enabled: boolean }) => useLaneFacts({ symbol: "BTCUSDT", timeframes: ["1h"], enabled }),
      { initialProps: { enabled: true } },
    );
    await waitFor(() => expect(state.current.lanes.size).toBe(1));

    rerender({ enabled: false });

    expect(state.current.lanes.size).toBe(0);
    expect(state.current.unavailable).toEqual([]);
    expect(state.current.loading).toBe(false);
  });

  it("reports a failed read instead of leaving a stale lane on screen", async () => {
    vi.mocked(loadLaneFacts).mockRejectedValue(new Error("boom"));

    const { result: state } = renderHook(() => useLaneFacts({ symbol: "BTCUSDT", timeframes: ["1h"], enabled: true }));

    await waitFor(() => expect(state.current.error).not.toBeNull());
    expect(state.current.error === null ? "" : formatErrorFact(state.current.error)).toContain("客观背景");
    expect(state.current.lanes.size).toBe(0);
    expect(state.current.loading).toBe(false);
  });
});
