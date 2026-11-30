import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  loadMarketChart: vi.fn(),
  loadMarketDetail: vi.fn(),
  loadSettings: vi.fn(),
}));

const streamMock = vi.hoisted(() => ({
  subscribeChart: vi.fn(),
  useMarketStream: vi.fn(),
}));

vi.mock("./market-client", () => ({
  loadMarketChart: mocks.loadMarketChart,
  loadMarketDetail: mocks.loadMarketDetail,
}));

vi.mock("../settings/settings-client", () => ({
  loadSettings: mocks.loadSettings,
}));

vi.mock("@/ui/streams/market-stream-context", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/streams/market-stream-context")>()),
  useMarketStream: streamMock.useMarketStream,
}));

import { applyUiPreferencesSnapshot, readUiPreferenceRaw } from "@/ui/lib/ui-preferences-store";

import { useWorkspaceMarketData } from "./use-workspace-market-data";

const chartResponse = (points: Array<Record<string, unknown>>, timeframe = "1h") => ({
  symbol: "BTCUSDT",
  timeframe,
  points,
  data_source: "live",
  market_available: true,
  status_message: null,
  snapshot_at: null,
});

const point = (ts: string, close = "100") => ({
  ts,
  open: "100",
  high: "102",
  low: "99",
  close,
  volume: "10",
});

const makeOptions = () => ({ isActive: true, selectedSymbolId: "BTCUSDT", warmupBars: 0 });

/**
 * 换周期/换交易对时的两个承诺：先画本地首帧，旧上下文的响应落地即作废。
 * 与主测试文件分开是因为这两条盯的是**请求序列**，不是窗口内容的语义。
 */
describe("useWorkspaceMarketData context switch", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.loadSettings.mockResolvedValue({
      system: { language: "zh-CN" },
    });
    mocks.loadMarketDetail.mockResolvedValue({
      symbol: "BTCUSDT",
      header: { title: "BTCUSDT", meta: "" },
      market: { price: "100", badges: [], levels: [] },
      data_source: "live",
      market_available: true,
      status_message: null,
      snapshot_at: null,
    });
    streamMock.useMarketStream.mockReturnValue({
      status: "connected",
      subscribeChart: streamMock.subscribeChart,
    });
    streamMock.subscribeChart.mockReturnValue(() => {});
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("opens at the saved chart timeframe and writes a change", async () => {
    applyUiPreferencesSnapshot({
      workspace_view: { version: 1, symbol: "BTCUSDT", chartTimeframe: "4h" },
    });
    mocks.loadMarketChart.mockResolvedValue(chartResponse([point("2026-07-19T00:00:00Z")], "4h"));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));

    await waitFor(() => expect(result.current.timeframe).toBe("4h"));
    expect(mocks.loadMarketChart).toHaveBeenCalledWith("BTCUSDT", "4h", expect.anything());

    act(() => result.current.setTimeframe("1d"));
    await waitFor(() => expect(result.current.timeframe).toBe("1d"));
    expect(readUiPreferenceRaw("workspace_view")).toEqual({
      version: 1,
      symbol: "BTCUSDT",
      chartTimeframe: "1d",
    });
  });

  it("paints a local first frame on the first mount too", async () => {
    let resolveFull: ((value: unknown) => void) | undefined;
    mocks.loadMarketChart.mockImplementation((_symbol: string, timeframe: string, options?: { fill?: boolean }) => {
      if (options?.fill === false) {
        return Promise.resolve(chartResponse([point("2026-07-19T00:00:00Z")], timeframe));
      }
      return new Promise((resolve) => {
        resolveFull = resolve;
      });
    });

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));

    // 冷启动也先画本地：上一段会话留下的 K 线不必等完整窗口补洞。
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(1));
    expect(result.current.chart?.timeframe).toBe("1h");

    await act(async () => {
      resolveFull?.(chartResponse([point("2026-07-19T00:00:00Z"), point("2026-07-19T01:00:00Z")], "1h"));
    });
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(2));
  });

  it("paints a local first frame while the full window is still in flight", async () => {
    let resolveFull: ((value: unknown) => void) | undefined;
    mocks.loadMarketChart.mockImplementation(
      (_symbol: string, timeframe: string, options?: { fill?: boolean; endTime?: string | null }) => {
        if (options?.fill === false) {
          return Promise.resolve(chartResponse([point("2026-07-19T00:00:00Z")], timeframe));
        }
        if (timeframe === "4h" && !options?.endTime) {
          return new Promise((resolve) => {
            resolveFull = resolve;
          });
        }
        return Promise.resolve(chartResponse([point("2026-07-19T00:00:00Z")], timeframe));
      },
    );

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.timeframe).toBe("1h"));

    await act(async () => {
      result.current.setTimeframe("4h");
    });

    // 纯本地首帧先到：图已经有 4h 数据，完整窗口还在飞。
    await waitFor(() => expect(result.current.chart?.timeframe).toBe("4h"));
    expect(result.current.chart?.points).toHaveLength(1);

    await act(async () => {
      resolveFull?.(chartResponse([point("2026-07-19T00:00:00Z"), point("2026-07-19T04:00:00Z")], "4h"));
    });
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(2));
  });

  it("ignores a stale chart response after a timeframe switch", async () => {
    let resolveOld: ((value: unknown) => void) | null = null;
    mocks.loadMarketChart.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveOld = resolve;
        }),
    );
    mocks.loadMarketChart.mockResolvedValue(chartResponse([point("2026-07-19T04:00:00Z")], "4h"));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await act(async () => {
      result.current.setTimeframe("4h");
    });
    await waitFor(() => expect(mocks.loadMarketChart.mock.calls.length).toBeGreaterThanOrEqual(2));

    // 旧请求现在才返回（序列检查应忽略它）
    await act(async () => {
      resolveOld?.(chartResponse([point("2026-07-19T00:00:00Z")]));
    });

    expect(result.current.chart?.timeframe).toBe("4h");
  });
});
