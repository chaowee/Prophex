import { act } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { KLineData } from "klinecharts";

const klinechartsMock = vi.hoisted(() => ({
  dispose: vi.fn(),
  init: vi.fn(),
  registerIndicator: vi.fn(),
  registerOverlay: vi.fn(),
}));

const chartMock = vi.hoisted(() => ({
  chart: {
    createIndicator: vi.fn(() => true),
    // 引擎自己的 K 线列表：可视区间的索引属于它，锚点也从它取（不是 React 数组）。
    getDataList: vi.fn((): KLineData[] => []),
    getVisibleRange: vi.fn(() => ({ from: 0, to: 99, realFrom: 0, realTo: 99 })),
    getSize: vi.fn(() => ({ width: 960, height: 540, left: 0, right: 0, top: 0, bottom: 0 })),
    getOffsetRightDistance: vi.fn(() => 48),
    overrideIndicator: vi.fn(() => true),
    removeIndicator: vi.fn(),
    resetData: vi.fn(),
    resize: vi.fn(),
    scrollToDataIndex: vi.fn(),
    scrollToRealTime: vi.fn(),
    scrollToTimestamp: vi.fn(),
    setBarSpace: vi.fn(),
    setDataLoader: vi.fn(),
    setMaxOffsetRightDistance: vi.fn(),
    setOffsetRightDistance: vi.fn(),
    setPeriod: vi.fn(),
    setStyles: vi.fn(),
    setSymbol: vi.fn(),
    subscribeAction: vi.fn(),
    unsubscribeAction: vi.fn(),
  },
  // 订阅到的动作回调：klinecharts 侧"滚到右边缘"就用它们来模拟。
  subscribed: new Map<string, Set<() => void>>(),
}));

vi.mock("klinecharts", () => klinechartsMock);

import { bar, baseOptions, createRuntimeTestHelpers, setupRuntimeTest } from "./chart-runtime-test-harness";

const chart = chartMock.chart;
const { loader, renderRuntime, rerenderRuntime, syncRightEdge } = createRuntimeTestHelpers(chart, chartMock.subscribed);

/**
 * 同上下文"数据被换掉"之后的视口还原与免重建路径。
 *
 * 跟随 / 浏览的报入只能靠一帧真实的 onScroll（运行时在回调里读引擎可视区间），
 * 所以每条浏览态用例都先摆好可视区间再 `syncRightEdge`。
 */
describe("useKlineChartRuntime: viewport restore & tail updates", () => {
  setupRuntimeTest({ klinechartsMock, chart, subscribed: chartMock.subscribed });

  const hundredBars = Array.from({ length: 100 }, (_, index) => bar(10_000 + index));

  function reportBrowsing() {
    chart.getVisibleRange.mockReturnValue({ from: 10, to: 90, realFrom: 10, realTo: 90 });
    act(() => syncRightEdge());
  }

  it("restores the visible right-edge anchor by index when browsing through a full reset", () => {
    const { rerender } = renderRuntime({ ...baseOptions, klineData: hundredBars });
    // 可视区间的索引属于**引擎自己**的列表：锚点从那里取，不从 React 数组按同一索引取。
    chart.getDataList.mockReturnValue(hundredBars);
    reportBrowsing();
    chart.resetData.mockClear();
    chart.scrollToTimestamp.mockClear();
    chart.scrollToDataIndex.mockClear();
    chart.scrollToRealTime.mockClear();

    // 同长度平移窗：锚（右端那根 10_089）仍在窗口里，尾段 50 根超过喂入上限 → 走整表重建。
    const next = Array.from({ length: 100 }, (_, index) => bar(10_050 + index));
    rerenderRuntime(rerender, { ...baseOptions, klineData: next });

    expect(chart.resetData).toHaveBeenCalled();
    // `scrollToTimestamp(最左锚)` 是 修掉的旧语义（它会把锚贴到右缘、视口左移一屏）。
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
    // 新窗口里锚 10_089 在第 39 根：贴回右缘,宽度不变,视口逐根复原。
    expect(chart.scrollToDataIndex).toHaveBeenCalledWith(39);
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
  });

  it("stays put when a rebuild lands while following the live edge", () => {
    const { rerender } = renderRuntime({ ...baseOptions, klineData: hundredBars });
    chart.getDataList.mockReturnValue(hundredBars);
    // 可视右端贴住末端（to === barCount）：跟随态（判据）。
    chart.getVisibleRange.mockReturnValue({ from: 10, to: 100, realFrom: 10, realTo: 100 });
    chart.getOffsetRightDistance.mockReturnValue(320);
    act(() => syncRightEdge());
    chart.resetData.mockClear();
    chart.setOffsetRightDistance.mockClear();
    chart.scrollToRealTime.mockClear();
    chart.scrollToDataIndex.mockClear();
    chart.scrollToTimestamp.mockClear();

    rerenderRuntime(rerender, {
      ...baseOptions,
      klineData: Array.from({ length: 100 }, (_, index) => bar(10_050 + index)),
    });

    // 重建后显式恢复当前留白；任何滚动调用都会把视口搬走——一概不发。
    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.setOffsetRightDistance).toHaveBeenLastCalledWith(320);
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
    expect(chart.scrollToDataIndex).not.toHaveBeenCalled();
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
  });

  it("falls back to realtime when the anchor is missing from the new window", () => {
    const { rerender } = renderRuntime({ ...baseOptions, klineData: hundredBars });
    chart.getDataList.mockReturnValue(hundredBars);
    reportBrowsing();
    chart.resetData.mockClear();
    chart.scrollToRealTime.mockClear();
    chart.scrollToDataIndex.mockClear();

    // 整窗被换到完全另一段（重试/显式回程的整窗替换）:锚必不在新窗口——
    // 显式回当下,与 React 侧已置跟随一致;绝不隐式落到窗口起点。
    rerenderRuntime(rerender, {
      ...baseOptions,
      klineData: Array.from({ length: 100 }, (_, index) => bar(50_000 + index)),
    });

    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.scrollToRealTime).toHaveBeenCalled();
    expect(chart.scrollToDataIndex).not.toHaveBeenCalled();
  });

  it("redeems 「回到最新」 when the stream kept the right end current", () => {
    const loadNewerBars = vi.fn();
    const browsing = { ...baseOptions, klineData: [bar(500), bar(1_000)], hasNewerBars: true, loadNewerBars };
    const { rerender } = renderRuntime(browsing);
    chart.getDataList.mockReturnValue(browsing.klineData);
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 1, realFrom: 0, realTo: 1 });
    act(() => syncRightEdge());

    rerenderRuntime(rerender, { ...browsing, returnToLatestToken: 1 });
    expect(loadNewerBars).toHaveBeenCalledTimes(1);

    chart.resetData.mockClear();
    chart.scrollToRealTime.mockClear();
    chart.scrollToDataIndex.mockClear();
    // 流活着的时候,浏览期间窗口右端被实时追加推到当下:刷新落地时右端持平(1000 → 1000)
    // 是常态,不是"重载没发生"——严格的 > 让「回到最新」静默失败( 实测)。
    rerenderRuntime(rerender, { ...browsing, klineData: [bar(600), bar(1_000)], hasNewerBars: false });

    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.scrollToRealTime).toHaveBeenCalled();
    expect(chart.scrollToDataIndex).not.toHaveBeenCalled();
  });

  it("feeds a tail extension through the realtime channel instead of rebuilding", () => {
    const { rerender } = renderRuntime({ ...baseOptions, klineData: hundredBars });
    chart.getDataList.mockReturnValue(hundredBars);
    chart.getVisibleRange.mockReturnValue({ from: 10, to: 100, realFrom: 10, realTo: 100 });
    act(() => syncRightEdge());

    const received: KLineData[] = [];
    loader().subscribeBar?.({ callback: (next) => received.push(next) });
    chart.resetData.mockClear();
    chart.scrollToRealTime.mockClear();

    // 前端平移 20 根(预算裁剪) + 右端追加 15 根:不重建,尾段走实时通道。
    const next = [
      ...Array.from({ length: 80 }, (_, index) => bar(10_020 + index)),
      ...Array.from({ length: 15 }, (_, index) => bar(10_100 + index)),
    ];
    rerenderRuntime(rerender, { ...baseOptions, klineData: next });

    expect(chart.resetData).not.toHaveBeenCalled();
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
    expect(received).toEqual(Array.from({ length: 15 }, (_, index) => bar(10_100 + index)));
  });

  it("swallows a refresh that only trims the front (no append, no rebuild)", () => {
    const { rerender } = renderRuntime({ ...baseOptions, klineData: hundredBars });
    chart.getDataList.mockReturnValue(hundredBars);
    chart.getVisibleRange.mockReturnValue({ from: 10, to: 100, realFrom: 10, realTo: 100 });
    act(() => syncRightEdge());

    const received: KLineData[] = [];
    loader().subscribeBar?.({ callback: (next) => received.push(next) });
    chart.resetData.mockClear();

    rerenderRuntime(rerender, { ...baseOptions, klineData: hundredBars.slice(20) });

    expect(chart.resetData).not.toHaveBeenCalled();
    expect(received).toEqual([]);
  });

  it("rebuilds when the appended tail exceeds the feed cap, staying put while following", () => {
    const { rerender } = renderRuntime({ ...baseOptions, klineData: hundredBars });
    chart.getDataList.mockReturnValue(hundredBars);
    chart.getVisibleRange.mockReturnValue({ from: 10, to: 100, realFrom: 10, realTo: 100 });
    act(() => syncRightEdge());
    chart.resetData.mockClear();
    chart.scrollToRealTime.mockClear();
    chart.scrollToDataIndex.mockClear();

    // 40 根缺口(> 30 根喂入上限,长时间断流后的重连):整表重建一次,跟随态下原地落地。
    const next = [...hundredBars, ...Array.from({ length: 40 }, (_, index) => bar(10_100 + index))];
    rerenderRuntime(rerender, { ...baseOptions, klineData: next });

    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
    expect(chart.scrollToDataIndex).not.toHaveBeenCalled();
  });

  it("rebuilds on a middle rewrite (gap-heal shape) instead of feeding the tail", () => {
    const { rerender } = renderRuntime({ ...baseOptions, klineData: hundredBars });
    chart.getDataList.mockReturnValue(hundredBars);
    chart.getVisibleRange.mockReturnValue({ from: 10, to: 100, realFrom: 10, realTo: 100 });
    act(() => syncRightEdge());
    chart.resetData.mockClear();

    // 中段被改写(断档自愈补洞也是同形):不属于尾段延伸,整表重建。
    const next = [...hundredBars.slice(0, 50), bar(9_999), ...hundredBars.slice(51)];
    rerenderRuntime(rerender, { ...baseOptions, klineData: next });

    expect(chart.resetData).toHaveBeenCalled();
  });

  it("sheds the engine's overshoot after the drift account crosses a window", () => {
    // 跟随态刷新的真实形状:窗口长度不变,前端裁 d 根、右端进 d 根。超量账逐趟累计,
    // 攒够一窗(这里用 40 根的小窗)才 shed 一次。
    const window = Array.from({ length: 40 }, (_, index) => bar(10_000 + index));
    const { rerender } = renderRuntime({ ...baseOptions, klineData: window });
    chart.getDataList.mockReturnValue(window);
    chart.getVisibleRange.mockReturnValue({ from: 10, to: 40, realFrom: 10, realTo: 40 });
    act(() => syncRightEdge());
    chart.resetData.mockClear();
    chart.scrollToRealTime.mockClear();
    chart.scrollToDataIndex.mockClear();
    chart.scrollToTimestamp.mockClear();

    // 两趟平移(各 15 根):账 15、30,都 ≤ 一窗 → 只喂尾段,不重建。
    rerenderRuntime(rerender, {
      ...baseOptions,
      klineData: Array.from({ length: 40 }, (_, index) => bar(10_015 + index)),
    });
    expect(chart.resetData).not.toHaveBeenCalled();
    rerenderRuntime(rerender, {
      ...baseOptions,
      klineData: Array.from({ length: 40 }, (_, index) => bar(10_030 + index)),
    });
    expect(chart.resetData).not.toHaveBeenCalled();

    // 第三趟:账 45 > 一窗 → shed 重建一次,跟随态下原地落地。
    rerenderRuntime(rerender, {
      ...baseOptions,
      klineData: Array.from({ length: 40 }, (_, index) => bar(10_045 + index)),
    });
    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
    expect(chart.scrollToDataIndex).not.toHaveBeenCalled();
  });

  it("sheds the engine's overshoot after about a window of prepends, restoring the viewport", async () => {
    // 引擎的列表只增不减（forward 是裸 concat），React 侧按预算裁：攒够一个窗口就重建一次。
    const window = Array.from({ length: 100 }, (_, index) => bar(10_000 + index));
    const batch1 = Array.from({ length: 60 }, (_, index) => bar(9_000 + index));
    const batch2 = Array.from({ length: 60 }, (_, index) => bar(8_000 + index));
    const batches = [batch1, batch2];
    const loadOlderBars = vi.fn(async () => ({ bars: batches.shift() ?? [], hasMore: true }));
    const { rerender } = renderRuntime({ ...baseOptions, klineData: window, loadOlderBars });

    // 第一批：引擎里多出 60 根，而 React 窗口只有 100 根 → 还不到 shed 的时候。
    await act(async () => {
      loader().getBars?.({ type: "forward", timestamp: 10_000, callback: vi.fn() });
    });
    chart.resetData.mockClear();
    rerenderRuntime(rerender, { ...baseOptions, klineData: [...batch1, ...window.slice(0, 40)], loadOlderBars });
    // 前插走的是引擎自己的那条路：视口不跳，也不重建。
    expect(chart.resetData).not.toHaveBeenCalled();

    // 第二批：引擎里累计 120 根 > 一个窗口（100 根）→ 整表重建一次，锚点取**引擎列表**里
    // 可视区间**右端**那一根。引擎此刻比 React 窗口多出 20 根旧数据（index 0-19 是差集）：
    // 锚点索引必须落在引擎的坐标里，落进 React 数组就会指到一段屏幕上根本没有的 K 线。
    await act(async () => {
      loader().getBars?.({ type: "forward", timestamp: 9_000, callback: vi.fn() });
    });
    const engineList = [...batch1, ...window.slice(0, 40), ...batch2];
    chart.getDataList.mockReturnValue(engineList);
    // 可视区间的起点刻意不落在 React 窗口的中点：中点锚定会取到另一根，
    // 这样"锚点是否来自引擎坐标"就有唯一答案。
    chart.getVisibleRange.mockReturnValue({ from: 10, to: 29, realFrom: 10, realTo: 29 });
    act(() => syncRightEdge());
    chart.resetData.mockClear();
    chart.scrollToDataIndex.mockClear();
    rerenderRuntime(rerender, { ...baseOptions, klineData: [...batch2, ...batch1.slice(0, 40)], loadOlderBars });

    expect(chart.resetData).toHaveBeenCalledTimes(1);
    // 引擎列表第 28 根（9_028）在新窗口的第 88 根:贴回右缘。
    expect(chart.scrollToDataIndex).toHaveBeenCalledWith(88);
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
  });

  it("keeps browsing when a failed return-to-latest is followed by a prepend", async () => {
    // 「回到最新」失败（网关对过期快照会很快回 503）时刻下的标记会活到下一次数据变化，
    // 而"用户又往左取了一段"的末尾恰好等于当前末尾：只靠右端判据，标记会一直活着，
    // 直到后一次真的更新的数据出现才把他按回最右边。这里钉住两件事：标记**当场**被清掉
    //（所以后来那段真的更新的数据不会触发"回到最新"），而且这次前插本身没有被按到最右边。
    const browsing = [bar(500), bar(1_000)];
    const older = [bar(400), bar(500), bar(1_000)];
    const loadNewerBars = vi.fn();
    const { rerender } = renderRuntime({ ...baseOptions, klineData: browsing, hasNewerBars: true, loadNewerBars });

    await act(async () => {
      loader().getBars?.({ type: "backward", timestamp: 1_000, callback: vi.fn() });
    });
    chart.getDataList.mockReturnValue(older);
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 2, realFrom: 0, realTo: 2 });
    act(() => syncRightEdge());
    chart.resetData.mockClear();
    chart.scrollToRealTime.mockClear();
    chart.scrollToTimestamp.mockClear();
    chart.scrollToDataIndex.mockClear();

    rerenderRuntime(rerender, { ...baseOptions, klineData: older, hasNewerBars: true, loadNewerBars });

    // 没有"回到最新"：视口仍然锚在原来那段（不是被按到最右边）。
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
    // 浏览态重建走右端锚还原:锚(可视右端那根 500,to-1)在新窗口的第 1 根。
    expect(chart.scrollToDataIndex).toHaveBeenCalledWith(1);

    // 标记已经在上面那次前插落地时清掉：后一段**真的更新**的数据不会再触发"回到最新"。
    chart.resetData.mockClear();
    chart.scrollToRealTime.mockClear();
    rerenderRuntime(rerender, {
      ...baseOptions,
      klineData: [bar(1_000), bar(2_000)],
      hasNewerBars: true,
      loadNewerBars,
    });
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
  });

  it("redeems 「回到最新」 even when refreshed window has identical timestamps (in-window left drag)", () => {
    const loadNewerBars = vi.fn();
    const onViewportFollowingChange = vi.fn();
    const bars = [bar(500), bar(1_000)];
    const browsing = {
      ...baseOptions,
      klineData: bars,
      hasNewerBars: true,
      loadNewerBars,
      onViewportFollowingChange,
    };
    const { rerender } = renderRuntime(browsing);
    chart.getDataList.mockReturnValue(bars);
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 1, realFrom: 0, realTo: 1 });
    act(() => syncRightEdge());

    rerenderRuntime(rerender, { ...browsing, returnToLatestToken: 1 });
    expect(loadNewerBars).toHaveBeenCalledTimes(1);

    chart.resetData.mockClear();
    chart.scrollToRealTime.mockClear();
    // 新拷贝但每根时间戳完全相同：此前会被 `isRealtimeContinuation` 提前短路而吞掉「回到最新」。
    rerenderRuntime(rerender, {
      ...browsing,
      returnToLatestToken: 1,
      klineData: [bar(500), bar(1_000)],
      hasNewerBars: false,
    });

    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.scrollToRealTime).toHaveBeenCalled();
    expect(onViewportFollowingChange).toHaveBeenLastCalledWith(true);
  });

  it("walks forward slice-by-slice without reporting atLatest when right edge is trimmed", () => {
    const loadNewerBars = vi.fn();
    const onViewportFollowingChange = vi.fn();
    const slice1 = [bar(1_000), bar(2_000)];
    const opts = {
      ...baseOptions,
      klineData: slice1,
      hasNewerBars: true,
      hasTrimmedRightEdge: true,
      loadNewerBars,
      onViewportFollowingChange,
    };
    const { rerender } = renderRuntime(opts);
    chart.getDataList.mockReturnValue(slice1);
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 1, realFrom: 0, realTo: 1 });
    act(() => syncRightEdge());
    onViewportFollowingChange.mockClear();

    // 在历史切片内向右平推到切片末端（to === barCount）：因为 `hasTrimmedRightEdge=true`，
    // 绝不谎报 `atLatest=true`（不擦除顺推游标），而是触发下一段顺推切片加载。
    chart.getVisibleRange.mockReturnValue({ from: 1, to: 2, realFrom: 1, realTo: 2 });
    act(() => syncRightEdge());
    expect(onViewportFollowingChange).not.toHaveBeenCalledWith(true);
    expect(loadNewerBars).toHaveBeenCalledTimes(1);

    // 顺推切片落地（超过 30 根尾段喂入上限，走重建）：视口锚定在旧切片末尾 `2_000`，不直跳实时末根。
    chart.resetData.mockClear();
    chart.scrollToRealTime.mockClear();
    chart.scrollToDataIndex.mockClear();
    const slice2 = [bar(1_000), bar(2_000), ...Array.from({ length: 40 }, (_, idx) => bar(3_000 + idx))];
    rerenderRuntime(rerender, { ...opts, klineData: slice2 });

    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.scrollToDataIndex).toHaveBeenCalledWith(1);
    expect(chart.scrollToRealTime).not.toHaveBeenCalled();
  });
});
