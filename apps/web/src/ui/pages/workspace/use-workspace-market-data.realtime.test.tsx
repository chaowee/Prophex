import { act, renderHook, waitFor } from "@testing-library/react";
import { factText } from "@/ui/testing/error-fact-assertions";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  loadMarketChart: vi.fn(),
  loadMarketDetail: vi.fn(),
  loadSettings: vi.fn(),
}));

const streamMock = vi.hoisted(() => ({
  captured: null as ((event: Record<string, unknown>) => void) | null,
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

import { useWorkspaceMarketData } from "./use-workspace-market-data";
import { chartWindowBars } from "./workspace-controller-utils";

const chartResponse = (points: Array<Record<string, unknown>>) => ({
  symbol: "BTCUSDT",
  timeframe: "1h",
  points,
  data_source: "live",
  market_available: true,
  status_message: null,
  snapshot_at: null,
});

const detailResponse = {
  symbol: "BTCUSDT",
  header: { title: "BTCUSDT", meta: "" },
  market: { price: "100", badges: [], levels: [] },
  data_source: "live",
  market_available: true,
  status_message: null,
  snapshot_at: null,
};

const point = (ts: string, close = "100") => ({
  ts,
  open: "100",
  high: "102",
  low: "99",
  close,
  volume: "10",
});

const makeOptions = () => ({ isActive: true, selectedSymbolId: "BTCUSDT", warmupBars: 0 });

const liveEvent = (ts: string, close: string) => ({
  type: "kline",
  symbol: "BTCUSDT",
  timeframe: "1h",
  event_at: ts,
  point: point(ts, close),
});

/**
 * 实时那一根的"跳跃"档：事件领先窗口右端一格以上（短暂流中断、队列丢事件都会这样）时，
 * 丢弃这一根并**对账一次**——读库（fill=false 的本地读）把窗口对回当下，且**不切跟随态、不搬窗口**。
 */
describe("useWorkspaceMarketData realtime self-heal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    streamMock.captured = null;
    mocks.loadSettings.mockResolvedValue({
      system: { language: "zh-CN" },
    });
    mocks.loadMarketDetail.mockResolvedValue(detailResponse);
    streamMock.useMarketStream.mockReturnValue({
      status: "connected",
      subscribeChart: streamMock.subscribeChart,
    });
    streamMock.subscribeChart.mockImplementation(
      ({ onEvent }: { onEvent: (event: Record<string, unknown>) => void }) => {
        streamMock.captured = onEvent;
        return () => {};
      },
    );
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("asks the gateway for the latest window once when a live bar jumps a gap", async () => {
    const newest = [point("2026-07-19T00:00:00Z"), point("2026-07-19T01:00:00Z")];
    const older = [point("2026-07-18T23:00:00Z")];
    mocks.loadMarketChart.mockImplementation((_symbol: string, _timeframe: string, options?: { endTime?: string }) =>
      Promise.resolve(chartResponse(options?.endTime ? older : newest)),
    );

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(2));
    await act(async () => {
      await result.current.loadOlderBars();
    });
    // 进入浏览由视口上报：取数本身不再推导跟随态。
    await act(async () => {
      result.current.setViewportFollowing(false);
    });
    // 已经在浏览历史（窗口 = [07-18T23:00, 07-19T00:00, 07-19T01:00]）。
    expect(result.current.hasNewerBars).toBe(true);
    mocks.loadMarketChart.mockClear();

    await act(async () => {
      streamMock.captured?.(liveEvent("2026-07-19T04:00:00Z", "104"));
    });

    // 一次对账，**不带 endTime**（要的是库的最新一屏，不是更早的历史），且是本地读。
    expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1);
    expect(mocks.loadMarketChart.mock.calls[0]?.[2]).not.toHaveProperty("endTime");
    expect(mocks.loadMarketChart.mock.calls[0]?.[2]).toHaveProperty("fill", false);
    // 对账把窗口对到库的当下，但**不动跟随态**（视口与裁剪方向仍归用户）。
    expect(result.current.hasNewerBars).toBe(true);
    // 用户正在读的那一段还在最旧那头——这正是"不搬窗口"的证据。
    expect(result.current.chart?.points[0]?.ts).toBe("2026-07-18T23:00:00Z");

    // 同一根跳跃 K 线的盘中高频逐笔帧在本地库尚未推进时只对账一次，避免每秒数次刷爆本地接口；
    // 当下一根新 K 线开盘（jumpKey 前进）时，允许在新周期边界再次对账。
    await act(async () => {
      streamMock.captured?.(liveEvent("2026-07-19T04:00:00Z", "105"));
    });
    expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1);

    await act(async () => {
      streamMock.captured?.(liveEvent("2026-07-19T05:00:00Z", "106"));
    });
    expect(mocks.loadMarketChart).toHaveBeenCalledTimes(2);
  });

  it("treats a single-bar window as a jump, since no interval can be derived", async () => {
    mocks.loadMarketChart.mockResolvedValue(chartResponse([point("2026-07-19T00:00:00Z")]));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(1));
    mocks.loadMarketChart.mockClear();

    await act(async () => {
      streamMock.captured?.(liveEvent("2026-07-19T01:00:00Z", "101"));
    });

    expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1);
    expect(result.current.chart?.points).toHaveLength(1);
  });

  /**
   * 现价只由一个入口写：`@ticker` 与 `@kline` 两条流谁后到谁算。图例那根成形 K 线与顶部
   * 现价因此落在**同一帧**上——里现价只听 ticker（实测约 2 秒一条），最多落后主图 2 秒。
   */
  it("moves the price on the same frame the chart draws, even when that bar is dropped", async () => {
    mocks.loadMarketChart.mockResolvedValue(chartResponse([point("2026-07-19T00:00:00Z", "100")]));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.detail?.market.price).toBe("100"));

    await act(async () => {
      streamMock.captured?.(liveEvent("2026-07-19T00:00:00Z", "101.5"));
    });
    expect(result.current.livePriceStore.getSnapshot()).toBe("101.5");

    // 窗口只有一根 ⇒ 判不出间隔，那一根按"跳跃"丢弃并触发一次自愈；**价照落**——
    // 被丢掉的那一根本身的收盘价依然是当下现价。
    await act(async () => {
      streamMock.captured?.(liveEvent("2026-07-19T09:00:00Z", "103.25"));
    });
    expect(result.current.chart?.points).toHaveLength(1);
    expect(result.current.livePriceStore.getSnapshot()).toBe("103.25");
  });

  it("merges a frame whose ts uses the stream serialization into the REST-keyed window", async () => {
    // 生产事故的形状：REST 窗口的 ts 是 `…Z`，实时帧是 `…+00:00`。不归一的话，同一根 K
    // 被当成两根，帧被插到旧键前、窗口右端冻在旧键上，而每次合并都"成功"——图冻、读数说实时。
    mocks.loadMarketChart.mockResolvedValue(chartResponse([point("2026-07-19T00:00:00Z", "100")]));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(1));

    await act(async () => {
      streamMock.captured?.({
        type: "kline",
        symbol: "BTCUSDT",
        timeframe: "1h",
        event_at: "2026-07-19T00:00:05Z",
        point: point("2026-07-19T00:00:00+00:00", "101.25"),
      });
    });

    expect(result.current.chart?.points).toHaveLength(1);
    expect(result.current.chart?.points[0]?.ts).toBe("2026-07-19T00:00:00Z");
    expect(result.current.chart?.points[0]?.close).toBe("101.25");
  });

  it("does not yank the window on a reconnect once the viewport has left the right edge", async () => {
    // 这条钉的是 根因："在不在跟随"由**加载路径**推导，于是"到库首空手而归 /
    // 请求失败 / 回补被挡"这几种情况下，用户明明在看历史却被判在跟随——一次重连就把视口整窗
    // 换到当下。判据是视口位置，所以这一档学得到。
    const newest = [point("2026-07-19T00:00:00Z"), point("2026-07-19T01:00:00Z")];
    mocks.loadMarketChart.mockResolvedValue(chartResponse(newest));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(2));

    await act(async () => {
      result.current.setViewportFollowing(false);
    });
    expect(result.current.hasNewerBars).toBe(true);

    mocks.loadMarketChart.mockClear();
    await act(async () => {
      streamMock.captured?.({ type: "connection", status: "disconnected" });
      streamMock.captured?.({ type: "connection", status: "connected" });
    });

    expect(mocks.loadMarketChart).not.toHaveBeenCalled();
    expect(result.current.chart?.points).toHaveLength(2);
  });

  it("offers more history at the window budget, and stops only when the server has nothing older", async () => {
    // 到预算只是"窗口往左滑一格"，不是用户可见的边界：服务端还有更早的，那就照取不误。
    // （旧实现在这里回答"没有更早的了"，把"客户端不再加载"说成了"库里没有"。）
    const budget = chartWindowBars(0);
    const atBudget = Array.from({ length: budget }, (_, index) =>
      point(new Date(Date.UTC(2026, 0, 1, 0, index)).toISOString()),
    );
    mocks.loadMarketChart
      .mockResolvedValueOnce(chartResponse(atBudget))
      .mockResolvedValue(chartResponse([point("2025-12-31T23:00:00Z")]));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(budget));
    // 用户滚到左缘（视口上报）：从那以后窗口按「保最旧」裁，新取的这一段才留得住。
    await act(async () => {
      result.current.setViewportFollowing(false);
    });

    await act(async () => {
      expect((await result.current.loadOlderBars()).hasMore).toBe(true);
    });

    // 窗最旧一根已经退到那根之后：服务端只把边界那一根还回来 → 这才是"真的没有更早了"。
    await act(async () => {
      const outcome = await result.current.loadOlderBars();
      expect(outcome.points).toHaveLength(0);
      expect(outcome.hasMore).toBe(false);
    });
  });

  /**
   * 「重试」要打回**同一处**。它一律重载最新窗口：点一下，那句"历史 K 线加载失败"
   * 就被刷新成功清掉了，而缺的那一段历史根本没再取——读数说问题解决了，问题还在。
   */
  it("retries the history segment that failed instead of the latest window", async () => {
    const newest = [point("2026-07-19T00:00:00Z"), point("2026-07-19T01:00:00Z")];
    mocks.loadMarketChart.mockImplementation((_symbol: string, _timeframe: string, options?: { endTime?: string }) =>
      options?.endTime ? Promise.reject(new Error("offline")) : Promise.resolve(chartResponse(newest)),
    );

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(2));
    await act(async () => {
      await result.current.loadOlderBars();
    });
    expect(factText(result.current.chartRefreshMessage)).toContain("历史");

    mocks.loadMarketChart.mockClear();
    await act(async () => {
      result.current.retryChartFailure();
    });

    expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1);
    expect(mocks.loadMarketChart.mock.calls[0]?.[2]).toHaveProperty("endTime");
  });

  it("retries the latest window when that is what failed", async () => {
    mocks.loadMarketChart.mockRejectedValue(new Error("offline"));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(factText(result.current.chartRefreshMessage)).toContain("K 线这次没取到"));

    mocks.loadMarketChart.mockClear();
    await act(async () => {
      result.current.retryChartFailure();
    });

    expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1);
    expect(mocks.loadMarketChart.mock.calls[0]?.[2]).not.toHaveProperty("endTime");
  });

  it("reconciles once on entering chart-stalled state instead of re-polling every second", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(new Date("2026-07-19T04:00:00Z"));
    const staleCached = [point("2026-07-19T00:00:00Z"), point("2026-07-19T01:00:00Z")];
    mocks.loadMarketChart.mockResolvedValue(chartResponse(staleCached));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(2));

    // 先并入一根相邻帧让 chartAdvancedAt 有基线，随后推进到跨越 5s 停帧阈值并连续推送多秒盘中帧。
    const withClosed = [...staleCached, point("2026-07-19T02:00:00Z", "102")];
    mocks.loadMarketChart.mockResolvedValue(chartResponse(withClosed));
    await act(async () => {
      streamMock.captured?.({
        type: "kline",
        symbol: "BTCUSDT",
        timeframe: "1h",
        event_at: "2026-07-19T04:00:00Z",
        point: point("2026-07-19T02:00:00Z", "102"),
      });
    });
    mocks.loadMarketChart.mockClear();

    for (const sec of [6, 7, 8, 9, 10, 11]) {
      const padded = String(sec).padStart(2, "0");
      await act(async () => {
        vi.setSystemTime(new Date(`2026-07-19T04:00:${padded}Z`));
        vi.advanceTimersByTime(1_000);
        streamMock.captured?.({
          type: "kline",
          symbol: "BTCUSDT",
          timeframe: "1h",
          event_at: `2026-07-19T04:00:${padded}Z`,
          point: point("2026-07-19T04:00:00Z", String(100 + sec)),
        });
      });
    }

    // 首次跳格 + 首次进入 stalled 各最多对账一次，后续连续多秒盘中帧零额外请求。
    expect(mocks.loadMarketChart.mock.calls.length).toBeLessThanOrEqual(2);
  });
});
