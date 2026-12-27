import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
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

vi.mock("@/ui/domains/workspace/market-client", () => ({
  loadMarketChart: mocks.loadMarketChart,
  loadMarketDetail: mocks.loadMarketDetail,
}));

vi.mock("@/ui/domains/settings/settings-client", () => ({
  loadSettings: mocks.loadSettings,
}));

// 只替掉那个 hook：整模块替换会连纯函数一起抹掉（模块每多一个导出，本测试就得多改一次）。
vi.mock("@/ui/streams/market-stream-context", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/ui/streams/market-stream-context")>()),
  useMarketStream: streamMock.useMarketStream,
}));

import { applyUiPreferencesSnapshot, readUiPreferenceRaw } from "@/ui/lib/ui-preferences-store";

import { useWorkspaceMarketData } from "./use-workspace-market-data";
import { chartWindowBars } from "./workspace-controller-utils";

const chartResponse = (points: Array<Record<string, unknown>>, timeframe = "1h", dataSource = "live") => ({
  symbol: "BTCUSDT",
  timeframe,
  points,
  data_source: dataSource,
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

/** 每用例各自 new 一份基础入参（工厂）：不用共享常量夹具——想覆盖就传 overrides，别再 spread 共享对象。 */
const makeOptions = (overrides?: { isActive?: boolean; selectedSymbolId?: string; warmupBars?: number }) => ({
  isActive: true,
  selectedSymbolId: "BTCUSDT",
  warmupBars: 0,
  ...overrides,
});

function setupStream() {
  // 默认"流是活的"：帧靠 captured 直送，断流兜底轮询（1s 一拍的本机读）只在点名断流的用例
  // 里才该跑——开着它，精确计数会被轮询的并发取数打乱。
  streamMock.useMarketStream.mockReturnValue({ status: "connected", subscribeChart: streamMock.subscribeChart });
}

describe("useWorkspaceMarketData", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    applyUiPreferencesSnapshot({});
    streamMock.captured = null;
    mocks.loadSettings.mockResolvedValue({
      system: { language: "zh-CN" },
    });
    // 详情不是这些用例的主角：给一个能取到的默认值，只有关心它的用例才覆盖（见"实时价解除失败态"）。
    mocks.loadMarketDetail.mockResolvedValue(detailResponse);
    setupStream();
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

  it("loads chart and detail on mount and wires the stream subscription", async () => {
    mocks.loadMarketChart.mockResolvedValue(chartResponse([point("2026-07-19T00:00:00Z")]));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));

    expect(mocks.loadMarketChart).toHaveBeenCalled();
    expect(mocks.loadMarketDetail).toHaveBeenCalled();
    expect(streamMock.subscribeChart).toHaveBeenCalledWith(
      expect.objectContaining({ symbol: "BTCUSDT", timeframe: "1h" }),
    );
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(1));
    expect(result.current.detail?.symbol).toBe("BTCUSDT");
    expect(result.current.outputLanguage).toBe("zh-CN");
  });

  // 「这次问不到」与「这台网关没有」那两格，以及网关恢复后的那次重读，现在由
  // `use-gateway-settings.test.tsx` 直接对着那个 hook 测（读取本身已搬出本文件的主角）。

  it("gates stream events on following: klines, snapshots and reconnects", async () => {
    // "库"是会前进的：实时帧写进它（帧本来就来自库的流），对账取的是它当时的最新一屏。
    const storeBars = [point("2026-07-19T00:00:00Z"), point("2026-07-19T01:00:00Z")];
    const older = [point("2026-07-18T23:00:00Z")];
    // 带 endTime 的是往左取历史，没有的是最新窗口（首次加载、对账、回到最新共用它）。
    mocks.loadMarketChart.mockImplementation((_symbol: string, _timeframe: string, options?: { endTime?: string }) =>
      Promise.resolve(chartResponse(options?.endTime ? older : storeBars)),
    );

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(2));
    expect(result.current.hasNewerBars).toBe(false);

    const live = {
      type: "kline",
      symbol: "BTCUSDT",
      timeframe: "1h",
      event_at: "2026-07-19T02:00:00Z",
      point: point("2026-07-19T02:00:00Z", "101"),
    };
    const connect = async () => {
      await act(async () => {
        streamMock.captured?.({ type: "connection", status: "disconnected" });
        streamMock.captured?.({ type: "connection", status: "connected" });
      });
    };

    // 跟随中：这颗实时 K 线就接在窗口右端；同一根也进库（帧来自库的流）。
    await act(async () => {
      streamMock.captured?.(live);
    });
    expect(result.current.chart?.points).toHaveLength(3);
    expect(result.current.chart?.points.at(-1)?.close).toBe("101");
    storeBars.push(point("2026-07-19T02:00:00Z", "101"));
    mocks.loadMarketChart.mockClear();
    // 连接建立 = 与库对账一次（本地读）：窗口里已经有库的全部，整窗换过去不丢不缺。
    await connect();
    expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1);
    expect(result.current.chart?.points).toHaveLength(3);

    await act(async () => {
      await result.current.loadOlderBars();
    });
    // 进入浏览：判据是**视口位置**——运行时把"最右那根还在不在屏内"报上来，
    // 取数本身不再推导这件事（到库首空手而归、请求失败时那条推导会判错）。
    await act(async () => {
      result.current.setViewportFollowing(false);
    });
    mocks.loadMarketChart.mockClear();
    const browsing = result.current.chart?.points.length ?? 0;
    // 浏览中投一根**新**的（03:00，与窗口右端 02:00 相邻）：照收——视口由用户控制，数据不停更。
    await act(async () => {
      streamMock.captured?.({
        ...live,
        event_at: "2026-07-19T03:00:00Z",
        point: point("2026-07-19T03:00:00Z", "103"),
      });
    });

    // 浏览中重连不并尾（视口在用户手里）；到达时间照记。
    expect(result.current.chart?.points).toHaveLength(browsing + 1);
    expect(result.current.chart?.points.at(-1)?.close).toBe("103");
    expect(result.current.streamLastEventAt).toBe("2026-07-19T03:00:00Z");
    await connect();
    expect(mocks.loadMarketChart).not.toHaveBeenCalled();
    expect(result.current.streamStatus).toBe("connected");

    // 相隔太远也一样是对账：这一根不并，但读一次库把右端对到当下（fill=false 的本地读）。
    // 库里还没有 08-20 那一段，并回来的窗口不前进——但取数确实发生了，且是本地读。
    await act(async () => {
      streamMock.captured?.({ ...live, point: point("2026-08-20T00:00:00Z", "150") });
    });
    expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1);
    expect(mocks.loadMarketChart.mock.calls[0]?.[2]).toHaveProperty("fill", false);
    expect(result.current.chart?.points).toHaveLength(browsing + 1);

    await act(async () => {
      result.current.loadNewerBars();
    });

    // 回到最新 = 整窗换到库的当下（不是把最新的一段并到浏览窗口后面），跟随状态一起回来。
    await waitFor(() => expect(result.current.hasNewerBars).toBe(false));
    expect(result.current.chart?.points.map((item) => item.ts)).toEqual(storeBars.map((item) => item.ts));

    await act(async () => {
      streamMock.captured?.(live);
    });
    expect(result.current.chart?.points).toHaveLength(storeBars.length);
    expect(result.current.chart?.points.at(-1)?.close).toBe("101");
  });

  it("polls the local snapshot each second only while following the live edge", async () => {
    // 流断开时由兜底轮询把屏对到库的当下：跟随中每秒一次本地读（fill=false），浏览历史时不并尾
    // （视口在用户手里；那条路由「回到最新」按需触发）。
    vi.useFakeTimers();
    streamMock.useMarketStream.mockReturnValue({
      status: "disconnected",
      subscribeChart: streamMock.subscribeChart,
    });
    const newest = [point("2026-07-19T00:00:00Z"), point("2026-07-19T01:00:00Z")];
    // 带 endTime 的是往左取历史，没有的是最新窗口（首次加载与轮询对账共用它）。
    mocks.loadMarketChart.mockImplementation((_symbol: string, _timeframe: string, options?: { endTime?: string }) =>
      Promise.resolve(chartResponse(options?.endTime ? [point("2026-07-18T23:00:00Z")] : newest)),
    );

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    // 先 flush 一次微任务：让挂载请求落地，再走满一秒的轮询节拍。
    await act(async () => {});
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    expect(mocks.loadMarketChart.mock.calls.length).toBeGreaterThan(1);

    await act(async () => {
      await result.current.loadOlderBars();
    });
    // 进入浏览由视口上报，不再由"取没取到一段"推导。
    await act(async () => {
      result.current.setViewportFollowing(false);
    });
    expect(result.current.hasNewerBars).toBe(true);
    const browsing = mocks.loadMarketChart.mock.calls.length;
    const details = mocks.loadMarketDetail.mock.calls.length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_000);
    });
    // 这一轮定时器确实到了点（详情照轮询）：被门挡下的只有"对账"那一次图表请求。
    expect(mocks.loadMarketDetail.mock.calls.length).toBeGreaterThan(details);
    expect(mocks.loadMarketChart.mock.calls.length).toBe(browsing);
  });

  it("scraps an in-flight older batch when a newest window lands", async () => {
    // 新窗口整窗换掉旧窗口时，在飞的那一批更早历史必须作废：它的续段是拿"作废前的最旧一根"
    // 取的，落进新窗口就会在两者之间接出一段客户端根本没有的连续，还会把跟随状态翻回去。
    const newest = [point("2026-07-19T00:00:00Z"), point("2026-07-19T01:00:00Z")];
    const older = [point("2026-07-18T22:00:00Z"), point("2026-07-18T23:00:00Z")];
    let releaseOlder: ((value: unknown) => void) | null = null;
    mocks.loadMarketChart.mockImplementation((_symbol: string, _timeframe: string, options?: { endTime?: string }) =>
      options?.endTime
        ? new Promise((resolve) => {
            releaseOlder = resolve;
          })
        : Promise.resolve(chartResponse(newest)),
    );

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(2));

    // 左滚发起一批历史（在飞，不 await），随后一次"最新窗口"加载落地。
    let browsing: Promise<unknown> | null = null;
    act(() => {
      browsing = result.current.loadOlderBars();
    });
    await act(async () => {
      await result.current.refreshChart(true);
    });
    await act(async () => {
      releaseOlder?.(chartResponse(older));
      await browsing;
    });

    expect(result.current.chart?.points.map((item) => item.ts)).toEqual(newest.map((item) => item.ts));
    expect(result.current.hasNewerBars).toBe(false);
  });

  it("slides the window left when loading more history: keeps the oldest, drops the newest", async () => {
    const budget = chartWindowBars(0);
    const initial = Array.from({ length: budget }, (_, index) =>
      point(new Date(Date.UTC(2026, 0, 1, 0, index)).toISOString()),
    );
    const older = Array.from({ length: 300 }, (_, index) =>
      point(new Date(Date.UTC(2025, 11, 31, 23, index - 300)).toISOString()),
    );
    mocks.loadMarketChart.mockResolvedValueOnce(chartResponse(initial)).mockResolvedValue(chartResponse(older));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(budget));

    let added = 0;
    let hasMore = false;
    // 真实顺序：用户先滚（视口离开最右，运行时据此上报），加载器随后才被引擎叫起来。
    // 裁哪一端看的就是这个信号：往回看时保最旧。
    await act(async () => {
      result.current.setViewportFollowing(false);
    });
    await act(async () => {
      const outcome = await result.current.loadOlderBars();
      added = outcome.points.length;
      hasMore = outcome.hasMore;
    });

    // 预算不是"更早历史"的边界：窗口整体左滑，总量不涨——最新那 300 根被挤出去（用户在看旧的）。
    const points = result.current.chart?.points ?? [];
    expect(points).toHaveLength(budget);
    expect(points[0]?.ts).toBe(older[0]?.ts);
    expect(points.at(-1)?.ts).toBe(initial[budget - 300 - 1]?.ts);
    // 返回的是"这次新增的点"，供 klinecharts 自己前插。
    expect(added).toBe(300);
    expect(hasMore).toBe(true);
  });

  it('answers "not read yet" before any data has landed, and never asks for history', async () => {
    // 首屏还没落地时锚点为空：这时**不该**发请求，回答也必须是"还没取"（`hasMore: true`），
    // 不是"没有更早的"——后者会让反馈条宣称"历史到头"，而实情是我们还没开始取。
    mocks.loadMarketChart.mockImplementation(() => new Promise(() => {}));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    mocks.loadMarketChart.mockClear();

    let hasMore = false;
    await act(async () => {
      hasMore = (await result.current.loadOlderBars()).hasMore;
    });

    expect(mocks.loadMarketChart).not.toHaveBeenCalled();
    expect(hasMore).toBe(true);
  });

  it('says the first-load failure as "not read", never as the empty-period wording', async () => {
    // 窗口里一份数据都没有时，"显示上一份数据"是句空话——所以那句**不许**出现。
    // 但"不设任何消息"也不行：面板的空态那时会说"当前周期还没有可展示的行情"，那是把一次
    // 读失败说成一句结论。两条都不许，于是这里给的是"这次没取到"那句（`loadFailed` 让空态
    // 换标题，见 `buildEmptyState`）。
    // 首次挂载有两条请求（本地首帧 + 完整窗口）：两条都失败才是"这一屏没取到"。
    mocks.loadMarketChart.mockRejectedValueOnce(new Error("boom")).mockRejectedValueOnce(new Error("boom"));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(mocks.loadMarketChart).toHaveBeenCalled());
    expect(result.current.chart).toBeNull();
    await waitFor(() => expect(factText(result.current.chartRefreshMessage)).toContain("没取到"));
    expect(factText(result.current.chartRefreshMessage)).not.toContain("上一份");

    // 有过一份数据之后，同一句话才是实话：那次刷新失败确实只是"还是上一份"。
    mocks.loadMarketChart.mockResolvedValueOnce(chartResponse([point("2026-07-19T00:00:00Z")]));
    await act(async () => {
      await result.current.refreshChart(true);
    });
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(1));

    mocks.loadMarketChart.mockRejectedValueOnce(new Error("boom"));
    await act(async () => {
      await result.current.refreshChart(true);
    });

    expect(factText(result.current.chartRefreshMessage)).toContain("行情更新失败");
    expect(result.current.chart?.points).toHaveLength(1);
  });

  it("clears a stale detail failure once a live ticker for the symbol arrives", async () => {
    mocks.loadMarketChart.mockResolvedValue(chartResponse([point("2026-07-19T00:00:00Z")]));
    mocks.loadMarketDetail.mockRejectedValueOnce(new Error("Binance live data is unavailable."));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));

    await waitFor(() => expect(result.current.marketError).not.toBeNull());

    await act(async () => {
      streamMock.captured?.({ type: "ticker", symbol: "BTCUSDT", price: "101", change_pct: "1.0" });
    });

    // 收到当前交易对的实时价 = "行情可用"的直接证据，此前那次 detail 失败已过期。
    // 流一旦 connected 就不再有 refreshDetail 轮询，这里是唯一能解除该状态的时机，
    // 否则这个错误会永久滞留、把工作台锁在"行情不可用"。
    expect(result.current.marketError).toBeNull();
  });

  it("excludes the boundary bar from the older batch it hands back", async () => {
    const boundary = "2026-07-19T00:00:00Z";
    const initial = [point(boundary), point("2026-07-19T01:00:00Z")];
    // 服务端窗口是闭区间：endTime 那一根会被再给一次。
    const older = [point("2026-07-18T23:00:00Z"), point(boundary)];
    // 首次挂载两条请求（本地首帧 + 完整窗口）都拿 initial；之后的左滑才是 older。
    mocks.loadMarketChart
      .mockResolvedValueOnce(chartResponse(initial))
      .mockResolvedValueOnce(chartResponse(initial))
      .mockResolvedValue(chartResponse(older));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(2));

    let added: string[] = [];
    await act(async () => {
      added = (await result.current.loadOlderBars()).points.map((item) => item.ts);
    });

    // klinecharts 的 forward 是裸 concat、不去重，所以边界那一根必须由这里剔掉。
    expect(added).toEqual(["2026-07-18T23:00:00Z"]);
  });

  it("tops up history when the indicator warm-up grows", async () => {
    mocks.loadMarketChart.mockResolvedValue(chartResponse([point("2026-07-19T00:00:00Z")]));

    const { result, rerender } = renderHook(
      ({ warmupBars }: { warmupBars: number }) =>
        useWorkspaceMarketData({ isActive: true, selectedSymbolId: "BTCUSDT", warmupBars }),
      { initialProps: { warmupBars: 0 } },
    );
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(1));

    await act(async () => {
      rerender({ warmupBars: 507 });
    });

    // 只补缺口那一段，**不重载整窗**——重载会丢掉已加载的历史与用户的视口位置。
    // 首次挂载有本地首帧 + 完整窗口两条请求，补拉是第三条。
    await waitFor(() => expect(mocks.loadMarketChart).toHaveBeenCalledTimes(3));
    expect(mocks.loadMarketChart.mock.calls[2]?.[2]).toEqual(
      expect.objectContaining({ limit: 507, endTime: "2026-07-19T00:00:00Z" }),
    );
  });

  it("reports a shortfall only once the library's start is known, and only from a live window", async () => {
    // 判据是"请求了 460 根、只拿回 300 根"——直接证据：本地库从更晚的地方开始（或中间有洞）。
    // 这一条与 settings/预算无关（limit 就是 chartRequestLimit(warmupBars)），所以缺口能在用户
    // 还没往左滚之前就如实报出来。往左再取一次空手而归也不会把它抹掉：缺的是"库里没有"。
    const bars = Array.from({ length: 300 }, (_, index) =>
      point(new Date(Date.UTC(2026, 0, 1, 0, index)).toISOString()),
    );
    mocks.loadMarketChart.mockImplementation((_symbol: string, _timeframe: string, options?: { endTime?: string }) =>
      Promise.resolve(chartResponse(options?.endTime ? [point(options.endTime)] : bars)),
    );

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions({ warmupBars: 60 })));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(300));
    expect(result.current.warmupShortfall).toBe(60);

    await act(async () => {
      await result.current.loadOlderBars();
    });
    expect(result.current.warmupShortfall).toBe(60);

    // 同一个判据的另一面：整条预热带（460 = 显示窗口 + 预热）都在窗口里 → 缺口是 0。
    const full = Array.from({ length: 460 }, (_, index) =>
      point(new Date(Date.UTC(2026, 0, 1, 0, index)).toISOString()),
    );
    mocks.loadMarketChart.mockResolvedValue(chartResponse(full));
    await act(async () => {
      await result.current.refreshChart(true);
    });
    expect(result.current.warmupShortfall).toBe(0);

    // 第三面：cached 的屏**不算**证据（可能停更好几天）——只有 live 的短屏才算"库从更晚开始"。
    mocks.loadMarketChart.mockResolvedValue(chartResponse(bars.slice(0, 100), "1h", "cached"));
    const stale = renderHook(() => useWorkspaceMarketData(makeOptions({ warmupBars: 60 })));
    await waitFor(() => expect(stale.result.current.chart?.points).toHaveLength(100));
    expect(stale.result.current.warmupShortfall).toBe(0);
  });

  it("keeps reporting the shortfall for a genuinely short library", async () => {
    // 1w 这种短库：一屏也就百来根，最新窗口本来就取不满。库首是已知的，缺口就是真的。
    const bars = Array.from({ length: 120 }, (_, index) => point(new Date(Date.UTC(2020, 0, 1 + index)).toISOString()));
    mocks.loadMarketChart.mockResolvedValue(chartResponse(bars, "1h"));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions({ warmupBars: 60 })));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(120));
    expect(result.current.warmupShortfall).toBe(60);
  });
});

describe("useWorkspaceMarketData context switch", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    applyUiPreferencesSnapshot({});
    streamMock.captured = null;
    mocks.loadSettings.mockResolvedValue({ system: { language: "zh-CN" } });
    mocks.loadMarketDetail.mockResolvedValue(detailResponse);
    setupStream();
    streamMock.subscribeChart.mockReturnValue(() => {});
  });
  afterEach(() => {
    cleanup();
    applyUiPreferencesSnapshot({});
    vi.useRealTimers();
  });

  it("opens at the saved chart timeframe and writes a change", async () => {
    applyUiPreferencesSnapshot({
      workspace_view: { version: 1, symbol: "BTCUSDT", chartTimeframe: "4h" },
    });
    mocks.loadMarketChart.mockImplementation((_symbol: string, timeframe: string) =>
      Promise.resolve(chartResponse([point("2026-07-19T00:00:00Z")], timeframe)),
    );

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));

    await waitFor(() => {
      expect(result.current.chart?.timeframe).toBe("4h");
      expect(result.current.isLoading).toBe(false);
      expect(result.current.detail).not.toBeNull();
    });
    expect(result.current.timeframe).toBe("4h");
    expect(mocks.loadMarketChart).toHaveBeenCalledWith("BTCUSDT", "4h", expect.anything());

    await act(async () => {
      result.current.setTimeframe("1d");
    });
    await waitFor(() => {
      expect(result.current.chart?.timeframe).toBe("1d");
      expect(result.current.isLoading).toBe(false);
    });
    expect(result.current.timeframe).toBe("1d");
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

    await waitFor(() => {
      expect(result.current.chart?.points).toHaveLength(1);
      expect(result.current.detail).not.toBeNull();
    });
    expect(result.current.chart?.timeframe).toBe("1h");

    await act(async () => {
      resolveFull?.(chartResponse([point("2026-07-19T00:00:00Z"), point("2026-07-19T01:00:00Z")], "1h"));
    });
    await waitFor(() => {
      expect(result.current.chart?.points).toHaveLength(2);
      expect(result.current.isLoading).toBe(false);
    });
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
    await waitFor(() => {
      expect(result.current.chart?.timeframe).toBe("1h");
      expect(result.current.isLoading).toBe(false);
      expect(result.current.detail).not.toBeNull();
    });

    await act(async () => {
      result.current.setTimeframe("4h");
    });

    await waitFor(() => expect(result.current.chart?.timeframe).toBe("4h"));
    expect(result.current.chart?.points).toHaveLength(1);

    await act(async () => {
      resolveFull?.(chartResponse([point("2026-07-19T00:00:00Z"), point("2026-07-19T04:00:00Z")], "4h"));
    });
    await waitFor(() => {
      expect(result.current.chart?.points).toHaveLength(2);
      expect(result.current.isLoading).toBe(false);
    });
  });

  it("ignores a stale chart response after a timeframe switch", async () => {
    let resolveOld: ((value: unknown) => void) | null = null;
    mocks.loadMarketChart.mockImplementation((_symbol: string, timeframe: string, options?: { fill?: boolean }) => {
      if (timeframe === "1h" && options?.fill !== false) {
        return new Promise((resolve) => {
          resolveOld = resolve;
        });
      }
      return Promise.resolve(chartResponse([point("2026-07-19T04:00:00Z")], timeframe));
    });

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(resolveOld).not.toBeNull());
    await act(async () => {
      result.current.setTimeframe("4h");
    });
    await waitFor(() => {
      expect(result.current.chart?.timeframe).toBe("4h");
      expect(result.current.isLoading).toBe(false);
      expect(result.current.detail).not.toBeNull();
    });

    await act(async () => {
      resolveOld?.(chartResponse([point("2026-07-19T00:00:00Z")], "1h"));
    });

    expect(result.current.chart?.timeframe).toBe("4h");
  });
});

describe("useWorkspaceMarketData realtime self-heal", () => {
  const liveEvent = (ts: string, close: string) => ({
    type: "kline",
    symbol: "BTCUSDT",
    timeframe: "1h",
    event_at: ts,
    point: point(ts, close),
  });

  beforeEach(() => {
    vi.resetAllMocks();
    applyUiPreferencesSnapshot({});
    streamMock.captured = null;
    mocks.loadSettings.mockResolvedValue({ system: { language: "zh-CN" } });
    mocks.loadMarketDetail.mockResolvedValue(detailResponse);
    setupStream();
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
    await act(async () => {
      result.current.setViewportFollowing(false);
    });
    expect(result.current.hasNewerBars).toBe(true);
    mocks.loadMarketChart.mockClear();

    await act(async () => {
      streamMock.captured?.(liveEvent("2026-07-19T04:00:00Z", "104"));
    });

    expect(mocks.loadMarketChart).toHaveBeenCalledTimes(1);
    expect(mocks.loadMarketChart.mock.calls[0]?.[2]).not.toHaveProperty("endTime");
    expect(mocks.loadMarketChart.mock.calls[0]?.[2]).toHaveProperty("fill", false);
    expect(result.current.hasNewerBars).toBe(true);
    expect(result.current.chart?.points[0]?.ts).toBe("2026-07-18T23:00:00Z");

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

  it("moves the price on the same frame the chart draws, even when that bar is dropped", async () => {
    mocks.loadMarketChart.mockResolvedValue(chartResponse([point("2026-07-19T00:00:00Z", "100")]));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.detail?.market.price).toBe("100"));

    await act(async () => {
      streamMock.captured?.(liveEvent("2026-07-19T00:00:00Z", "101.5"));
    });
    expect(result.current.livePriceStore.getSnapshot()).toBe("101.5");

    await act(async () => {
      streamMock.captured?.(liveEvent("2026-07-19T09:00:00Z", "103.25"));
    });
    expect(result.current.chart?.points).toHaveLength(1);
    expect(result.current.livePriceStore.getSnapshot()).toBe("103.25");
  });

  it("merges a frame whose ts uses the stream serialization into the REST-keyed window", async () => {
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
    const budget = chartWindowBars(0);
    const atBudget = Array.from({ length: budget }, (_, index) =>
      point(new Date(Date.UTC(2026, 0, 1, 0, index)).toISOString()),
    );
    mocks.loadMarketChart
      .mockResolvedValueOnce(chartResponse(atBudget))
      .mockResolvedValue(chartResponse([point("2025-12-31T23:00:00Z")]));

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await waitFor(() => expect(result.current.chart?.points).toHaveLength(budget));
    await act(async () => {
      result.current.setViewportFollowing(false);
    });

    await act(async () => {
      expect((await result.current.loadOlderBars()).hasMore).toBe(true);
    });

    await act(async () => {
      const outcome = await result.current.loadOlderBars();
      expect(outcome.points).toHaveLength(0);
      expect(outcome.hasMore).toBe(false);
    });
  });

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

    expect(mocks.loadMarketChart.mock.calls.length).toBeLessThanOrEqual(2);
  });

  it("falls back to a full window sync when a deltaOnly tail poll is disjoint from the loaded window", async () => {
    vi.useFakeTimers();
    streamMock.useMarketStream.mockReturnValue({
      status: "disconnected",
      subscribeChart: streamMock.subscribeChart,
    });
    const initialBars = [point("2026-07-19T00:00:00Z"), point("2026-07-19T01:00:00Z")];
    const disjointDelta = [point("2026-07-25T00:00:00Z", "120"), point("2026-07-25T01:00:00Z", "121")];
    const fullReplacement = [
      point("2026-07-24T23:00:00Z", "119"),
      point("2026-07-25T00:00:00Z", "120"),
      point("2026-07-25T01:00:00Z", "121"),
    ];
    let phase: "init" | "disjoint" = "init";
    mocks.loadMarketChart.mockImplementation(
      (_symbol: string, _timeframe: string, options?: { limit?: number; fill?: boolean }) => {
        if (phase === "init") return Promise.resolve(chartResponse(initialBars));
        if (options?.limit === 100 && options?.fill === false) {
          return Promise.resolve(chartResponse(disjointDelta));
        }
        return Promise.resolve(chartResponse(fullReplacement));
      },
    );

    const { result } = renderHook(() => useWorkspaceMarketData(makeOptions()));
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(result.current.chart?.points.map((item) => item.ts)).toEqual(initialBars.map((item) => item.ts));

    phase = "disjoint";
    mocks.loadMarketChart.mockClear();
    await act(async () => {
      vi.advanceTimersByTime(1_000);
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
      await Promise.resolve();
    });

    // 第一次是 100 根增量拉取，发现与旧右端 07-19 不重叠后拒绝拼接，自动回退全窗替换，绝不制造 6 天中部空洞
    expect(mocks.loadMarketChart.mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(mocks.loadMarketChart.mock.calls[0]?.[2]).toMatchObject({ limit: 100, fill: false });
    expect(mocks.loadMarketChart.mock.calls[1]?.[2]?.limit).toBeGreaterThan(100);
    expect(result.current.chart?.points.map((item) => item.ts)).toEqual(fullReplacement.map((item) => item.ts));
  });
});
