import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ fetchGatewayJson: vi.fn() }));

vi.mock("@/ui/lib/gateway-client", () => ({ fetchGatewayJson: mocks.fetchGatewayJson }));

import { reorderWatchlistSymbols } from "./watchlist-client";

describe("reorderWatchlistSymbols", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.fetchGatewayJson.mockResolvedValue({ items: [], total: 0 });
  });

  it("puts the whole order to the reorder endpoint as an idempotent write", async () => {
    await reorderWatchlistSymbols(["SOLUSDT", "BTCUSDT"]);

    // 整表替换：重发同一份顺序不会产生第二次效果，所以网络丢响应时可以安全重试。
    expect(mocks.fetchGatewayJson).toHaveBeenCalledWith("/api/v1/watchlist/order", {
      method: "PUT",
      body: JSON.stringify({ symbols: ["SOLUSDT", "BTCUSDT"] }),
      retry: true,
    });
  });

  it("returns the list the gateway sent after applying the order", async () => {
    mocks.fetchGatewayJson.mockResolvedValue({ items: [{ symbol: "SOLUSDT" }], total: 1 });

    await expect(reorderWatchlistSymbols(["SOLUSDT"])).resolves.toEqual([{ symbol: "SOLUSDT" }]);
  });
});
