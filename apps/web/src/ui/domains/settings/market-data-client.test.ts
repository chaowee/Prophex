import { beforeEach, describe, expect, it, vi } from "vitest";

const { fetchGatewayJson } = vi.hoisted(() => ({ fetchGatewayJson: vi.fn() }));

// 只换请求函数：`GatewayRequestError` 必须是**真身**——`downloadConflictJobId` 靠 `instanceof`
// 认它，用一个同名假类会让这条用例证明不了任何事。
vi.mock("@/ui/lib/gateway-client", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/lib/gateway-client")>()),
  fetchGatewayJson,
}));

import { GatewayRequestError } from "@/ui/lib/gateway-client";
import {
  cancelMarketDataDownload,
  downloadConflictJobId,
  isMarketDownloadFinished,
  loadActiveMarketDataDownload,
  loadMarketDataCoverage,
  loadMarketDataDownload,
  probeMarketDataEarliestKnown,
  startMarketDataDownload,
} from "./market-data-client";

const coverageRow = {
  symbol: "BTCUSDT",
  file_bytes: null,
  timeframes: [
    {
      timeframe: "1h",
      covered_from: null,
      covered_to: null,
      missing_bars: null,
      earliest_known_epoch: null,
    },
  ],
};

describe("market data client", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });

  it("unwraps coverage and keeps the three-state fields unmapped", async () => {
    fetchGatewayJson.mockResolvedValueOnce({ items: [coverageRow], total: 1 });

    await expect(loadMarketDataCoverage()).resolves.toEqual([coverageRow]);
    // 字段名与网关逐字对应：`file_bytes` / `missing_bars` / `earliest_known_epoch` 的 null 分别是
    // "还没有库文件""无法判定""上游起点尚未确认"——前端改一次名就会与"0 字节""缺 0 根"混成同一个值。
    expect(fetchGatewayJson).toHaveBeenNthCalledWith(1, "/api/v1/market-data/coverage", undefined);
  });

  it("posts a preset depth as exactly one key", async () => {
    fetchGatewayJson.mockResolvedValueOnce({ data: { job_id: "dl_1", status: "pending", entries: [] } });

    await startMarketDataDownload({
      symbols: ["BTCUSDT"],
      timeframes: ["1h", "4h"],
      depth: { preset: "3y" },
    });

    expect(fetchGatewayJson).toHaveBeenNthCalledWith(1, "/api/v1/market-data/downloads", {
      method: "POST",
      body: JSON.stringify({ symbols: ["BTCUSDT"], timeframes: ["1h", "4h"], depth: { preset: "3y" } }),
    });
  });

  it("posts a custom bar count as the bars form of depth", async () => {
    fetchGatewayJson.mockResolvedValueOnce({ data: { job_id: "dl_1", status: "pending", entries: [] } });

    await startMarketDataDownload({ symbols: ["BTCUSDT"], timeframes: ["1h"], depth: { bars: 5000 } });

    expect(fetchGatewayJson.mock.calls[0]?.[1]?.body).toBe(
      JSON.stringify({ symbols: ["BTCUSDT"], timeframes: ["1h"], depth: { bars: 5000 } }),
    );
  });

  it("polls and cancels with an encoded job id", async () => {
    fetchGatewayJson.mockResolvedValue({ data: { job_id: "dl 1", status: "running", entries: [] } });

    await expect(loadMarketDataDownload("dl 1")).resolves.toEqual({
      job_id: "dl 1",
      status: "running",
      entries: [],
    });
    await cancelMarketDataDownload("dl 1");

    expect(fetchGatewayJson).toHaveBeenNthCalledWith(1, "/api/v1/market-data/downloads/dl%201", undefined);
    expect(fetchGatewayJson).toHaveBeenNthCalledWith(2, "/api/v1/market-data/downloads/dl%201/cancel", {
      method: "POST",
    });
  });

  it("reads the active download from its own path, and null as a conclusion", async () => {
    fetchGatewayJson.mockResolvedValueOnce({ data: { job_id: "dl_3", status: "running", entries: [] } });

    await expect(loadActiveMarketDataDownload()).resolves.toEqual({
      job_id: "dl_3",
      status: "running",
      entries: [],
    });
    // 路径必须照抄：`active` 也是一条能被路由匹配上的路径，写错了会去查一个叫 active 的任务。
    expect(fetchGatewayJson).toHaveBeenNthCalledWith(1, "/api/v1/market-data/downloads/active", undefined);

    // 没有任务在跑时网关回的是 `null` —— 那是一个结论，不是失败，调用方要能原样拿到它。
    const controller = new AbortController();
    fetchGatewayJson.mockResolvedValueOnce({ data: null });

    await expect(loadActiveMarketDataDownload({ signal: controller.signal })).resolves.toBeNull();
    expect(fetchGatewayJson).toHaveBeenNthCalledWith(2, "/api/v1/market-data/downloads/active", {
      signal: controller.signal,
    });
  });

  it("posts an earliest-known probe for one key, and keeps 没问到 as its own answer", async () => {
    fetchGatewayJson.mockResolvedValueOnce({
      data: {
        symbol: "BTCUSDT",
        timeframe: "1w",
        probed: false,
        probed_earliest_epoch: null,
        earliest_known_epoch: 1_567_382_400_000,
      },
    });

    const result = await probeMarketDataEarliestKnown({ symbol: "BTCUSDT", timeframe: "1w" });

    expect(fetchGatewayJson).toHaveBeenNthCalledWith(1, "/api/v1/market-data/earliest-known", {
      method: "POST",
      body: JSON.stringify({ symbol: "BTCUSDT", timeframe: "1w" }),
      // 一次上游探测允许比全局 30s 更久：网关那侧还有自己的读超时与重试。
      timeoutMs: 120_000,
    });
    // `probed=false` 原样透出：它是"这次没问到"，不是"上游没有更旧的"；台账里的值不动、照常给。
    expect(result.probed).toBe(false);
    expect(result.earliest_known_epoch).toBe(1_567_382_400_000);
  });

  it("counts only done, failed and cancelled as finished", () => {
    expect(isMarketDownloadFinished("pending")).toBe(false);
    expect(isMarketDownloadFinished("running")).toBe(false);
    expect(isMarketDownloadFinished("done")).toBe(true);
    expect(isMarketDownloadFinished("failed")).toBe(true);
    // 取消是"请求"：状态要到网关真的收工才变 cancelled，所以这里它必须算终态。
    expect(isMarketDownloadFinished("cancelled")).toBe(true);
  });

  it("reads the running job id out of the gateway's 409 so the caller can adopt it", async () => {
    fetchGatewayJson.mockRejectedValueOnce(
      new GatewayRequestError("已有下载任务在跑：dl_7。本次请求没有开始新的下载，可以用这个 id 查询它的进度。", {
        status: 409,
        kind: "unknown",
        detail: { job_id: "dl_7" },
      }),
    );

    const failure = await startMarketDataDownload({
      symbols: ["BTCUSDT"],
      timeframes: ["1h"],
      depth: { bars: 24 },
    }).catch((error: unknown) => error);

    // 409 带 id 才是"接管"；别的失败一律交给 describeGatewayError 照服务端原话说。
    expect(downloadConflictJobId(failure)).toBe("dl_7");
    expect(
      downloadConflictJobId(new GatewayRequestError("交易对不在自选中：DOGEUSDT", { status: 400, kind: "unknown" })),
    ).toBeNull();
    expect(
      downloadConflictJobId(new GatewayRequestError("已有下载任务在跑", { status: 409, kind: "unknown" })),
    ).toBeNull();
    expect(downloadConflictJobId(new Error("boom"))).toBeNull();
  });
});
