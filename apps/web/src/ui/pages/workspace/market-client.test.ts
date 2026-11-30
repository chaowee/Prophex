import { beforeEach, describe, expect, it, vi } from "vitest";

const { fetchGatewayJson } = vi.hoisted(() => ({ fetchGatewayJson: vi.fn() }));

vi.mock("@/ui/lib/gateway-client", () => ({ fetchGatewayJson }));

import { CHART_REQUEST_TIMEOUT_MS, loadMarketChart } from "./market-client";

describe("loadMarketChart", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    fetchGatewayJson.mockResolvedValue({ data: { points: [] } });
  });

  it("gives every chart window the long request budget", async () => {
    // 网关的一次图表读取会顺带补数；全局 30s 会先替它判死。
    await loadMarketChart("BTCUSDT", "15m");

    expect(fetchGatewayJson).toHaveBeenCalledWith(expect.stringContaining("timeframe=15m"), {
      signal: undefined,
      timeoutMs: CHART_REQUEST_TIMEOUT_MS,
    });
  });

  it("only sends fill when the caller names it", async () => {
    await loadMarketChart("BTCUSDT", "1h", { fill: false });
    expect(fetchGatewayJson.mock.calls.at(-1)?.[0]).toContain("fill=false");

    await loadMarketChart("BTCUSDT", "1h");
    expect(fetchGatewayJson.mock.calls.at(-1)?.[0]).not.toContain("fill=");
  });

  it("lets a caller pass a different budget and an end time", async () => {
    await loadMarketChart("BTCUSDT", "4h", {
      endTime: "2026-07-18T00:00:00.000Z",
      timeoutMs: 5_000,
    });

    const [url, init] = fetchGatewayJson.mock.calls.at(-1) as [string, { timeoutMs: number }];
    expect(url).toContain("end_time=2026-07-18T00%3A00%3A00.000Z");
    expect(init.timeoutMs).toBe(5_000);
  });
});
