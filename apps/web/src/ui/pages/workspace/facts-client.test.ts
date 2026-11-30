import { beforeEach, describe, expect, it, vi } from "vitest";

import { fetchGatewayJson } from "@/ui/lib/gateway-client";
import { loadLaneFacts } from "./facts-client";

vi.mock("@/ui/lib/gateway-client", () => ({
  fetchGatewayJson: vi.fn(),
}));

const mockedFetch = vi.mocked(fetchGatewayJson);

describe("loadLaneFacts", () => {
  beforeEach(() => mockedFetch.mockReset());

  it("maps the per-timeframe envelope into lane facts", async () => {
    mockedFetch.mockResolvedValue({
      items: [
        {
          timeframe: "1h",
          as_of: "2026-10-20T00:00:00Z",
          data_source: "live",
          levels: [
            {
              kind: "poc",
              price: "100",
              time: "2026-10-20T00:00:00Z",
              window_start: "2026-10-01T00:00:00Z",
              window_end: "2026-10-20T00:00:00Z",
              window_bars: 600,
              value_area_pct: 0.71,
              state: null,
            },
          ],
          unavailable_levels: ["vah", "val"],
          candle_signals: [{ name: "doji", active: true, direction: "none" }],
        },
      ],
      unavailable: ["4h"],
    });

    const result = await loadLaneFacts({ symbol: "BTCUSDT", timeframes: ["1h", "4h"] });

    expect(result.unavailable).toEqual(["4h"]);
    expect(result.lanes.get("1h")).toMatchObject({
      timeframe: "1h",
      asOf: "2026-10-20T00:00:00Z",
      dataSource: "live",
      unavailableLevels: ["vah", "val"],
    });
    expect(result.lanes.get("1h")?.levels[0]?.kind).toBe("poc");
    expect(mockedFetch.mock.calls[0]?.[0]).toContain("/api/v1/market/symbol/BTCUSDT/facts");
    expect(mockedFetch.mock.calls[0]?.[0]).toContain("timeframes=1h");
    expect(mockedFetch.mock.calls[0]?.[0]).toContain("timeframes=4h");
  });
});
