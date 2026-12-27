import type { Chart, DataLoader, KLineData } from "klinecharts";
import type { MutableRefObject } from "react";

import { shouldReturnToLatest, viewportIsAtLatest } from "./chart-follow-gate";

/**
 * React 侧与 klinecharts 引擎之间的两个回调。
 *
 * 它们都只在挂载时注册一次，所以依赖一律从 ref 读最新值——锁死首次渲染的闭包会让"换交易对 /
 * 换周期"之后取数还停在旧的那一档。这里只做装配，判据本体在 `chart-follow-gate` 与调用方。
 */

export type OlderBarsLoader = () => Promise<{ bars: KLineData[]; hasMore: boolean }>;

interface ChartDataLoaderDeps {
  barListenersRef: MutableRefObject<Set<(bar: KLineData) => void>>;
  dataRef: MutableRefObject<KLineData[]>;
  /** 引擎里多出多少根本 React 窗口没有的 K 线（forward 是裸 concat，引擎只增不减）。 */
  engineExtraBarsRef: MutableRefObject<number>;
  /** getBars('forward') 已经把旧数据并进引擎列表：数据同步 effect 靠它认出"这次数组变长图表已经知道"。 */
  forwardPrependedRef: MutableRefObject<boolean>;
  hasTrimmedRightEdgeRef?: MutableRefObject<boolean>;
  isDisposed: () => boolean;
  loadNewerBarsRef: MutableRefObject<((onSettled?: () => void) => void) | undefined>;
  loadOlderBarsRef: MutableRefObject<OlderBarsLoader | undefined>;
  /** 「回到最新」那次重载要停在最新，而不是中点锚定——数据同步 effect 读这个标记。 */
  returnToLatestRef: MutableRefObject<boolean>;
}

export function createChartDataLoader({
  barListenersRef,
  dataRef,
  engineExtraBarsRef,
  forwardPrependedRef,
  hasTrimmedRightEdgeRef,
  isDisposed,
  loadNewerBarsRef,
  loadOlderBarsRef,
  returnToLatestRef,
}: ChartDataLoaderDeps): DataLoader {
  return {
    getBars: ({ type, callback }) => {
      if (type === "backward") {
        // 右边缘：若右端已被预算裁掉，则向后顺推历史切片（不直跳实时末根）；否则整窗回到当下。
        if (loadNewerBarsRef.current) {
          if (!hasTrimmedRightEdgeRef?.current) {
            returnToLatestRef.current = true;
          }
          loadNewerBarsRef.current();
        }
        callback([], { forward: true, backward: false });
        return;
      }
      if (type !== "forward") {
        // init / update：数据由 React 侧持有，这里只报告"左边还能不能再取"。
        // backward 恒 false：回程由我们自己的右边缘订阅驱动，klinecharts 那道门只有整表重建能重开
        //——那正是我们不愿付的代价，索性不让它来开。
        callback(dataRef.current, { forward: true, backward: false });
        return;
      }
      const load = loadOlderBarsRef.current;
      if (!load) {
        callback([], { forward: false, backward: false });
        return;
      }
      // 回调必须被调用：klinecharts 的 _processDataLoad 会置 _loading=true，只在自己的
      // 回调里清除；漏调一次，往后所有自动加载都会被卡住。
      void load()
        .then(({ bars, hasMore }) => {
          if (isDisposed()) return;
          if (bars.length > 0) {
            forwardPrependedRef.current = true;
            // 引擎会把这几根 concat 进它自己的列表：记账，攒够一个窗口就 shed 一次。
            engineExtraBarsRef.current += bars.length;
          }
          // backward 同上恒 false：前插之后用户仍要往右拖，回程同样由订阅负责。
          callback(bars, { forward: hasMore, backward: false });
        })
        .catch(() => {
          // 一次性失败不该把滚动的门永久关上。
          if (!isDisposed()) callback([], { forward: true, backward: false });
        });
    },
    subscribeBar: ({ callback }) => {
      barListenersRef.current.add(callback);
    },
    unsubscribeBar: () => {
      barListenersRef.current.clear();
    },
  };
}

interface RightEdgeSyncDeps {
  getChart: () => Chart | null;
  hasNewerBarsRef: MutableRefObject<boolean>;
  hasTrimmedRightEdgeRef?: MutableRefObject<boolean>;
  isDisposed: () => boolean;
  lastAtLatestRef: MutableRefObject<boolean | null>;
  lastVisibleRangeRef: MutableRefObject<{ from: number; to: number } | null>;
  loadNewerBarsRef: MutableRefObject<((onSettled?: () => void) => void) | undefined>;
  rightEdgeLoadPendingRef: MutableRefObject<boolean>;
  viewportFollowingRef: MutableRefObject<((atLatest: boolean) => void) | undefined>;
}

/**
 * 滚到右边缘时的对账：判据在 `shouldReturnToLatest`（含"为什么不用引擎自己的右边缘门"那段来历），
 * 这里只负责拿前后两次区间 + 关掉重入。
 */
export function createRightEdgeSync({
  getChart,
  hasNewerBarsRef,
  hasTrimmedRightEdgeRef,
  isDisposed,
  lastAtLatestRef,
  lastVisibleRangeRef,
  loadNewerBarsRef,
  rightEdgeLoadPendingRef,
  viewportFollowingRef,
}: RightEdgeSyncDeps): () => void {
  return () => {
    const chart = getChart();
    if (!chart || isDisposed()) return;
    const next = chart.getVisibleRange();
    const previous = lastVisibleRangeRef.current;
    lastVisibleRangeRef.current = { from: next.from, to: next.to };
    const barCount = chart.getDataList().length;
    // 右端已被预算裁掉时，引擎缓冲区的末根只是历史切片末端而非当下，此时绝不能误报「已跟上最新」。
    const trimmed = Boolean(hasTrimmedRightEdgeRef?.current);
    const atLatest = !trimmed && viewportIsAtLatest(next, barCount);
    if (atLatest !== lastAtLatestRef.current) {
      lastAtLatestRef.current = atLatest;
      viewportFollowingRef.current?.(atLatest);
    }
    if (previous === null || rightEdgeLoadPendingRef.current) return;
    if (
      !shouldReturnToLatest({
        browsing: hasNewerBarsRef.current || trimmed,
        previous,
        next,
        barCount,
      })
    ) {
      return;
    }
    rightEdgeLoadPendingRef.current = true;
    if (loadNewerBarsRef.current) {
      loadNewerBarsRef.current(() => {
        rightEdgeLoadPendingRef.current = false;
      });
    } else {
      rightEdgeLoadPendingRef.current = false;
    }
  };
}
