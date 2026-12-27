import { fireEvent } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

import type { ChartAsset, ReportChartSuggestion } from "./chart-types";

type ChartOverlayConfig = { id?: string };
type ChartGetBarsParams = {
  type: "init" | "forward" | "backward" | "update";
  timestamp?: number | null;
  callback: (data: unknown[], more?: boolean | { backward?: boolean; forward?: boolean }) => void;
};
type ChartDataLoader = {
  getBars?: (params: ChartGetBarsParams) => void;
  subscribeBar?: (callback: (bar: unknown) => void) => void;
} | null;

const chartState = {
  overlays: new Map<string, Record<string, unknown>>(),
  dataLoader: null as ChartDataLoader,
  // 运行时在挂载时订阅的引擎动作回调(onScroll 等):跟随/浏览状态的报入全靠它。
  // 一个动作可能有多个订阅者（右缘回程 + 右侧留白），按集合保存。
  actions: new Map<string, Set<(payload?: unknown) => void>>(),
};

export const chart = {
  state: chartState,
  createIndicator: vi.fn(() => "indicator-pane"),
  createOverlay: vi.fn((config: ChartOverlayConfig = {}) => {
    const id = config.id ?? `o-${chartState.overlays.size}`;
    chartState.overlays.set(id, config);
    return "temporary-drawing";
  }),
  convertToPixel: vi.fn(() => [{ x: 45, y: 55 }]),
  // 引擎自己的 K 线列表（重建时锚点从它取）。空列表 = 无锚点，视口还原整条跳过。
  getDataList: vi.fn(() => [] as unknown[]),
  getOverlays: vi.fn((filter?: { id?: string }) =>
    filter?.id === undefined
      ? [...chartState.overlays.values()]
      : [...chartState.overlays.values()].filter((overlay) => overlay.id === filter.id),
  ),
  getVisibleRange: vi.fn(() => ({ from: 0, to: 0, realFrom: 0, realTo: 0 })),
  getSize: vi.fn(() => ({ width: 960, height: 600, left: 0, right: 0, top: 0, bottom: 0 })),
  getOffsetRightDistance: vi.fn(() => 48),
  overrideIndicator: vi.fn(() => true),
  // 真实引擎的 override 会把回调也 merge 进既有 overlay（OverlayImp.override）。
  // 测试里照做，才能复现"同步 effect 换掉拖动回调闭包"这一类缺陷。
  overrideOverlay: vi.fn((config: ChartOverlayConfig) => {
    if (config.id === undefined) return;
    const existing = chartState.overlays.get(config.id);
    if (existing) chartState.overlays.set(config.id, { ...existing, ...config });
  }),
  removeIndicator: vi.fn(),
  removeOverlay: vi.fn(({ id }: { id: string }) => {
    chartState.overlays.delete(id);
  }),
  resetData: vi.fn(),
  resize: vi.fn(),
  scrollToDataIndex: vi.fn(),
  scrollToTimestamp: vi.fn(),
  scrollToRealTime: vi.fn(),
  setBarSpace: vi.fn(),
  setDataLoader: vi.fn((loader: ChartDataLoader) => {
    chartState.dataLoader = loader;
  }),
  setMaxOffsetRightDistance: vi.fn(),
  setOffsetRightDistance: vi.fn(),
  setPeriod: vi.fn(),
  setStyles: vi.fn(),
  setSymbol: vi.fn(),
  // runtime 在挂载时注册右边缘订阅、卸载时解绑。回调存进 chartState.actions:
  // 需要"用户滚过一帧"来推动跟随/浏览状态(如浏览态下的视口还原)的用例,用 fireChartAction 驱动。
  subscribeAction: vi.fn((type: string, callback: (payload?: unknown) => void) => {
    const callbacks = chartState.actions.get(type) ?? new Set();
    callbacks.add(callback);
    chartState.actions.set(type, callbacks);
  }),
  unsubscribeAction: vi.fn((type: string, callback?: (payload?: unknown) => void) => {
    if (callback) chartState.actions.get(type)?.delete(callback);
    else chartState.actions.delete(type);
  }),
};

/** 派发一帧引擎动作，驱动跟随/浏览与留白的上报。 */
export function fireChartAction(type: "onScroll" | "onZoom", payload?: unknown) {
  for (const callback of chartState.actions.get(type) ?? []) callback(payload);
}

type OverlayHandler = (event?: unknown) => void;

function handlerFrom(config: unknown, key: string, what: string): OverlayHandler {
  const handler = (config as Record<string, unknown> | undefined)?.[key];
  if (typeof handler !== "function") throw new Error(`expected ${what} '${key}' handler`);
  return handler as OverlayHandler;
}

/** 取某 overlay 配置上已挂的事件回调（onSelected / onClick / onRightClick / onDrawEnd /
 * onPressedMoveStart / onPressedMoving / onPressedMoveEnd），没长出来就当场失败。
 * 收掉各用例里 `[...overlays.values()].find(...)` + 类型断言 + `if (!handler) throw` 那段样板。 */
export function overlayHandler(
  id: string,
  key:
    | "onSelected"
    | "onClick"
    | "onRightClick"
    | "onDrawEnd"
    | "onPressedMoveStart"
    | "onPressedMoving"
    | "onPressedMoveEnd",
): OverlayHandler {
  const config = chart.state.overlays.get(id);
  if (!config) throw new Error(`expected overlay '${id}'`);
  return handlerFrom(config, key, `overlay '${id}'`);
}

/** 同 `overlayHandler`，但取最近一次 `createOverlay` 调用的配置（供按"最新调用"断言的用例）。 */
export function latestOverlayHandler(
  key:
    | "onSelected"
    | "onClick"
    | "onRightClick"
    | "onDrawEnd"
    | "onPressedMoveStart"
    | "onPressedMoving"
    | "onPressedMoveEnd",
): OverlayHandler {
  const config = (chart.createOverlay.mock.calls as unknown as Array<unknown[]>).at(-1)?.[0];
  if (!config) throw new Error("expected a createOverlay call");
  return handlerFrom(config, key, "latest overlay");
}

export function klinechartsModule() {
  return {
    dispose: vi.fn(),
    init: vi.fn(() => chart),
    registerIndicator: vi.fn(),
    registerOverlay: vi.fn(),
  };
}

export const data = [
  {
    ts: "2026-07-19T00:00:00Z",
    open: "100",
    high: "102",
    low: "99",
    close: "100",
    volume: "12",
    quote_volume: null,
    trade_count: null,
    taker_buy_base_volume: null,
    taker_buy_quote_volume: null,
  },
];

export const chartAsset: ChartAsset = {
  asset_id: "obj-1",
  symbol: "BTCUSDT",
  kind: "horizontal_line",
  anchors: [{ time: "2026-07-19T00:00:00Z", price: "100" }],
  style: {},
  note: null,
  visibility_mode: "all",
  visibility_timeframes: [],
  created_at: "2026-07-19T00:00:00Z",
  updated_at: "2026-07-19T00:00:00Z",
};

export const reportSuggestion: ReportChartSuggestion = {
  report_id: "report-1",
  suggestion_key: "condition-1",
  symbol: "BTCUSDT",
  report_version: "1",
  kind: "condition",
  side: "none",
  object_kind: "horizontal_line",
  anchors: [{ time: "2026-07-19T00:00:00Z", price: "100" }],
  style: {},
  note: "价格回到观察区再关注。",
  raw_value: {},
  status: "pending",
  created_at: "2026-07-19T00:00:00Z",
  updated_at: "2026-07-19T00:00:00Z",
} as const;

/**
 * 真实鼠标手势：`pointerdown` → `pointerup` → `click` 三连。
 *
 * 用例里只发 `click` 会漏掉一整族缺陷——"同一个手势被两处判据各处理一次"（展开层在
 * document 上听 `pointerdown` 判"点外面"时，图层/指标胶囊就会点一次展开、再点收不回）。
 * 凡是"按一下某个东西"的用例都用它，别再用裸 `fireEvent.click`。
 */
export function pressWithRealGesture(element: Element) {
  fireEvent.pointerDown(element);
  fireEvent.pointerUp(element);
  fireEvent.click(element);
}

export function setupChartPanelTest() {
  beforeEach(() => {
    vi.clearAllMocks();
    chart.state.overlays.clear();
    chart.state.dataLoader = null;
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(960);
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(540);
    vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
      callback(performance.now());
      return 1;
    });
    vi.stubGlobal("cancelAnimationFrame", vi.fn());
    // jsdom 未实现 scrollIntoView；Radix Select 打开下拉时会调用它。
    if (!Element.prototype.scrollIntoView) {
      Element.prototype.scrollIntoView = () => {};
    }
  });
  afterEach(() => vi.restoreAllMocks());
}
