import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import type { Mock } from "vitest";
import { createElement } from "react";
import type { KLineData } from "klinecharts";

import { useKlineChartRuntime } from "./use-kline-chart-runtime";

/**
 * 运行时测试共享的助手：两个运行时测试文件（use-kline-chart-runtime / .restore）各自用
 * `vi.hoisted` 定义 klinecharts/引擎桩——桩工厂不能引用被测模块链，这是绕开循环的唯一稳妥
 * 写法——再从这里领"以桩为参"的渲染与取数助手。渲染时序（两次 flush）、rAF/尺寸的桩方式
 * 只有这一处定义。
 */

type RuntimeChart = {
  getDataList: Mock<() => KLineData[]>;
  getVisibleRange: Mock<() => { from: number; to: number; realFrom: number; realTo: number }>;
  getSize: Mock<() => { width: number; height: number; left: number; right: number; top: number; bottom: number }>;
  getOffsetRightDistance: Mock<() => number>;
  setDataLoader: Mock<(loader: unknown) => void>;
  subscribeAction: Mock<(type: string, callback: () => void) => void>;
};

export const bar = (timestamp: number, close = 100): KLineData => ({
  timestamp,
  open: 100,
  high: 102,
  low: 99,
  close,
  volume: 10,
});

type RuntimeProps = Parameters<typeof useKlineChartRuntime>[0];

export const baseOptions: RuntimeProps = {
  dataPricePrecision: 2,
  instances: [],
  isActive: true,
  klineData: [],
  language: "zh-CN",
  symbol: "BTCUSDT",
  timeframe: "1h",
  timezone: "Asia/Shanghai",
};

function ChartRuntimeHost({ options }: { options: RuntimeProps }) {
  return createElement("div", { ref: useKlineChartRuntime(options).containerRef });
}

/** 收集式 rAF：真实浏览器中 rAF 回调在下一帧执行，同步 stub 会破坏
 *  enqueueRealtimeBar 的 frameRef 置空时序，必须手动 flush（循环处理嵌套排队帧）。 */
const rafQueue: FrameRequestCallback[] = [];
function flushRaf() {
  while (rafQueue.length) {
    const pending = rafQueue.splice(0);
    for (const callback of pending) callback(performance.now());
  }
}

export function createRuntimeTestHelpers(chart: RuntimeChart, subscribed: Map<string, Set<() => void>>) {
  function loader() {
    return (
      (chart.setDataLoader.mock.calls.at(-1)?.[0] as {
        getBars?: (params: GetBarsParams) => void;
        subscribeBar?: (params: { callback: (bar: KLineData) => void }) => void;
      }) ?? {}
    );
  }

  /** 滚到右边缘：klinecharts 的滚动/视口动作回调（挂载时注册，卸载时解绑）。 */
  function syncRightEdge() {
    for (const callback of subscribed.get("onScroll") ?? []) callback();
  }

  function renderRuntime(options: RuntimeProps) {
    const utils = render(createElement(ChartRuntimeHost, { options }));
    // 订阅在 init 的那一帧里注册；"引擎自己的列表"从挂载起就与传进来的窗口一致，
    // 之后的 forward 前插由 loader 的回调把它们 concat 进去（见各用例里的手动赋值）。
    chart.getDataList.mockReturnValue(options.klineData);
    // 第一次 flush：挂载帧执行 init 并触发 chartVersion 重渲染；
    // 第二次 flush：重渲染的被动 effect（建立 context + 视口锚定帧）完成后执行其 rAF。
    act(() => flushRaf());
    act(() => flushRaf());
    return utils;
  }

  function rerenderRuntime(rerender: ReturnType<typeof render>["rerender"], options: RuntimeProps) {
    // rerender 的被动 effect（数据同步/enqueueRealtimeBar）在 act 末尾才排队 rAF，
    // 因此 flush 必须放到独立的 act 中，否则帧会残留。
    act(() => {
      rerender(createElement(ChartRuntimeHost, { options }));
    });
    act(() => flushRaf());
  }

  return { loader, syncRightEdge, renderRuntime, rerenderRuntime };
}

type GetBarsParams = {
  type: "init" | "forward" | "backward" | "update";
  timestamp?: number | null;
  callback: (data: KLineData[], more?: boolean | { backward?: boolean; forward?: boolean }) => void;
};

export function setupRuntimeTest(mocks: {
  klinechartsMock: { init: Mock<() => unknown>; dispose: Mock };
  chart: RuntimeChart & { unsubscribeAction: Mock<(type: string, callback?: () => void) => void> };
  subscribed: Map<string, Set<() => void>>;
}) {
  const { klinechartsMock, chart, subscribed } = mocks;
  beforeEach(() => {
    vi.clearAllMocks();
    rafQueue.length = 0;
    subscribed.clear();
    klinechartsMock.init.mockReturnValue(chart);
    chart.getVisibleRange.mockReturnValue({ from: 0, to: 99, realFrom: 0, realTo: 99 });
    chart.getDataList.mockReturnValue([]);
    chart.getSize.mockReturnValue({ width: 960, height: 540, left: 0, right: 0, top: 0, bottom: 0 });
    chart.getOffsetRightDistance.mockReturnValue(48);
    chart.subscribeAction.mockImplementation((type: string, callback: () => void) => {
      const callbacks = subscribed.get(type) ?? new Set();
      callbacks.add(callback);
      subscribed.set(type, callbacks);
    });
    chart.unsubscribeAction.mockImplementation((type: string, callback?: () => void) => {
      if (callback) subscribed.get(type)?.delete(callback);
      else subscribed.delete(type);
    });
    vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
      rafQueue.push(callback);
      return rafQueue.length;
    });
    vi.stubGlobal("cancelAnimationFrame", vi.fn());
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(960);
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(540);
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });
}
