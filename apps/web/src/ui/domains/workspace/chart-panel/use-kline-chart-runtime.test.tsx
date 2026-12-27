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

describe("useKlineChartRuntime", () => {
  setupRuntimeTest({ klinechartsMock, chart, subscribed: chartMock.subscribed });

  it("initializes the chart once and applies the first context", () => {
    renderRuntime({ ...baseOptions, klineData: [bar(1_000)] });

    expect(klinechartsMock.init).toHaveBeenCalledTimes(1);
    expect(chart.setSymbol).toHaveBeenCalledWith({
      ticker: "BTCUSDT",
      pricePrecision: 2,
      volumePrecision: 2,
    });
    expect(chart.setPeriod).toHaveBeenCalledWith({ type: "hour", span: 1 });
    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.scrollToRealTime).toHaveBeenCalled();
    expect(chart.setDataLoader).toHaveBeenCalledTimes(1);
  });

  it("applies the stored right margin under the 80% cap", () => {
    renderRuntime({ ...baseOptions, rightMarginPercent: 20, klineData: [bar(1_000)] });

    expect(chart.setMaxOffsetRightDistance).toHaveBeenCalledWith(768);
    expect(chart.setOffsetRightDistance).toHaveBeenCalledWith(192);
    // 先放宽上限再落偏移；反了的话 20% 会被旧上限压掉。
    expect(chart.setMaxOffsetRightDistance.mock.invocationCallOrder[0]!).toBeLessThan(
      chart.setOffsetRightDistance.mock.invocationCallOrder[0]!,
    );
  });

  it("appends a trailing realtime bar without resetting the chart", () => {
    const bar1 = bar(1_000);
    const bar2 = bar(2_000, 101);
    const { rerender } = renderRuntime({ ...baseOptions, klineData: [bar1] });

    const received: KLineData[] = [];
    loader().subscribeBar?.({ callback: (next) => received.push(next) });
    chart.resetData.mockClear();
    rerenderRuntime(rerender, { ...baseOptions, klineData: [bar1, bar2] });

    expect(received).toEqual([bar2]);
    expect(chart.resetData).not.toHaveBeenCalled();
  });

  it("treats a same-timestamp revision as an incremental update", () => {
    const bar1 = bar(1_000);
    const revised = bar(2_000, 105);
    const { rerender } = renderRuntime({ ...baseOptions, klineData: [bar1, bar(2_000)] });
    chart.resetData.mockClear();

    rerenderRuntime(rerender, { ...baseOptions, klineData: [bar1, revised] });

    expect(chart.resetData).not.toHaveBeenCalled();
  });

  it("switches context by resetting the chart and clearing pending bars", () => {
    const { rerender } = renderRuntime({ ...baseOptions, klineData: [bar(1_000)] });
    chart.resetData.mockClear();

    rerenderRuntime(rerender, { ...baseOptions, timeframe: "4h", klineData: [bar(4_000)] });

    expect(chart.setPeriod).toHaveBeenCalledWith({ type: "hour", span: 4 });
    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.scrollToRealTime).toHaveBeenCalled();
  });

  it("tells klinecharts it may load older bars, but never newer ones while following the live edge", () => {
    renderRuntime({ ...baseOptions, klineData: [bar(1_000)] });

    const callback = vi.fn();
    act(() => loader().getBars?.({ type: "init", callback }));

    // 跟随中（右端就是当下）：backward 必须是 false——置 true 会让 klinecharts 在贴住右边缘时
    // 无休止地索要"更新"，而那条路径我们并不提供数据。
    expect(callback).toHaveBeenCalledWith([bar(1_000)], { forward: true, backward: false });
  });

  it("loads the newest window when the user reaches the right edge", () => {
    // 判据只认"平移回程"：宽度不变 + 右端从数据区外回到/越过末端。
    const loadNewerBars = vi.fn();
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 1, realFrom: 0, realTo: 1 });
    const { rerender } = renderRuntime({
      ...baseOptions,
      klineData: [bar(500), bar(1_000)],
      hasNewerBars: true,
      loadNewerBars,
    });
    chart.getDataList.mockReturnValue([bar(500), bar(1_000)]);

    expect(chart.subscribeAction).toHaveBeenCalledWith("onScroll", expect.any(Function));
    // 缩放单独喂右侧留白，不参与回程判断。
    expect(chart.subscribeAction).toHaveBeenCalledWith("onZoom", expect.any(Function));
    // 缩放不算回程：`onVisibleRangeChange` 不再订阅——订了它，滚轮放大也会把回程的门打开。
    expect(chart.subscribeAction).not.toHaveBeenCalledWith("onVisibleRangeChange", expect.any(Function));

    // 不在右缘：反复滚动也不触发。
    act(() => syncRightEdge());
    expect(loadNewerBars).not.toHaveBeenCalled();

    // 平移到右缘（宽度 1 不变、右端被引擎钳到列表长度 2）：一次拖动连着滚很多帧，只该叫一次。
    chart.getVisibleRange.mockReturnValue({ from: 1, to: 2, realFrom: 1, realTo: 2 });
    act(() => {
      syncRightEdge();
      syncRightEdge();
    });
    expect(loadNewerBars).toHaveBeenCalledTimes(1);

    // 回到最新（React 侧把窗口换掉 → hasNewerBars 翻回 false）解开重入闩锁，之后照样叫得动。
    rerenderRuntime(rerender, {
      ...baseOptions,
      klineData: [bar(1_000), bar(2_000)],
      hasNewerBars: false,
      loadNewerBars,
    });
    rerenderRuntime(rerender, {
      ...baseOptions,
      klineData: [bar(500), bar(1_000)],
      hasNewerBars: true,
      loadNewerBars,
    });
    chart.getDataList.mockReturnValue([bar(500), bar(1_000)]);
    // 先平移离开右缘，再平移回去——第二次才是"回程"。
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 1, realFrom: 0, realTo: 1 });
    act(() => syncRightEdge());
    chart.getVisibleRange.mockReturnValue({ from: 1, to: 2, realFrom: 1, realTo: 2 });
    act(() => syncRightEdge());
    expect(loadNewerBars).toHaveBeenCalledTimes(2);
  });

  it("does not treat a zoom that widens the range to the edge as a return", () => {
    const loadNewerBars = vi.fn();
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 1, realFrom: 0, realTo: 1 });
    renderRuntime({ ...baseOptions, klineData: [bar(500), bar(1_000)], hasNewerBars: true, loadNewerBars });
    chart.getDataList.mockReturnValue([bar(500), bar(1_000)]);
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 2, realFrom: 0, realTo: 2 });
    act(() => syncRightEdge());

    expect(loadNewerBars).not.toHaveBeenCalled();
  });

  it("does not ask for newer bars while following or when the edge is not reached", () => {
    const loadNewerBars = vi.fn();
    renderRuntime({ ...baseOptions, klineData: [bar(500), bar(1_000)], loadNewerBars });
    chart.getDataList.mockReturnValue([bar(500), bar(1_000)]);
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 1, realFrom: 0, realTo: 1 });

    // 跟随中（hasNewerBars=false）：右端就是当下，滚到边缘也没什么可取的。
    act(() => syncRightEdge());
    expect(loadNewerBars).not.toHaveBeenCalled();
  });

  it("answers a backward request by signalling a reload instead of appending bars", async () => {
    const loadNewerBars = vi.fn();
    renderRuntime({ ...baseOptions, klineData: [bar(500), bar(1_000)], hasNewerBars: true, loadNewerBars });

    const callback = vi.fn();
    await act(async () => {
      loader().getBars?.({ type: "backward", timestamp: 1_000, callback });
    });

    expect(loadNewerBars).toHaveBeenCalledTimes(1);
    // 这里不增量回补：引擎自己的列表只增不减，右边补几根解决不了左边那段过时数据。
    // 真的重载在 React 侧，所以如实回答"没有新 K 线可以给你"（fail-safe 仍然是 forward 开着）。
    expect(callback).toHaveBeenCalledWith([], { forward: true, backward: false });
  });

  it("rebuilds and stops at the live edge when that reload lands", async () => {
    const loadNewerBars = vi.fn();
    const { rerender } = renderRuntime({
      ...baseOptions,
      klineData: [bar(500), bar(1_000)],
      hasNewerBars: true,
      loadNewerBars,
    });
    await act(async () => {
      loader().getBars?.({ type: "backward", timestamp: 1_000, callback: vi.fn() });
    });
    chart.resetData.mockClear();
    chart.scrollToRealTime.mockClear();
    chart.scrollToTimestamp.mockClear();

    rerenderRuntime(rerender, {
      ...baseOptions,
      klineData: [bar(1_000), bar(2_000)],
      hasNewerBars: false,
      loadNewerBars,
    });

    // "回到最新"是回到当下：整表重建 + 停在最右边，而不是回到可视区间中点。
    expect(chart.resetData).toHaveBeenCalled();
    expect(chart.scrollToRealTime).toHaveBeenCalled();
    expect(chart.scrollToTimestamp).not.toHaveBeenCalled();
  });

  it("keeps the toolbar's return intent through an interleaved prepend, then stops at the latest", () => {
    const browsing = { ...baseOptions, klineData: [bar(500), bar(1_000)], hasNewerBars: true };
    const { rerender } = renderRuntime(browsing);
    rerenderRuntime(rerender, { ...browsing, returnToLatestToken: 1 });
    // 往返里先落一段更早的历史（前插）：它不该把意图冲掉（旧写法正是在这里丢的，实测按了没反应）。
    const prepended = { ...baseOptions, klineData: [bar(400), bar(500), bar(1_000)], hasNewerBars: true };
    rerenderRuntime(rerender, prepended);
    chart.scrollToRealTime.mockClear();
    rerenderRuntime(rerender, { ...baseOptions, klineData: [bar(1_000), bar(2_000)], hasNewerBars: false });
    expect(chart.scrollToRealTime).toHaveBeenCalled();
  });

  it("answers a forward request with the older batch the loader returns", async () => {
    const loadOlderBars = vi.fn(async () => ({ bars: [bar(500)], hasMore: false }));
    renderRuntime({ ...baseOptions, klineData: [bar(1_000)], loadOlderBars });

    const callback = vi.fn();
    await act(async () => {
      loader().getBars?.({ type: "forward", timestamp: 1_000, callback });
    });

    expect(loadOlderBars).toHaveBeenCalledTimes(1);
    expect(callback).toHaveBeenCalledWith([bar(500)], { forward: false, backward: false });
  });

  it("still answers a forward request when the loader rejects", async () => {
    // klinecharts 在等回调期间把 _loading 置了 true，且只在自己的回调里清除：漏调一次，
    // 往后所有自动加载都会被永久卡住。所以失败也必须回调，而且要把门留着（forward: true）。
    const loadOlderBars = vi.fn(async () => {
      throw new Error("network down");
    });
    renderRuntime({ ...baseOptions, klineData: [bar(1_000)], loadOlderBars });

    const callback = vi.fn();
    await act(async () => {
      loader().getBars?.({ type: "forward", timestamp: 1_000, callback });
    });

    expect(callback).toHaveBeenCalledWith([], { forward: true, backward: false });
  });

  it("keeps the chart's own prepend, and feeds a right-shift instead of rebuilding", async () => {
    const initial = Array.from({ length: 10 }, (_, index) => bar(1_000 + index));
    const loadOlderBars = vi.fn(async () => ({ bars: [bar(500)], hasMore: true }));
    const { rerender } = renderRuntime({ ...baseOptions, klineData: initial, loadOlderBars });

    const callback = vi.fn();
    await act(async () => {
      loader().getBars?.({ type: "forward", timestamp: 1_000, callback });
    });
    // 回调带了旧数据：klinecharts 已经把这一批并进它自己的列表了。
    expect(callback).toHaveBeenCalledWith([bar(500)], { forward: true, backward: false });

    const received: KLineData[] = [];
    loader().subscribeBar?.({ callback: (next) => received.push(next) });
    chart.resetData.mockClear();
    rerenderRuntime(rerender, { ...baseOptions, klineData: [bar(500), ...initial], loadOlderBars });
    // React 数组只是前面长了一截 → 不重载（重载会重建整表、指标全部重算，白费前插）。
    expect(chart.resetData).not.toHaveBeenCalled();

    chart.resetData.mockClear();
    chart.scrollToRealTime.mockClear();
    rerenderRuntime(rerender, {
      ...baseOptions,
      klineData: initial.map((item) => bar(item.timestamp + 1)),
      loadOlderBars,
    });
    // 窗口整体右移（最旧一根被挤掉）在 是尾段延伸：前端平移 1 根 + 右端追加 1 根，
    // 不重建——旧行为（整表重建 + 左端锚还原）正是"刷新后视口跳一屏"的来源。
    expect(chart.resetData).not.toHaveBeenCalled();
    expect(received).toEqual([bar(1_010)]);
  });

  it("only raises the price precision within the same context", () => {
    const { rerender } = renderRuntime({ ...baseOptions, dataPricePrecision: 2, klineData: [bar(1_000)] });
    chart.setSymbol.mockClear();

    rerenderRuntime(rerender, { ...baseOptions, dataPricePrecision: 4, klineData: [bar(1_000)] });
    expect(chart.setSymbol).toHaveBeenCalledWith({
      ticker: "BTCUSDT",
      pricePrecision: 4,
      volumePrecision: 2,
    });

    chart.setSymbol.mockClear();
    rerenderRuntime(rerender, { ...baseOptions, dataPricePrecision: 2, klineData: [bar(1_000)] });
    expect(chart.setSymbol).not.toHaveBeenCalled();
  });

  it("disposes the chart instance on unmount", () => {
    const { unmount } = renderRuntime({ ...baseOptions, klineData: [bar(1_000)] });

    unmount();

    expect(chart.unsubscribeAction).toHaveBeenCalledWith("onScroll", expect.any(Function));
    expect(chart.unsubscribeAction).not.toHaveBeenCalledWith("onVisibleRangeChange", expect.any(Function));
    expect(klinechartsMock.dispose).toHaveBeenCalledWith(chart);
  });
});
