import { useCallback, useMemo, useRef, useState } from "react";

import type { TaskResponse } from "./task-client";
import type { TacticalTaskRuntime, TacticalTaskSettlement } from "./tactical-task-runtime-contract";
import { useTacticalBackgroundPoller } from "./use-tactical-background-poller";

function isTaskActive(task: TaskResponse | null | undefined): boolean {
  return task?.status === "queued" || task?.status === "running";
}

interface UseTacticalTaskRuntimeOptions {
  focusedSymbolId?: string | null;
  foregroundMounted?: boolean;
  onSymbolStateChanged?: (symbol: string) => void;
}

export function useTacticalTaskRuntime({
  focusedSymbolId = null,
  foregroundMounted = true,
  onSymbolStateChanged,
}: UseTacticalTaskRuntimeOptions = {}): TacticalTaskRuntime {
  const [tasksBySymbol, setTasksBySymbol] = useState<Record<string, TaskResponse>>({});
  const [startingSymbols, setStartingSymbols] = useState<Set<string>>(() => new Set());
  const [cancellingTaskIds, setCancellingTaskIds] = useState<Set<string>>(() => new Set());
  const [lastSettled, setLastSettled] = useState<TacticalTaskSettlement | null>(null);

  const onSymbolStateChangedRef = useRef(onSymbolStateChanged);
  onSymbolStateChangedRef.current = onSymbolStateChanged;
  const settledVersionRef = useRef(0);
  const settledTaskIdsRef = useRef<Set<string>>(new Set());
  const previousActiveSymbolsRef = useRef<Set<string>>(new Set());

  const recordSettlement = useCallback((task: TaskResponse) => {
    if (isTaskActive(task) || settledTaskIdsRef.current.has(task.task_id)) return;
    settledTaskIdsRef.current.add(task.task_id);
    settledVersionRef.current += 1;
    setLastSettled({
      symbol: task.symbol,
      taskId: task.task_id,
      reportId: task.report_id ?? null,
      status: task.status,
      version: settledVersionRef.current,
    });
    onSymbolStateChangedRef.current?.(task.symbol);
  }, []);

  const registerTask = useCallback(
    (task: TaskResponse) => {
      setTasksBySymbol((current) => (current[task.symbol] === task ? current : { ...current, [task.symbol]: task }));
      if (isTaskActive(task)) {
        if (!previousActiveSymbolsRef.current.has(task.symbol)) {
          previousActiveSymbolsRef.current.add(task.symbol);
          onSymbolStateChangedRef.current?.(task.symbol);
        }
      } else {
        previousActiveSymbolsRef.current.delete(task.symbol);
        recordSettlement(task);
      }
    },
    [recordSettlement],
  );

  const clearSymbolTask = useCallback((symbol: string) => {
    const wasActive = previousActiveSymbolsRef.current.delete(symbol);
    setTasksBySymbol((current) => {
      if (!(symbol in current)) return current;
      const next = { ...current };
      delete next[symbol];
      return next;
    });
    if (wasActive) onSymbolStateChangedRef.current?.(symbol);
  }, []);

  const setSymbolStarting = useCallback((symbol: string, active: boolean) => {
    if (!symbol) return;
    setStartingSymbols((current) => {
      if (active === current.has(symbol)) return current;
      const next = new Set(current);
      if (active) next.add(symbol);
      else next.delete(symbol);
      return next;
    });
  }, []);

  const setTaskCancelling = useCallback((taskId: string, active: boolean) => {
    if (!taskId) return;
    setCancellingTaskIds((current) => {
      if (active === current.has(taskId)) return current;
      const next = new Set(current);
      if (active) next.add(taskId);
      else next.delete(taskId);
      return next;
    });
  }, []);

  const activeSymbols = useMemo(
    () =>
      Object.values(tasksBySymbol)
        .filter((item) => isTaskActive(item))
        .map((item) => item.symbol),
    [tasksBySymbol],
  );

  const backgroundKey = useMemo(
    () =>
      Object.values(tasksBySymbol)
        .filter((item) => isTaskActive(item) && (!foregroundMounted || item.symbol !== focusedSymbolId))
        .map((item) => `${item.symbol}:${item.task_id}`)
        .sort()
        .join("|"),
    [focusedSymbolId, foregroundMounted, tasksBySymbol],
  );

  useTacticalBackgroundPoller({
    backgroundKey,
    registerTask,
    clearSymbolTask,
  });

  return useMemo(
    () => ({
      tasksBySymbol,
      activeSymbols,
      startingSymbols,
      cancellingTaskIds,
      lastSettled,
      registerTask,
      clearSymbolTask,
      setSymbolStarting,
      setTaskCancelling,
    }),
    [
      activeSymbols,
      cancellingTaskIds,
      clearSymbolTask,
      lastSettled,
      registerTask,
      setSymbolStarting,
      setTaskCancelling,
      startingSymbols,
      tasksBySymbol,
    ],
  );
}
