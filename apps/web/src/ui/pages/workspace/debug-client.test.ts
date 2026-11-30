import { describe, expect, it, vi } from "vitest";

const { fetchGatewayJson } = vi.hoisted(() => ({ fetchGatewayJson: vi.fn() }));

vi.mock("@/ui/lib/gateway-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/lib/gateway-client")>()),
  fetchGatewayJson,
}));

import { GatewayRequestError } from "@/ui/lib/gateway-client";

import { loadDebugIndicators } from "./debug-client";

const RESPONSE = {
  symbol: "BTCUSDT",
  timeframe: "1h",
  candle_count: 300,
  last_bar_ts: "2026-09-19T00:00:00+00:00",
  ready_count: 24,
  warming_up_count: 2,
  indicators: {},
};

describe("debug indicators client", () => {
  it("asks for the symbol, timeframe and window it was given", async () => {
    fetchGatewayJson.mockResolvedValueOnce({ data: RESPONSE });

    const result = await loadDebugIndicators("BTCUSDT", "4h", 300);

    expect(result).toEqual({ kind: "ok", data: RESPONSE });
    expect(fetchGatewayJson).toHaveBeenCalledWith("/api/v1/debug/indicators/BTCUSDT?timeframe=4h&limit=300", undefined);
  });

  it("quotes the gateway when a 404 explains itself instead of blaming the unmounted route", async () => {
    fetchGatewayJson.mockRejectedValueOnce(
      new GatewayRequestError("未找到交易对 DOGE", { status: 404, kind: "not_found" }),
    );

    await expect(loadDebugIndicators("DOGE", "1h")).resolves.toEqual({
      kind: "unavailable",
      message: "未找到交易对 DOGE",
    });
  });

  it("reads a bare 404 as the route not being mounted", async () => {
    fetchGatewayJson.mockRejectedValueOnce(new GatewayRequestError("Not Found", { status: 404, kind: "not_found" }));

    await expect(loadDebugIndicators("BTCUSDT", "1h")).resolves.toEqual({ kind: "missing" });
  });

  it("keeps the gateway's own sentence for a 503", async () => {
    fetchGatewayJson.mockRejectedValueOnce(
      new GatewayRequestError("本地行情库还没有 BTCUSDT 1h 的 K 线。", {
        status: 503,
        kind: "server",
      }),
    );

    await expect(loadDebugIndicators("BTCUSDT", "1h")).resolves.toEqual({
      kind: "unavailable",
      message: "本地行情库还没有 BTCUSDT 1h 的 K 线。",
    });
  });

  it("falls back to the neutral sentence when the gateway gave nothing displayable", async () => {
    fetchGatewayJson.mockRejectedValueOnce(
      new GatewayRequestError("Internal Server Error", { status: 500, kind: "server" }),
    );

    await expect(loadDebugIndicators("BTCUSDT", "1h")).resolves.toEqual({
      kind: "unavailable",
      message: "指标检查数据暂不可用。",
    });
  });
});
