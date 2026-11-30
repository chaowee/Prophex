import { useCallback, useRef, type Dispatch, type MutableRefObject, type SetStateAction } from "react";

import { CHART_REQUEST_MAX_LIMIT, CHART_REQUEST_MIN_LIMIT } from "@/generated/gateway-contracts";
import type { ErrorFact } from "@/ui/lib/gateway-client";
import type { MarketTimeframe } from "./constants";
import { loadMarketChart, type MarketChartResponse } from "./market-client";
import { mergeWindow, type ChartWindow } from "./chart-window-coverage";
import { chartWindowBars, historyAnchor, CHART_DISPLAY_LIMIT, isRequestAborted } from "./workspace-controller-utils";

interface UseChartHistoryLoadOptions {
  selectedSymbolId: string;
  timeframe: MarketTimeframe;
  /** 最旧一根**连它属于哪一份数据一起记**（判据住在 `historyAnchor`）。 */
  oldestPointRef: MutableRefObject<{ symbol: string; timeframe: string; ts: string } | null>;
  /** 裁哪一端跟视口走；事件回调里没有渲染闭包，所以读镜像。 */
  viewportAtLatestRef: MutableRefObject<boolean>;
  /** 浏览态左滑超出预算并裁掉了右端更新 K 线时置 true，供右滑顺推分页判别。 */
  trimmedRightEdgeRef: MutableRefObject<boolean>;
  onTrimRightEdge?: () => void;
  warmupBarsRef: MutableRefObject<number>;
  /** 历史段的失败与"最新窗口"的失败共用那一格，清哪一类由这里决定。 */
  chartFailureKindRef: MutableRefObject<"chart" | "history" | null>;
  setChart: Dispatch<SetStateAction<ChartWindow | null>>;
  setIsLoadingHistory: Dispatch<SetStateAction<boolean>>;
  setReachedLibraryStart: Dispatch<SetStateAction<boolean>>;
  setChartRefreshMessage: Dispatch<SetStateAction<ErrorFact | null>>;
}

/**
 * 往左取历史那一路：在飞请求的作废、库首判据、前插后的裁剪与失败话术。
 *
 * 它从 `use-workspace-market-data` 分出来，与 `use-chart-warmup-refill` / `use-chart-gap-heal`
 * 同一取舍：这几条都是"拿一个窗口换一段历史"的独立策略，混在主 hook 里时它们的守卫会互相借状态
 *
 */
export function useChartHistoryLoad({
  selectedSymbolId,
  timeframe,
  oldestPointRef,
  viewportAtLatestRef,
  trimmedRightEdgeRef,
  onTrimRightEdge,
  warmupBarsRef,
  chartFailureKindRef,
  setChart,
  setIsLoadingHistory,
  setReachedLibraryStart,
  setChartRefreshMessage,
}: UseChartHistoryLoadOptions) {
  const historyRequestRef = useRef<AbortController | null>(null);
  const historyRequestSequenceRef = useRef(0);
  // 已经**知道**本地库最早的一根在哪：往左取到底时服务端答"没有更早的了"，或者最新窗口那次
  // "要的比拿到的多"（库从更晚的地方开始、或中间有洞）。只有知道之后预热缺口才是真的。
  const exhaustedHistoryRef = useRef<string | null>(null);

  /**
   * 作废在飞的那一批更早历史。`refreshChart` 成功时也要叫它：新窗口整窗换掉旧窗口，而那一批的
   * 续段是拿"旧窗口最旧一根"取的，落进新窗口就是接出一段不存在的连续。abort 停下请求本体，
   * 序列号递进让**已经在排队**的那一段同样被守卫判为过期（与换 symbol/timeframe 同一套纪律）。
   */
  const abortHistoryRequest = useCallback(() => {
    historyRequestRef.current?.abort();
    historyRequestRef.current = null;
    historyRequestSequenceRef.current += 1;
    setIsLoadingHistory(false);
  }, [setIsLoadingHistory]);

  /** 卸载/换上下文时的安静作废：不改任何状态（调用方自己负责那两格）。 */
  const cancelHistoryRequest = useCallback(() => {
    historyRequestRef.current?.abort();
    historyRequestRef.current = null;
    historyRequestSequenceRef.current += 1;
  }, []);

  /** 换了一段历史：库首结论作废（"这一批取到底"不适用于下一屏）。 */
  const resetExhaustedHistory = useCallback(() => {
    exhaustedHistoryRef.current = null;
  }, []);

  /**
   * 往左加载一段历史：返回**这次新增的点**（供 klinecharts 前插）与是否还有更早的数据。
   * 返回的点不含边界那一根（服务端窗口是闭区间，会把发起时最旧的那根再给一次，而 klinecharts
   * 的 forward 是裸 concat、不去重）。`hasMore=false` **只有一个含义：真的没有更早了**——判据是
   * 服务端返回的根数不足。窗口预算不是边界：到预算只是"窗口往左滑一格"，再往左照样取得到。
   */
  const loadOlderBatch = useCallback(
    async (count: number): Promise<{ points: MarketChartResponse["points"]; hasMore: boolean }> => {
      // 锚点必须来自**这一屏自己的那份数据**——判据住在 `historyAnchor`（纯函数）。
      // `hasMore: true` 与下面"已有一次在飞"同族：**"还没取"不许被读成"没有更早的"**。
      if (!selectedSymbolId) return { points: [], hasMore: false };
      const oldestTs = historyAnchor(oldestPointRef.current, {
        symbol: selectedSymbolId,
        timeframe,
      });
      if (!oldestTs) return { points: [], hasMore: true };
      // 已有一次在飞：让调用方保持"还能再取"，不要把它读成"没有更早的了"。
      if (historyRequestRef.current) return { points: [], hasMore: true };
      const requestKey = `${selectedSymbolId}:${timeframe}:${oldestTs}`;
      if (exhaustedHistoryRef.current === requestKey) return { points: [], hasMore: false };
      const controller = new AbortController();
      const sequence = ++historyRequestSequenceRef.current;
      historyRequestRef.current = controller;
      setIsLoadingHistory(true);
      try {
        const olderChart = await loadMarketChart(selectedSymbolId, timeframe, {
          limit: Math.max(CHART_REQUEST_MIN_LIMIT, Math.min(count, CHART_REQUEST_MAX_LIMIT)),
          endTime: oldestTs,
          signal: controller.signal,
        });
        if (
          controller.signal.aborted ||
          historyRequestSequenceRef.current !== sequence ||
          historyRequestRef.current !== controller
        ) {
          return { points: [], hasMore: true };
        }
        const oldestReturned = olderChart.points[0]?.ts ?? null;
        const hasMore = Boolean(oldestReturned && oldestReturned < oldestTs);
        if (!hasMore) {
          exhaustedHistoryRef.current = requestKey;
          setReachedLibraryStart(true);
          setChart((current) => mergeWindow(current, olderChart, { metadataFrom: "current" }));
        }
        const added = olderChart.points.filter((point) => point.ts < oldestTs);
        if (added.length > 0) {
          const budget = chartWindowBars(warmupBarsRef.current);
          // 前插后的总量 = 现有点数 + 这一段：added 里每一根都比窗口最旧一根还早，不存在重叠。
          // 裁哪一端跟视口走：视口在最右时保最新；浏览历史时保最旧，超出预算裁掉右端即记下右滑可分页。
          setChart((current) => {
            if (!viewportAtLatestRef.current && (current?.points.length ?? 0) + added.length > budget) {
              trimmedRightEdgeRef.current = true;
              onTrimRightEdge?.();
            }
            return mergeWindow(current, olderChart, {
              metadataFrom: "current",
              budget,
              keep: viewportAtLatestRef.current ? "newest" : "oldest",
            });
          });
          // 真的取回了一段 ⇒ 历史那类失败到此结束（没取到就留着那句话，缺的还在缺）。
          if (chartFailureKindRef.current === "history") {
            chartFailureKindRef.current = null;
            setChartRefreshMessage(null);
          }
        }
        return { points: added, hasMore };
      } catch (cause) {
        if (!isRequestAborted(cause) && historyRequestSequenceRef.current === sequence) {
          chartFailureKindRef.current = "history";
          setChartRefreshMessage({ kind: "key", zh: "历史 K 线加载失败，仍显示已加载数据。" });
        }
        return { points: [], hasMore: true };
      } finally {
        if (historyRequestRef.current === controller) {
          historyRequestRef.current = null;
          setIsLoadingHistory(false);
        }
      }
    },
    [
      chartFailureKindRef,
      oldestPointRef,
      onTrimRightEdge,
      selectedSymbolId,
      setChart,
      setChartRefreshMessage,
      setIsLoadingHistory,
      setReachedLibraryStart,
      timeframe,
      trimmedRightEdgeRef,
      viewportAtLatestRef,
      warmupBarsRef,
    ],
  );

  /** 滚到左边缘时取一段：批大小固定为一个显示窗口（再多取也不会显示在同一屏里）。 */
  const loadOlderBars = useCallback(async () => {
    // 跟随 / 浏览**不由这里决定**：用户滚到左缘时视口已经离开了最右边，图表运行时会
    // 据此上报；从前这里靠"这一次拿没拿到一段"去推断，于是到库首空手而归、请求失败、回补被挡
    // 这几种情况下用户明明在看历史却仍被判在跟随（一次重连就把视口换到当下）。
    return loadOlderBatch(CHART_DISPLAY_LIMIT);
  }, [loadOlderBatch]);

  return { abortHistoryRequest, cancelHistoryRequest, loadOlderBatch, loadOlderBars, resetExhaustedHistory };
}
