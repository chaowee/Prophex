import { useEffect, useMemo, useRef } from "react";

import type { MarketDataSource } from "@/generated/gateway-contracts";

import type { MarketSymbolsResponseItem } from "@/ui/domains/workspace/market-client";
import { buildSymbolReadiness, type SymbolReadiness, type SymbolReadinessSeed } from "./symbol-readiness";
import type { TaskResponse } from "@/ui/domains/workspace/task-client";
import { isActiveTask } from "./workspace-controller-utils";

/**
 * 从**完整**自选列表里取当前 symbol 的就绪种子。
 *
 * 依赖只列四个标量：价格 tick 会换 item 对象与 `symbols` 数组，但 ready 字段没变时
 * seed 必须保持同一身份——否则 `WorkspacePage` 的 memo 会被每一条报价击穿。
 */
export function useSelectedSymbolSeed(
  symbols: MarketSymbolsResponseItem[] | null,
  selectedSymbolId: string,
): SymbolReadinessSeed | null {
  const item = symbols?.find((candidate) => candidate.symbol === selectedSymbolId) ?? null;
  const symbol = item?.symbol ?? null;
  const analysisStatus = item?.analysis_status ?? null;
  const dataSource = item?.data_source ?? null;
  const marketAvailable = item?.market_available ?? null;

  return useMemo(() => {
    if (!symbol || !analysisStatus || !dataSource || marketAvailable === null) return null;
    return { symbol, analysisStatus, dataSource, marketAvailable };
  }, [analysisStatus, dataSource, marketAvailable, symbol]);
}

/**
 * 当前交易对的单一就绪态。
 *
 * 只缓存**仍在跑的任务**：切走再切回时，即使自选快照还是旧的 idle，也不能把按钮先放开；
 * 行情不做缓存——旧的 cached 状态会把恢复后的 live 按钮卡住，行情每次都由 detail 重新观察。
 */
export function useSymbolReadiness(input: {
  symbol: string;
  seed: SymbolReadinessSeed | null;
  task: TaskResponse | null;
  taskConfirmed: boolean;
  taskProbeNotice: string | null;
  detailSymbol: string | null;
  detailDataSource: MarketDataSource | null;
  marketSourceDown: boolean;
}): SymbolReadiness {
  const { symbol, seed, task, taskConfirmed, taskProbeNotice, detailSymbol, detailDataSource, marketSourceDown } =
    input;
  const activeTaskCacheRef = useRef(new Map<string, TaskResponse>());

  useEffect(() => {
    if (task && task.symbol === symbol) {
      if (isActiveTask(task)) activeTaskCacheRef.current.set(symbol, task);
      else activeTaskCacheRef.current.delete(symbol);
      return;
    }
    // probe 答过"没有进行中的任务"：这个 symbol 的旧缓存已经过时。
    if (taskConfirmed) activeTaskCacheRef.current.delete(symbol);
  }, [symbol, task, taskConfirmed]);

  const cachedActiveTask = activeTaskCacheRef.current.get(symbol) ?? null;

  return useMemo(
    () =>
      buildSymbolReadiness({
        symbol,
        seed,
        cachedActiveTask,
        task,
        taskConfirmed,
        taskProbeNotice,
        detailSymbol,
        detailDataSource,
        marketSourceDown,
      }),
    [
      cachedActiveTask,
      detailDataSource,
      detailSymbol,
      marketSourceDown,
      seed,
      symbol,
      task,
      taskConfirmed,
      taskProbeNotice,
    ],
  );
}
