import { useEffect, useRef, type MutableRefObject } from "react";

import { CHART_DISPLAY_LIMIT } from "./workspace-controller-utils";

/** 预热补拉**失败**之后的最短重试间隔：与自愈同一个量级（"不自伤上游"）。 */
const WARMUP_RETRY_COOLDOWN_MS = 30_000;

type Options = {
  /** 已加载根数。它每根实时 K 线都变——这条 effect 因此**必须**带退避（见下）。 */
  chartPointCount: number;
  /** 这一屏的根数（`null` = 还没有图）。 */
  chartPointsLength: number | null;
  /** 库首是否已知：缺口只报我们真的知道的那部分（见下）。 */
  reachedLibraryStart: boolean;
  loadOlderBatch: (count: number) => Promise<{ points: unknown[]; hasMore: boolean }>;
  selectedSymbolId: string;
  /** "已按多大预热取过数"：只在**成功**后推进（见下）。 */
  sizedWarmupRef: MutableRefObject<number>;
  warmupBars: number;
  warmupBarsRef: MutableRefObject<number>;
};

/**
 * 指标预热的两件事：不够时补拉、以及"还差多少"那个读数（从 `use-workspace-market-data`
 * 里分出来的一支，只依赖"根数 + 预热需求"）。
 *
 * 补拉**只加不减、按缺口取一次，并且不重载整窗**——重载会丢掉已经加载的历史和用户的视口位置，
 * 而参数编辑器是在失焦/回车时提交的，一次改动只应触发一次补拉。
 */
export function useChartWarmupRefill({
  chartPointCount,
  chartPointsLength,
  reachedLibraryStart,
  loadOlderBatch,
  selectedSymbolId,
  sizedWarmupRef,
  warmupBars,
  warmupBarsRef,
}: Options): { warmupShortfall: number } {
  const warmupRetryAtRef = useRef(0);
  const activeSymbolRef = useRef(selectedSymbolId);
  activeSymbolRef.current = selectedSymbolId;

  useEffect(() => {
    warmupRetryAtRef.current = 0;
  }, [selectedSymbolId]);

  useEffect(() => {
    if (!selectedSymbolId) return;
    const target = warmupBarsRef.current;
    const missing = target - sizedWarmupRef.current;
    if (missing <= 0) return;
    // **失败要退避**：这条 effect 的依赖里有"已加载根数"，而它每根实时 K 线都变——不退避就是
    // 跟着行情节奏每 0.3 秒打一次上游（成功那条路靠 `sizedWarmupRef` 推进自然就停了）。
    if (Date.now() < warmupRetryAtRef.current) return;
    const requestSymbol = selectedSymbolId;
    // **成功后才推进**"已按多大预热取过数"：单次受接口上限 1000 钳制时只推进实际取回的根数，
    // 剩余缺口随 `chartPointCount` 推进自动续拉下一批；仅触达库首（`!hasMore`）时一步封顶。
    void loadOlderBatch(missing).then((outcome) => {
      if (activeSymbolRef.current !== requestSymbol) return;
      if (!outcome.hasMore) {
        sizedWarmupRef.current = Math.max(sizedWarmupRef.current, target);
        return;
      }
      if (outcome.points.length > 0) {
        sizedWarmupRef.current = Math.min(target, sizedWarmupRef.current + outcome.points.length);
        return;
      }
      warmupRetryAtRef.current = Date.now() + WARMUP_RETRY_COOLDOWN_MS;
    });
    // 依赖里带"已加载根数"：失败后下一次数据变化（例如用户左滚成功一次）会自动重试——退避之上。
  }, [chartPointCount, loadOlderBatch, selectedSymbolId, sizedWarmupRef, warmupBars, warmupBarsRef]);

  // 预热缺口：只报我们**真的知道**的那部分。判据是 reachedLibraryStart——库首要么是往左取到底
  // 问出来的，要么是最新窗口那次"要的比拿到的多"直接证出来的。两条都没发生之前，缺的几根只是
  // 还没取（预热变大就会立刻补拉），那不是缺口而是"不知道"。报出来时大小仍按显示窗口左边那一段
  // 算：写成「显示 + 预热 − 总根数」会把显示窗口本身没填满的欠账算进指标的账上
  //（预算排布是「[预热根][显示窗口 400][余量]」）。
  const availableWarmup =
    chartPointsLength !== null && reachedLibraryStart ? Math.max(0, chartPointsLength - CHART_DISPLAY_LIMIT) : 0;
  const warmupShortfall =
    chartPointsLength !== null && reachedLibraryStart ? Math.max(0, warmupBarsRef.current - availableWarmup) : 0;
  return { warmupShortfall };
}
